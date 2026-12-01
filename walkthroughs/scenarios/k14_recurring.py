"""Recurring event registration and fee validation with fictional records."""

from urllib.parse import urlencode


def recurring_event(page, expect, screenshots, ctx):
    page.goto("/events/new?" + urlencode({"year": "2032", "category": "정기행사"}))
    expect(page.get_by_label("회비구분", exact=True)).to_have_value("월회비")
    page.get_by_label("행사명", exact=True).fill("가상 정기 법회")
    page.get_by_label("금액 (원)", exact=True).fill("17000")
    page.get_by_label("회비구분", exact=True).select_option("동참금")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("정기행사는 회비구분이 월회비만 가능합니다.")
    page.get_by_label("회비구분", exact=True).select_option("월회비")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("행사를 저장했습니다.")
    row = page.get_by_role("row").filter(has_text="가상 정기 법회")
    expect(row).to_contain_text("월회비")
    expect(page.get_by_role("columnheader", name="우편물수")).to_be_visible()
    row.get_by_role("link", name="가상 정기 법회", exact=True).click()
    page.get_by_role("link", name="다른 연도로 복사", exact=True).click()
    expect(page.get_by_label("행사분류", exact=True)).to_have_value("정기행사")
    expect(page.get_by_label("회비구분", exact=True)).to_have_value("월회비")
    page.screenshot(path=screenshots / "k14_recurring_copy.png", full_page=True)


SCENARIOS = (
    ("K14. 정기행사 월회비 검증과 복사", recurring_event, ("k14_recurring_copy.png",)),
)
