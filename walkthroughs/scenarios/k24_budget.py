"""Budget and monthly cash-flow checks using the fictional office ledger."""


def budget_and_flow(page, expect, screenshots, ctx):
    page.goto("/accounting?kind=년&period=2026")
    page.get_by_role("link", name="연간 예산", exact=True).click()
    budget = page.get_by_role("row").filter(has_text="시주금")
    budget.get_by_role("link", name="예산 등록").click()
    page.get_by_label("예산 금액 (원)", exact=True).fill("128000")
    page.get_by_role("button", name="예산 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("연간 예산을 저장했습니다.")
    expect(budget).to_contain_text("128,000원")
    page.get_by_role("link", name="인쇄 미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="연간 예산 미리보기", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "k24_annual_budget.png", full_page=True)

    page.goto("/accounting?kind=년&period=2026")
    page.get_by_role("link", name="월별 자금 흐름", exact=True).click()
    page.get_by_label("장부 기준", exact=True).select_option("결산")
    page.get_by_role("button", name="조회", exact=True).click()
    expect(page.get_by_text("2026년 · 결산 거래 · 전체 계정 · 거래일 기준 (원)", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="1월", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="12월", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "k24_monthly_cash_flow.png", full_page=True)


SCENARIOS = (
    ("K24. 연간 예산 편성·월별 자금 흐름", budget_and_flow,
     ("k24_annual_budget.png", "k24_monthly_cash_flow.png")),
)
