"""Review changes to selected ledger entries and apply them together."""

from hmac import compare_digest
from http import HTTPStatus
import json

from .. import bank_receipt, db
from .. import services as svc
from ..web import (badge, button, buttons, check, form, h, hidden, ledger_redirect,
                   ledger_return, money, panel, table)


PATH = "/ledger/selected"
ACTIONS = {"date": "날짜 변경", "delete": "삭제내역으로 이동", "restore": "삭제 취소·복원"}
NOTICES = {"date": "ledger-batch-dated", "delete": "ledger-batch-deleted", "restore": "ledger-batch-restored"}
MULTI_REVIEW = "검토한 뒤 선택한 거래나 연결 정보가 바뀌었습니다. 목록에서 다시 검토해 주세요."
PROOF_ACKNOWLEDGEMENT = "증빙 거래일과 변경할 장부 거래일이 다름을 확인했습니다"


def ledger_revisions(conn, records):
    ids = json.dumps([row["id"] for row in records])
    return dict(conn.execute("""
        WITH selected AS (
            SELECT value AS ledger_id FROM json_each(?)
        ), changes AS (
            SELECT a.entity_id AS ledger_id, a.id AS revision
            FROM audit_log a JOIN selected s ON s.ledger_id = a.entity_id
            WHERE a.entity = 'ledger' AND a.action IN ('ledger_editor', 'ledger_action', 'bank_evidence.detail')
            UNION ALL
            SELECT item.value, a.id
            FROM audit_log a
            JOIN json_each(CASE WHEN json_valid(a.detail_json) THEN a.detail_json ELSE '{}' END,
                           '$.related.ledger_ids') item
            JOIN selected s ON s.ledger_id = item.value
            WHERE a.entity = 'ledger' AND a.action = 'ledger_batch.review'
        )
        SELECT ledger_id, MAX(revision) FROM changes GROUP BY ledger_id
    """, (ids,)))


def read_snapshot(conn, records, destination):
    # A delete/restore cycle can return the visible row to its old state. Include its mutation history.
    revisions = ledger_revisions(conn, records)
    snapshot = []
    for row in records:
        payment = svc.linked_payment(conn, row["id"])
        linked = None
        if payment:
            linked = [dict(payment)]
            if payment["registration_id"] is not None:
                registration = svc.get_registration(conn, payment["registration_id"])
                linked.extend((registration["status"], registration["outstanding"]))
        snapshot.append([
            dict(row), revisions.get(row["id"], 0), linked,
            svc.receipt_uses_ledger(conn, row["id"]), bool(svc.get_close(conn, row["tx_date"])),
        ])
    return [snapshot, bool(destination and svc.get_close(conn, destination))]


def apply_batch(conn, records, operation, destination):
    for row in records:
        ledger_id = row["id"]
        if operation == "date":
            svc.move_ledger_date(conn, ledger_id, destination)
        elif operation == "delete":
            svc.ensure_open_date(conn, row["tx_date"])
            svc.delete_ledger(conn, ledger_id)
        else:
            svc.restore_ledger(conn, ledger_id)


def check_batch(conn, records, operation, destination):
    # Apply the same checks as confirmation, including the combined effect on linked payments.
    conn.execute("SAVEPOINT ledger_batch_review")
    try:
        apply_batch(conn, records, operation, destination)
    finally:
        conn.execute("ROLLBACK TO ledger_batch_review")
        conn.execute("RELEASE ledger_batch_review")


def review(page):
    data = page.fields
    operation = svc.choice(data.get("operation"), "거래 처리", ACTIONS)
    phase = svc.choice(data.get("stage"), "처리 단계", ("preview", "confirm"))
    ledger_ids = sorted(svc.selected_ids(data.get("ledger_ids", ()), "선택 거래"))
    if not ledger_ids:
        raise svc.RuleError("처리할 거래를 하나 이상 선택해 주세요.")
    destination = svc.date_value(data.get("destination"), "새 날짜") if operation == "date" else ""
    records = [svc.get_ledger(page.conn, ledger_id) for ledger_id in ledger_ids]
    return_to = ledger_return(data.get("return_to") or "/ledger/report", records[0]["tx_date"])
    reviewed = read_snapshot(page.conn, records, destination)
    proofs = bank_receipt.linked_drafts(page.conn, ledger_ids) if operation == "date" else {}
    different_proofs = [proof["id"] for proof in proofs.values() if proof["tx_date"] != destination]
    token = db.signed_review(page.conn, "ledger.selected", [
        page.user["id"], page.session_token, operation, destination, return_to, reviewed, list(proofs.values()),
    ])
    if phase == "confirm":
        if not svc.flag(data.get("checked")):
            raise svc.RuleError("선택 거래와 처리 내용을 확인해 주세요.")
        if not compare_digest(data.get("token", "").encode("utf-8"), token.encode("ascii")):
            page.error = MULTI_REVIEW
            return page.content("선택 거래 검토", "", back=return_to, status=HTTPStatus.CONFLICT)
        if different_proofs and not svc.flag(data.get("proof_checked")):
            page.error = "증빙 거래일과 변경할 장부 거래일의 차이를 확인해 주세요."
        else:
            apply_batch(page.conn, records, operation, destination)
            changes = []
            for before in records:
                after = svc.get_ledger(page.conn, before["id"])
                keys = ("tx_date", "status")
                changes.append({
                    "id": before["id"], "before": {key: before[key] for key in keys},
                    "after": {key: after[key] for key in keys},
                })
            related = {"operation": operation, "ledger_ids": ledger_ids, "changes": changes}
            if different_proofs:
                related["different_bank_evidence_dates_confirmed"] = different_proofs
            page.record_write("ledger", records[0]["id"], "tx_date" if operation == "date" else "status", related=related)
            return ledger_redirect(return_to, NOTICES[operation])

    check_batch(page.conn, records, operation, destination)
    rows = [
        (h(row["id"]), h(row["tx_date"]), badge(row["direction"]), h(money(row["amount"])),
         h(row["memo"] or "—"), badge(row["status"]))
        for row in records
    ]
    detail = f'{ACTIONS[operation]} · {len(rows):,}건'
    if destination:
        detail += f" · 새 날짜 {destination}"
    proof_check = check("proof_checked", PROOF_ACKNOWLEDGEMENT, required=True) if different_proofs else ""
    controls = (
        hidden("stage", "confirm") + hidden("operation", operation)
        + hidden("ledger_ids", ",".join(str(ledger_id) for ledger_id in ledger_ids))
        + hidden("destination", destination) + hidden("return_to", return_to) + hidden("token", token)
        + check("checked", "선택 거래와 처리 내용을 확인했습니다", svc.flag(data.get("checked")), required=True)
        + proof_check
        + buttons(button("선택 거래 확정", class_="primary"))
    )
    body = f'<p class="record-line">{h(detail)}</p>'
    body += table(("거래번호", "거래일", "구분", "금액", "내역", "상태"), rows)
    if proofs:
        comparison = [(h(row["id"]), h(proofs[row["id"]]["tx_date"]), h(row["tx_date"]), h(destination))
                      for row in records if row["id"] in proofs]
        body += "<h3>이체 증빙 날짜 비교</h3>" + table(
            ("거래번호", "증빙 거래일", "현재 장부 거래일", "변경할 장부 거래일"), comparison,
        )
    body += form(PATH, controls)
    return page.content("선택 거래 검토", panel("처리 대상", body), back=return_to, status=page.error_status())
