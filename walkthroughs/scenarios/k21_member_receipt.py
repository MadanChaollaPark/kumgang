"""가족사항에서 개인 영수증 발급, 취소, 정정과 두 부 인쇄를 확인한다."""


PAYER_CONFIRM = "납부자와 기부자가 다름을 확인했습니다"
DONOR_ID_LABEL = "기부자 식별번호 (뒷자리 가림)"
CAPTURE = "k21_two_copies.png"
VOID_CAPTURE = "k21_voided.png"

LABELS = (
    ("{family}", "가족사항", "heading"),
    ("{form}", "기부 연도", None),
    ("{form}", "시주내역 조회", "button"),
    ("{form}", "기부자 성명", None),
    ("{form}", "기부자 주소", None),
    ("{form}", "유형", None),
    ("{form}", DONOR_ID_LABEL, None),
    ("{form}", "{day} 시주금 거래 {ledger_id}번 선택", None),
    ("{form}", "발급", "button"),
    ("{issue}#review", PAYER_CONFIRM, None),
    ("{print}", "개인 기부금영수증 미리보기", "heading"),
    ("{print}", "개인 기부금영수증 · 기부자용", "heading"),
    ("{print}", "개인 기부금영수증 · 보관용", "heading"),
    ("{print}", "인쇄", "button"),
    ("{history}", "{receipt_no}", "link"),
    ("{core}", "인쇄", "button"),
    ("{core}", "취소 사유", None),
    ("{core}", "영수증 취소", "button"),
)


def add_income(page, expect, household, account, memo, amount):
    page.goto("/ledger/new")
    day = page.get_by_label("날짜", exact=True).input_value()
    page.get_by_label("수입/지출", exact=True).select_option("수입")
    page.get_by_label("계정명(목)", exact=True).select_option(label=account)
    page.get_by_label("금액 (원)", exact=True).fill(str(amount))
    page.get_by_label("축원", exact=True).select_option(label=household)
    page.get_by_label("입금자명", exact=True).fill("가상대리납부")
    page.get_by_label("내역", exact=True).fill(memo)
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("수입지출 내역을 저장했습니다.")
    return day


def issue_after_payer_review(page, expect, memo):
    expect(page.get_by_role("checkbox")).to_have_count(1)
    line = page.get_by_role("row").filter(has=page.get_by_role("cell", name=memo, exact=True))
    expect(line.get_by_role("cell", name="가상대리납부", exact=True)).to_be_visible()
    line.get_by_role("checkbox").check()
    issue = page.get_by_role("button", name="발급", exact=True)
    page.once("dialog", lambda dialog: dialog.accept())
    issue.click()
    expect(page.get_by_role("alert")).to_contain_text("납부자와 기부자가 다른 내역을 확인해 주세요.")
    expect(line.get_by_role("checkbox")).to_be_checked()
    confirmation = page.get_by_label(PAYER_CONFIRM, exact=True)
    expect(confirmation).not_to_be_checked()
    confirmation.check()
    page.once("dialog", lambda dialog: dialog.accept())
    issue.click()
    expect(page.get_by_role("status")).to_have_text("개인 기부금영수증을 발급했습니다.")


def member_receipt_copies_and_correction(page, expect, screenshots, ctx):
    donor, head = "가상봄나리", "가상별가람"
    address, corrected_address = "가상시 연꽃로 640 가상동 101호", "가상시 연꽃로 640 가상동 102호"
    memo = "가상 봄맞이 시주"
    back = page.get_by_role("link", name="돌아가기", exact=True)

    page.goto("/chukwon/new")
    page.get_by_label("대주 성명", exact=True).fill(head)
    page.get_by_label("도로명주소", exact=True).fill("가상시 연꽃로 640")
    page.get_by_label("상세주소", exact=True).fill("가상동 101호")
    page.get_by_label("우편번호", exact=True).press("Enter")
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    household_path = page.url.split("?")[0]
    household = page.locator(".record-line strong").inner_text()
    page.get_by_role("link", name="가족입력", exact=True).click()
    page.get_by_label("성명", exact=True).fill(donor)
    relation = page.get_by_label("관계", exact=True)
    relation.fill("배우자")
    relation.press("Enter")
    expect(page.get_by_role("status")).to_have_text("가족 정보를 저장했습니다.")

    day = add_income(page, expect, household, "보시금 › 시주금 › 시주금", memo, 125_000)
    add_income(page, expect, household, "행사수입 › 행사 동참금 › 기도", "가상 기도 회비", 20_000)
    page.goto(household_path + "#family")
    member_entry = page.get_by_role("link", name=f"{donor} 개인 기부금영수증", exact=True)
    member_entry.click()
    year = page.get_by_label("기부 연도", exact=True)
    expect(year).to_be_focused()
    expect(year).to_have_value(day[:4])
    year.press("Enter")
    expect(page.get_by_label("기부자 성명", exact=True)).to_have_value(donor)
    expect(page.get_by_label("기부자 주소", exact=True)).to_have_value(address)
    expect(page.get_by_label("유형", exact=True)).to_have_value("종교단체 기부금")
    expect(page.get_by_label(DONOR_ID_LABEL, exact=True)).to_have_value("******-*******")
    expect(page.get_by_role("cell", name="가상 기도 회비", exact=True)).to_have_count(0)
    issue_after_payer_review(page, expect, memo)
    first_url = page.url
    first_no = f"{day[:4]}-0001"
    expect(page.get_by_role("article", name="기부자용", exact=True)).to_contain_text(first_no)

    back.click()
    first_entry = page.get_by_role("row").filter(has=page.get_by_role("link", name=first_no, exact=True))
    expect(first_entry.get_by_role("cell", name=donor, exact=True)).to_be_visible()
    first_entry.get_by_role("link", name=first_no, exact=True).click()
    print_button = page.get_by_role("button", name="인쇄", exact=True)
    expect(print_button).to_be_enabled()
    void_reason = "가상 기부자 주소 정정"
    page.get_by_label("취소 사유", exact=True).fill(void_reason)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="영수증 취소", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("기부금영수증을 취소했습니다.")
    expect(print_button).to_be_disabled()
    expect(page.get_by_role("article")).to_contain_text(first_no)
    page.emulate_media(media="print")
    expect(page.get_by_role("article", include_hidden=True)).to_be_hidden()
    page.emulate_media(media="screen")

    page.goto(first_url.split("?")[0])
    expect(print_button).to_be_disabled()
    expect(page.locator(".void-watermark")).to_have_text(["취소", "취소"])
    for copy in ("기부자용", "보관용"):
        sheet = page.get_by_role("article", name=copy, exact=True)
        expect(sheet).to_be_visible()
        for value in (first_no, donor, address, "125,000원", void_reason):
            expect(sheet).to_contain_text(value)
    page.emulate_media(media="print")
    for copy in ("기부자용", "보관용"):
        expect(page.get_by_role("article", name=copy, exact=True, include_hidden=True)).to_be_hidden()
    page.emulate_media(media="screen")
    page.screenshot(path=screenshots / VOID_CAPTURE, full_page=True)
    back.click()
    expect(first_entry.get_by_role("cell", name="취소", exact=True)).to_be_visible()
    back.click()
    member_entry.click()
    expect(page.get_by_role("link", name=first_no, exact=True)).to_have_attribute(
        "href", first_url.removeprefix(ctx.base_url).split("?")[0])
    page.get_by_label("기부자 주소", exact=True).fill(corrected_address)
    issue_after_payer_review(page, expect, memo)

    for copy in ("기부자용", "보관용"):
        sheet = page.get_by_role("article", name=copy, exact=True)
        expect(sheet).to_be_visible()
        for text in (f"{day[:4]}-0002", donor, corrected_address, "종교단체 기부금", "125,000원", "(직인)"):
            expect(sheet).to_contain_text(text)
    expect(page.get_by_role("article")).to_have_count(2)
    expect(print_button).to_be_enabled()
    page.evaluate("window.print = () => { window.didPrint = true; }")
    print_button.click()
    assert page.evaluate("window.didPrint") is True
    page.screenshot(path=screenshots / CAPTURE, full_page=True)


SCENARIOS = (("K21. 가족 개인 영수증 발급·취소·재발급과 두 부 인쇄",
              member_receipt_copies_and_correction, (CAPTURE, VOID_CAPTURE)),)
