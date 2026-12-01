"""Review a local transfer proof and record a linked expense."""

from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from dataclasses import asdict
from hmac import compare_digest
from pathlib import PureWindowsPath

from .. import bank_receipt, db
from .. import services as svc
from ..web import button, buttons, field, form, hidden, h, input_box, link, money, panel, select_box, table


PATH = "/ledger/bank-evidence"
HEADINGS = ("증빙 거래일", "이체금액", "수수료", "출금금액")
LEDGER_DATE = "현재 장부 거래일"
DATE_MISMATCH = '<span class="badge warning">증빙 거래일과 장부 거래일이 다릅니다.</span>'


def amount_cells(day, principal, fee, withdrawn):
    return h(day), h(money(principal)), h(money(fee)), h(money(withdrawn))


def date_mismatch(source):
    return DATE_MISMATCH if source["ledger_id"] is not None and source["ledger_tx_date"] != source["tx_date"] else ""


def intake(page):
    if page.fields is None:
        rows = []
        for row in bank_receipt.drafts(page.conn):
            path = f'{PATH}/{row["id"]}'
            amounts = amount_cells(row["tx_date"], row["principal"], row["fee"], row["withdrawn"])
            status = "검토 대기" if row["ledger_id"] is None else f'장부 연결 · {row["ledger_status"]}'
            rows.append((link(row["source_name"], path), *amounts, h(row["ledger_tx_date"] or "—"),
                         h(status) + " " + date_mismatch(row)))
        upload = field("이체 증빙 PDF 사본", input_box, "file", required=True, type="file", accept=".pdf")
        body = panel("증빙 가져오기", form(PATH, upload + buttons(button("증빙 검토", class_="primary")),
                                            enctype="multipart/form-data", class_="stack-form"))
        body += panel("증빙 목록", table(("증빙", *HEADINGS, LEDGER_DATE, "상태"), rows, "등록한 증빙이 없습니다."))
        return page.content("이체 증빙", body, back="/ledger")

    stage = svc.choice(page.fields.get("stage"), "증빙 단계", ("upload", "confirm"))
    filename = svc.clean(PureWindowsPath(page.fields.get("filename", "")).name, "파일 이름",
                         required=True, limit=255)
    if not filename.lower().endswith(".pdf"):
        raise svc.RuleError("이체 증빙의 PDF 사본을 선택해 주세요.")
    if stage == "upload":
        raw = page.fields["file"]
    else:
        try:
            raw = b64decode(page.fields.get("payload", "").encode("ascii"), altchars=b"-_", validate=True)
        except (Base64Error, UnicodeEncodeError) as exc:
            raise svc.RuleError("증빙 사본을 다시 선택해 주세요.") from exc
    digest, proof = bank_receipt.parse_pdf(raw)
    reviewed = db.signed_review(page.conn, "bank_evidence", [page.user["id"], filename, digest, asdict(proof)])
    if stage == "confirm":
        supplied = page.fields.get("token", "")
        if not compare_digest(reviewed.encode("ascii"), supplied.encode("utf-8")):
            raise svc.RuleError("검토한 증빙이 달라졌습니다. 다시 검토해 주세요.")
        draft_id, created = bank_receipt.store_draft(page.conn, digest, filename, proof)
        if created:
            page.record_write("bank_evidence", draft_id, "source", "tx_date", "amounts")
        else:
            page.replayed = True
        return page.redirect(f"{PATH}/{draft_id}", "bank-evidence-saved")
    body = table(HEADINGS, [amount_cells(proof.date, proof.principal, proof.fee, proof.withdrawn)])
    controls = (
        hidden("filename", filename) + hidden("stage", "confirm") + hidden("token", reviewed)
        + hidden("payload", urlsafe_b64encode(raw).decode("ascii"))
        + buttons(button("증빙 초안 저장", class_="primary"))
    )
    return page.content("이체 증빙 확인", panel("PDF 표시 내용", body + form(PATH, controls)), back=PATH)


def detail(page, draft_value):
    draft_id = svc.record_id(draft_value, "증빙")
    source = bank_receipt.draft(page.conn, draft_id)
    path = f"{PATH}/{draft_id}"
    cells = amount_cells(source["tx_date"], source["principal"], source["fee"], source["withdrawn"])
    confirmed = db.signed_review(page.conn, "bank_evidence_post", [page.user["id"], dict(source)])
    if page.fields is not None:
        if not svc.flag(page.fields.get("checked")):
            raise svc.RuleError("사찰의 출금 증빙과 장부를 대조해 주세요.")
        supplied = page.fields.get("token", "")
        if not compare_digest(supplied.encode("utf-8"), confirmed.encode("ascii")):
            raise svc.RuleError("검토 이후 증빙 초안이 달라졌습니다. 다시 확인해 주세요.")
        entry_id = bank_receipt.record_expense(
            page.conn, draft_id, account_id=page.fields.get("account_id"), method=page.fields.get("method"),
            memo=page.fields.get("memo"), worker=page.user["display_name"],
        )
        page.record_write("ledger", entry_id, "expense", "bank_evidence",
                          related={"bank_evidence": draft_id, "source_digest": source["digest"]})
        return page.redirect(path, "bank-evidence-posted")
    linked = source["ledger_id"] is not None
    headings = (*HEADINGS, LEDGER_DATE) if linked else HEADINGS
    if linked:
        cells += (h(source["ledger_tx_date"] or "—"),)
    body = panel("증빙", f'<p>{h(source["source_name"])}</p>' + date_mismatch(source) + table(headings, [cells]))
    if linked:
        body += buttons(link("연결 장부 내역", f'/ledger/{source["ledger_id"]}/edit', class_="button primary"))
    else:
        accounts = tuple(
            (row["id"], f'{row["root_name"]} › {row["middle_name"]} › {row["name"]}')
            for row in svc.accounts(page.conn) if row["direction"] == "지출" and row["level"] == "목"
        )
        controls = (
            field("계정명(목)", select_box, "account_id", (("", "선택"), *accounts), required=True)
            + field("지급 통장", select_box, "method", (("", "선택"), "통장1", "통장2", "기타"), required=True)
            + field("내역", input_box, "memo", "농협 이체 증빙", maxlength=2000)
            + field("사찰 출금액과 중복 거래 여부를 확인했습니다", input_box, "checked", "1",
                    type="checkbox", required=True)
            + hidden("token", confirmed)
            + buttons(button("표시 출금액을 지출로 기록", class_="primary"))
        )
        hint = "<p>증빙에 표시된 출금금액을 사용합니다. 수수료는 증빙과 실제 통장 내역을 함께 확인합니다.</p>"
        body += panel("지출 초안", hint + form(path, controls, class_="form-grid"))
    return page.content("이체 증빙 초안", body, back=PATH)
