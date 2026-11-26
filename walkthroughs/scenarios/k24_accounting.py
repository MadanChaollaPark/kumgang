"""가상 자료로 기간 결산과 보고서 출력을 확인한다."""

from urllib.parse import parse_qsl, urlencode, urlsplit


LABELS = (
    ("/accounting", "회계관리", "heading"),
    ("/accounting", "결산 단위", None),
    ("/accounting", "기간", None),
    ("/accounting", "계정과목", None),
    ("/accounting", "결제일자", None),
    ("/accounting", "계표 미리보기", "button"),
    ("/accounting", "결의서 미리보기", "button"),
    ("/accounting", "총계정원장 미리보기", "button"),
    ("/accounting/close", "기간 결산", "heading"),
    ("/accounting/close", "기간", None),
    ("/accounting/close", "기간 결산 처리", "button"),
    ("/accounting/close?kind=%EC%9B%94&period=2040-12", "다시 열기 사유", None),
    ("/accounting/signers", "발의자", None),
    ("/accounting/signers", "정리자", None),
    ("/accounting/signers", "작성자", None),
    ("/accounting/signers", "결재란 저장", "button"),
    ("/accounting/schedule", "계표 미리보기", "heading"),
    ("/accounting/resolution", "수입·지출결의서 미리보기", "heading"),
    ("/accounting/general-ledger", "총계정원장 미리보기", "heading"),
    ("/accounting/general-ledger", "인쇄", "button"),
)


def ledger_entry(page, expect, day, direction, account, amount, memo):
    page.goto("/ledger/new")
    page.get_by_label("날짜", exact=True).fill(day)
    page.get_by_label("수입/지출", exact=True).select_option(direction)
    page.get_by_label("계정명(목)", exact=True).select_option(label=account)
    page.get_by_label("금액 (원)", exact=True).fill(str(amount))
    page.get_by_label("내역", exact=True).fill(memo)
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("수입지출 내역을 저장했습니다.")


def select_period(page, kind, period):
    page.get_by_label("결산 단위", exact=True).select_option(kind)
    field = page.get_by_label("기간", exact=True)
    field.fill(period)
    field.press("Enter")


def confirmed_click(page, name):
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name=name, exact=True).click()


def close_queued_day(page, expect, day):
    back = page.url
    page.get_by_role("link", name=f"{day} 일일 결산", exact=True).click()
    expect(page.get_by_label("날짜", exact=True)).to_have_value(day)
    confirmed_click(page, "일일 결산 처리")
    expect(page.get_by_role("status")).to_have_text("일일 결산을 완료했습니다.")
    page.goto(back)


def finish_period(page, expect):
    confirmed_click(page, "기간 결산 처리")
    expect(page.get_by_role("status")).to_have_text("기간 결산을 완료했습니다.")


def accounting_period_and_prints(page, expect, screenshots, ctx):
    income_account = "보시금 › 시주금 › 시주금"
    expense_account = "운영비 › 일반운영비 › 사무용품비"
    ledger_entry(page, expect, "2040-12-31", "수입", income_account, 30_000, "가상 전기 보시")
    page.locator("nav").get_by_text("회계관리", exact=True).click()
    expect(page.get_by_label("결산 단위", exact=True)).to_be_focused()
    select_period(page, "월", "2040-12")
    page.get_by_role("link", name="기간 결산", exact=True).click()
    close_queued_day(page, expect, "2040-12-31")
    finish_period(page, expect)
    select_period(page, "년", "2040")
    finish_period(page, expect)

    ledger_entry(page, expect, "2041-01-03", "수입", income_account, 50_000, "가상 새해 보시")
    ledger_entry(page, expect, "2041-01-03", "지출", expense_account, 12_000, "가상 종이 구입")
    page.goto("/accounting/close")
    select_period(page, "월", "2041-01")
    expect(page.get_by_role("button", name="기간 결산 처리", exact=True)).to_be_disabled()
    blocked = page.request.post("/accounting/close", form={"kind": "월", "period": "2041-01"})
    assert blocked.status == 422
    assert "2041-01-03 일일 결산" in blocked.text()
    close_queued_day(page, expect, "2041-01-03")
    select_period(page, "년", "2041")
    expect(page.get_by_role("heading", name="월 결산이 필요한 달", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="기간 결산 처리", exact=True)).to_be_disabled()
    page.get_by_role("link", name="2041-01 월 결산 확인", exact=True).click()
    finish_period(page, expect)
    expect(page.get_by_role("definition")).to_have_text(["50,000원", "12,000원", "2건", "30,000원", "68,000원"])
    month_location = urlsplit(page.url)
    month_query = urlencode([(key, value) for key, value in parse_qsl(month_location.query) if key != "notice"])
    month_url = f"{month_location.path}?{month_query}"
    reopen_path = page.locator('form[action$="/reopen"]').get_attribute("action")

    page.get_by_role("button", name="로그아웃", exact=True).click()
    ctx.login("viewer", ctx.viewer_password)
    page.goto(month_url)
    expect(page.get_by_role("button", name="결산 다시 열기", exact=True)).to_have_count(0)
    denied = page.request.post(reopen_path, form={"reason": "가상 조회 권한 확인"})
    assert denied.status == 403
    page.get_by_role("button", name="로그아웃", exact=True).click()
    ctx.login("admin", ctx.admin_password)

    ledger_entry(page, expect, "2041-01-09", "수입", income_account, 8_000, "가상 추가 보시")
    page.goto(month_url)
    expect(page.get_by_text("장부 변경 · 재결산 필요", exact=True)).to_be_visible()
    page.get_by_label("다시 열기 사유", exact=True).fill("가상 추가 보시 대조")
    confirmed_click(page, "결산 다시 열기")
    expect(page.get_by_role("status")).to_have_text("기간 결산을 다시 열었습니다.")
    expect(page.get_by_text("최근 재개 사유 가상 추가 보시 대조", exact=True)).to_be_visible()
    close_queued_day(page, expect, "2041-01-09")
    finish_period(page, expect)
    expect(page.get_by_role("definition")).to_have_text(["58,000원", "12,000원", "3건", "30,000원", "76,000원"])
    assert page.locator('form[action$="/reopen"]').get_attribute("action") == reopen_path
    page.screenshot(path=screenshots / "k24_closed.png", full_page=True)

    page.get_by_role("link", name="계표 미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="계표 미리보기", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="인쇄", exact=True)).to_be_enabled()
    expect(page.get_by_role("definition")).to_have_text(["58,000원", "12,000원", "3건", "46,000원"])
    expect(page.get_by_role("cell", name=income_account, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=expense_account, exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "k24_schedule.png", full_page=True)

    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_role("link", name="결재란 설정", exact=True).click()
    for label, name in (("발의자", "가상 연심"), ("정리자", "가상 연바다"), ("작성자", "가상 연도현")):
        page.get_by_label(label, exact=True).fill(name)
    save = page.get_by_role("button", name="결재란 저장", exact=True)
    save.click()
    expect(page.get_by_role("status")).to_have_text("결재란 설정을 저장했습니다.")
    page.get_by_label("정리자", exact=True).fill("가상 연나래")
    save.click()
    expect(page.get_by_label("정리자", exact=True)).to_have_value("가상 연나래")

    page.get_by_role("link", name="돌아가기", exact=True).click()
    select_period(page, "월", "2041-01")
    page.get_by_label("결제일자", exact=True).fill("2041-02-01")
    page.get_by_role("button", name="결의서 미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="수입결의서", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="지출결의서", exact=True)).to_be_visible()
    expect(page.get_by_text("결제일자 2041-02-01", exact=True)).to_have_count(2)
    expect(page.get_by_text("정리자 가상 연나래 (서명)", exact=True)).to_have_count(2)
    expect(page.get_by_text("정리자 가상 연바다 (서명)", exact=True)).to_have_count(0)

    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_label("계정과목", exact=True).select_option(label=f"수입 · 목 · {income_account}")
    page.get_by_role("button", name="총계정원장 미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="총계정원장 미리보기", exact=True)).to_be_visible()
    history = page.locator(".print-paper tbody tr")
    expect(history).to_have_count(3)
    expect(history.nth(1)).to_contain_text("가상 새해 보시")
    expect(history.nth(2)).to_contain_text("가상 추가 보시")
    balances = [int(row.split("원")[0].replace(",", "")) for row in history.locator("td:last-child").all_text_contents()]
    assert balances[1] - balances[0] == 50_000 and balances[2] - balances[1] == 8_000, balances

    page.goto(month_url)
    select_period(page, "년", "2041")
    finish_period(page, expect)
    expect(page.get_by_role("definition")).to_have_text(["58,000원", "12,000원", "3건", "30,000원", "76,000원"])


SCENARIOS = (("K24. 기간 결산·다시 열기 및 회계 인쇄", accounting_period_and_prints,
              ("k24_closed.png", "k24_schedule.png")),)
