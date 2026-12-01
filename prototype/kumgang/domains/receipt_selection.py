"""Review and render K19 receipt content without changing ledger snapshots."""

from dataclasses import dataclass
from hmac import compare_digest
from http import HTTPStatus
import re

from .. import db, office_profile, services as svc
from ..web import RECEIPT_AUDIT_VALUES, button, buttons, check, form, h, hidden, metrics, money, panel, table, url


PER_ITEM = "per_item"
SELECTED_TOTAL = "selected_total"
ALL_ELIGIBLE = "all_eligible"
MODES = {
    PER_ITEM: "개별 내역",
    SELECTED_TOTAL: "선택 내역 합계",
    ALL_ELIGIBLE: "발급 가능 전체 합계",
}
CHANGED = "검토 이후 기부 내역 또는 기부자 정보가 바뀌었습니다. 다시 검토해 주세요."


@dataclass(frozen=True)
class Selection:
    mode: str
    rows: list
    donor_name: str
    donor_addr: str
    donor_birth: str
    donor_review: str
    token: str

    @property
    def ids(self):
        return [row["id"] for row in self.rows]


def prepare(page, household, year, params):
    mode = svc.choice(params.get("selection_mode", PER_ITEM), "기부내용 표시 방식", MODES)
    if mode == ALL_ELIGIBLE:
        rows = svc.eligible_donations(page.conn, household["id"], year)
        if not rows:
            raise svc.RuleError("이 축원과 연도에 발급할 수 있는 기부 내역이 없습니다.")
    else:
        rows = svc.selected_receipt_donations(page.conn, household["id"], year, params.get("ledger_ids", ()))
    name, address, identity = svc.receipt_donor_identity(
        household, params.get("donor_name"), params.get("donor_addr"), params.get("donor_birth"),
    )
    donor_review = svc.receipt_review_token(
        page.conn, household["id"], year, rows, name, address, identity, page.user["id"],
    )
    displayed = [[row["id"], row["account_name"], row["memo"]] for row in rows]
    token = db.signed_review(page.conn, "receipt.selection", [page.session_token, mode, donor_review, displayed])
    return Selection(mode, rows, name, address, identity, donor_review, token)


def current_token(selection, fields):
    token = fields.get("selection_token", "")
    return bool(re.fullmatch(r"[0-9a-f]{64}", token) and compare_digest(token, selection.token))


def display_rows(rows, mode):
    if mode == PER_ITEM or not rows:
        return [(row["tx_date"], row["account_name"], row["amount"]) for row in rows]
    first, last = min(row["tx_date"] for row in rows), max(row["tx_date"] for row in rows)
    period = first if first == last else f"{first} ~ {last}"
    return [(period, "금전", sum(row["amount"] for row in rows))]


def display_table(rows, mode):
    return table(("날짜", "구분", "금액"), [
        (h(when), h(label), h(money(amount))) for when, label, amount in display_rows(rows, mode)
    ])


def office_review(page):
    saved = office_profile.recorded(page.conn)
    details = metrics((
        ("사찰명", saved.get("office_name") or "미등록"),
        ("사찰 주소", saved.get("office_address") or "미등록"),
    ))
    return '<div class="receipt-office-review no-print">' + panel("현재 사찰 설정 · 내부 검토용", details) + "</div>"


def review(page, household, year, selection, *, status=HTTPStatus.OK):
    details = (
        ("기부자 성명", selection.donor_name), ("기부자 주소", selection.donor_addr or "주소불명"),
        ("기부자 식별번호", selection.donor_birth), ("기부 연도", year), ("표시 방식", MODES[selection.mode]),
        ("포함 내역", f"{len(selection.rows)}건"), ("검토 합계", money(sum(row["amount"] for row in selection.rows))),
    )
    chosen = table(("날짜", "구분", "입금자명", "내역", "금액"), [
        (h(row["tx_date"]), h(row["account_name"]), h(svc.receipt_payer_label(row)),
         h(row["memo"]), h(money(row["amount"]))) for row in selection.rows
    ])
    scope = (
        hidden("household", household["id"]) + hidden("year", year) + hidden("selection_mode", selection.mode)
        + hidden("donor_name", selection.donor_name) + hidden("donor_addr", selection.donor_addr)
        + hidden("donor_birth", selection.donor_birth)
    )
    if selection.mode != ALL_ELIGIBLE:
        scope += "".join(hidden("ledger_ids", ledger_id) for ledger_id in selection.ids)
    if svc.receipt_donor_mismatches(selection.rows, selection.donor_name):
        label = "납부자와 기부자가 다른 내역 및 기부자 정보를 확인했습니다"
    else:
        label = "기부자 정보와 포함 내역을 확인했습니다"
    confirm = form(
        "/receipts/new", scope + hidden("selection_stage", "issue") + hidden("selection_token", selection.token)
        + check("selection_confirmed", label, required=True) + buttons(button("발급", class_="primary")),
        class_="stack-form",
    )
    edit = form("/receipts/new", scope + hidden("selection_stage", "edit")
                + button("선택과 기부자 수정", class_="secondary"))
    preview = display_table(selection.rows, selection.mode) if selection.mode != PER_ITEM else ""
    body = panel("내부 검토용", metrics(details) + preview)
    body += office_review(page)
    body += panel("포함된 기부 내역", chosen) + buttons(edit, confirm)
    return page.content("기부 내용 검토", body, status=status,
                        back=url("/receipts/new", household=household["id"], year=year))


def issued(page, receipt_id, mode=None):
    related = {"ledger": [item["ledger_id"] for item in svc.receipt_items(page.conn, receipt_id)]}
    if mode:
        related["selection_mode"] = mode
    page.record_update("receipt", receipt_id, {}, svc.get_receipt(page.conn, receipt_id),
                       RECEIPT_AUDIT_VALUES, related=related)
    return page.redirect(f"/receipts/{receipt_id}/print", "receipt-issued")


def submit(page, household, year, params):
    stage = svc.choice(params.get("selection_stage", "review"), "기부내용 작업", ("review", "issue", "edit"))
    if stage == "edit":
        return None, False
    if stage == "review":
        selection = page.attempt(lambda: prepare(page, household, year, params))
        return (review(page, household, year, selection) if selection else None), False
    try:
        selection = prepare(page, household, year, params)
        if not current_token(selection, params):
            raise svc.RuleError(CHANGED)
    except (svc.NotFound, svc.RuleError):
        page.error = CHANGED
        return None, True
    if params.get("selection_confirmed") != "1":
        page.error = "기부자 정보와 포함 내역을 확인해 주세요."
        return review(page, household, year, selection, status=HTTPStatus.UNPROCESSABLE_ENTITY), False
    receipt_id = page.attempt(lambda: svc.issue_receipt(
        page.conn, household["id"], year, selection.ids, donor_name=selection.donor_name,
        donor_addr=selection.donor_addr, donor_birth=selection.donor_birth,
        donor_confirmed=True, donor_review=selection.donor_review, user_id=page.user["id"],
    ))
    return (issued(page, receipt_id, selection.mode) if receipt_id else None), False


def issued_mode(conn, receipt_id):
    # The issue audit is written in the same transaction as the receipt and its line snapshots.
    row = conn.execute("""
        SELECT json_extract(detail_json, '$.related.selection_mode') AS mode
        FROM audit_log
        WHERE action = 'receipt_new' AND entity = 'receipt' AND entity_id = ?
        ORDER BY id LIMIT 1
    """, (receipt_id,)).fetchone()
    return row["mode"] if row and row["mode"] in MODES else PER_ITEM
