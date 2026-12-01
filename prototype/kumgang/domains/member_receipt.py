"""K21 가족사항에서 시주 내역을 연결해 개인 기부금영수증을 발급한다."""

from hmac import compare_digest

from .. import db, services as svc
from ..web import (
    RECEIPT_AUDIT_VALUES, address, badge, button, buttons, check, field, form, h, hidden,
    household_label, input_box, link, money, panel, table, url,
)
from . import receipt_selection


DEFAULT_CLASS = "종교단체 기부금"
PAYER_CONFIRM = "납부자와 기부자가 다름을 확인했습니다"


def issue(page, household_id, member_id):
    params = page.fields or {}
    submitted_revision = params.get("issue_revision", "")
    family_path = f"/chukwon/{household_id}"
    # 삭제 후 같은 ID로 다시 등록해도 이전 발급 화면을 사용할 수 없다.
    member_revision = page.conn.execute("""
        SELECT MAX(id) FROM audit_log WHERE entity = 'member' AND entity_id = ?
    """, (member_id,)).fetchone()[0]
    try:
        member = svc.get_member(page.conn, household_id, member_id)
    except svc.NotFound:
        if submitted_revision:
            page.error = "가족 정보가 변경되었습니다. 축원문에서 발급 대상을 다시 선택해 주세요."
            return page.content("개인 기부금영수증 발급", "", back=family_path + "#family", status=409)
        raise
    household = svc.get_household(page.conn, household_id)
    path = f"{family_path}/member/{member_id}/receipt"
    year_source = params if page.fields is not None else page.query
    year = svc.number(year_source.get("year", db.today().year), "기부 연도", 1900, 9999)
    donor_name = member["name"]
    household_name = household_label(household)
    household_address = address(household)
    donor_addr = params.get("donor_addr", household_address)
    donation_class = svc.clean(params.get("donation_class", DEFAULT_CLASS), "유형", required=True, limit=80)
    donor_id = page.attempt(lambda: svc.masked_donor_id(params.get("donor_birth")))

    ledger_ids = svc.selected_ids(params.get("ledger_ids", ()), "기부 내역")
    donations = svc.eligible_donations(page.conn, household_id, year)
    review_columns = ("id", "tx_date", "account_id", "account_name", "payer_name", "payer_defaulted", "memo", "amount")
    listed_donations = [[row[key] for key in review_columns] for row in donations]
    issue_revision = db.signed_review(page.conn, "member_receipt.form", [
        dict(member), member_revision, household_name, household_address, year, listed_donations, page.user["id"],
    ])
    selected = [row for row in donations if row["id"] in ledger_ids]
    mismatches = svc.receipt_donor_mismatches(selected, donor_name)
    confirmed = params.get("donor_confirmed") == "1"
    submitted_review = params.get("donor_review", "")
    core_review = member_review = ""
    if donor_id and selected and (mismatches or confirmed or submitted_review):
        core_review = svc.receipt_review_token(
            page.conn, household_id, year, selected, donor_name, donor_addr, donor_id, page.user["id"]
        )
        member_review = db.signed_review(page.conn, "member_receipt", [issue_revision, donation_class, core_review])

    form_changed = not (
        submitted_revision.isascii() and compare_digest(submitted_revision, issue_revision)
    )
    payer_review_changed = submitted_review and not (
        submitted_review.isascii() and compare_digest(submitted_review, member_review)
    )
    stale = False
    if page.fields is not None and form_changed:
        stale = bool(submitted_revision)
        page.error = ("가족 정보나 시주 내역이 변경되었습니다. 화면을 다시 확인한 뒤 발급해 주세요." if stale
                      else "발급 화면을 다시 열고 시주 내역을 확인해 주세요.")
    elif page.fields is not None and donor_id is not None and payer_review_changed:
        stale = True
        page.error = "선택한 기부 내역과 기부자 정보를 다시 확인해 주세요."
    elif page.fields is not None and donor_id is not None:
        receipt_id = page.attempt(lambda: svc.issue_receipt(
            page.conn, household_id, year, ledger_ids, donor_name=donor_name, donor_addr=donor_addr,
            donor_birth=donor_id, donor_confirmed=confirmed, donor_review=core_review if submitted_review else "",
            user_id=page.user["id"],
        ))
        if receipt_id is not None:
            # 요청 트랜잭션 안에서 영수증, 시주 항목, 가족 연결과 감사 기록을 함께 저장한다.
            page.conn.execute("UPDATE receipt SET member_id = ?, donation_class = ? WHERE id = ?",
                              (member_id, donation_class, receipt_id))
            page.record_update("receipt", receipt_id, {}, svc.get_receipt(page.conn, receipt_id),
                               RECEIPT_AUDIT_VALUES | {"member_id"},
                               related={"household": household_id, "member": member_id, "ledger": ledger_ids})
            return page.redirect(f"/member-receipts/{receipt_id}/print", "member-receipt-issued")

    filters = field("기부 연도", input_box, "year", year, type="number",
                    min=1900, max=9999, required=True, autofocus=True)
    filters += buttons(button("시주내역 조회", class_="primary"))
    body = panel("발급 대상",
                 f'<p class="record-line">{h(household_name)} · {h(donor_name)}</p>'
                 + form(path, filters, method="get", class_="filters"))
    body += receipt_selection.office_review(page)
    body += _issue_form(path, year, donations, ledger_ids, donor_name, donor_addr, donor_id, donation_class,
                        issue_revision, member_review, mismatches)
    body += _member_history(page, household_id, member_id)
    return page.content("개인 기부금영수증 발급", body,
                        actions=link("기부금발급내역", url("/receipts", household=household_id),
                                     class_="button secondary"),
                        back=family_path + "#family", status=409 if stale else page.error_status())


def _issue_form(path, year, donations, ledger_ids, donor_name, donor_addr, donor_id, donation_class,
                issue_revision, member_review, mismatches):
    controls = (
        field("기부자 성명", input_box, "donor_name", donor_name, readonly=True)
        + field("유형", input_box, "donation_class", donation_class, maxlength=80, required=True)
        + field("기부자 주소", input_box, "donor_addr", donor_addr, maxlength=400, wide=True)
        + field("기부자 식별번호 (뒷자리 가림)", input_box, "donor_birth",
                donor_id or svc.MASKED_DONOR_ID, maxlength=14)
    )
    entries = []
    for row in donations:
        row_id = row["id"]
        label = f'{row["tx_date"]} {row["account_name"]} 거래 {row_id}번 선택'
        entries.append((
            check("ledger_ids", label, row_id in ledger_ids, row_id),
            h(row["tx_date"]), h(row["account_name"]), h(svc.receipt_payer_label(row)),
            h(row["memo"]), h(money(row["amount"])),
        ))
    eligible = table(("선택", "날짜", "구분", "입금자명", "내역", "금액"), entries,
                     "이 연도에 발급할 수 있는 시주 내역이 없습니다.")
    review = ""
    if member_review:
        label = PAYER_CONFIRM if mismatches else "선택한 기부 내역과 기부자 정보를 확인했습니다"
        review = check("donor_confirmed", label, required=True) + hidden("donor_review", member_review)
    return panel("기부자 정보 및 시주 내역", form(
        path, hidden("year", year) + hidden("issue_revision", issue_revision)
        + f'<div class="form-grid">{controls}</div>' + eligible + review
        + buttons(button("발급", class_="primary", disabled=not donations)), class_="stack-form",
        data_confirm="선택한 시주 내역으로 개인 기부금영수증을 발급하시겠습니까?"
    ))


def _member_history(page, household_id, member_id):
    entries = [
        (link(row["receipt_no"], f'/member-receipts/{row["id"]}/print'),
         h(row["year"]), h(money(row["total"])), badge("취소" if row["voided_at"] else "발급"))
        for row in svc.receipts(page.conn, household_id) if row["member_id"] == member_id
    ]
    return panel("개인 발급내역", table(("일련번호", "기부 연도", "금액", "상태"), entries,
                                   "이 가족의 개인 발급내역이 없습니다."))


def print_copies(page, receipt_id):
    receipt = svc.get_receipt(page.conn, receipt_id)
    if receipt["member_id"] is None or not receipt["donation_class"]:
        raise svc.NotFound("개인 기부금영수증을 찾을 수 없습니다.")
    rows = [
        (h(item["tx_date"]), h(item["account_name"]), h(money(item["amount"])))
        for item in svc.receipt_items(page.conn, receipt_id)
    ]
    voided = bool(receipt["voided_at"])
    details = (
        ("일련번호", receipt["receipt_no"]), ("기부 연도", receipt["year"]),
        ("기부자 성명", receipt["donor_name"]), ("기부자 주소", receipt["donor_addr"] or "주소불명"),
        ("기부자 식별번호", svc.statement_identifier(receipt["donor_birth"]) or svc.MASKED_DONOR_ID),
        ("유형", receipt["donation_class"]), ("기부금 단체", "연화사"),
        ("단체 주소", "가상시 연꽃로 1"), ("고유번호", "000-00-00000"),
    )
    details_html = "".join(f"<div><dt>{h(label)}</dt><dd>{h(value)}</dd></div>" for label, value in details)
    total = receipt["total"]
    certificate = (
        '<p class="hint">연화사 시제품 · 견본</p>'
        f'<dl class="print-details">{details_html}</dl><h3>기부내용</h3>'
        + table(("날짜", "구분", "금액"), rows)
        + f'<p class="receipt-total">합계 <strong>{h(money(total))}</strong> '
          f'<span>금 {h(svc.korean_amount(total))}원정</span></p>'
          f'<div class="receipt-sign"><p>발급일 <time>{h(receipt["issued_on"])}</time></p>'
          '<p>연화사 <span class="seal">(직인)</span></p></div>'
    )
    watermark = ""
    if voided:
        watermark = '<strong class="void-watermark">취소</strong>'
        certificate += (f'<p class="receipt-cancel">취소일 {h(receipt["voided_at"][:10])}'
                        f' · 취소 사유 {h(receipt["void_reason"])}</p>')
    sheets = "".join(
        f'<article class="print-paper receipt-sheet" aria-label="{h(copy)}">{watermark}'
        f'<h2>개인 기부금영수증 · {h(copy)}</h2>{certificate}</article>'
        for copy in ("기부자용", "보관용")
    )
    stack_class = "print-stack no-print" if voided else "print-stack"
    return page.print_document("개인 기부금영수증 미리보기", f'<div class="{stack_class}">{sheets}</div>',
                               url("/receipts", household=receipt["household_id"]), printable=not voided)
