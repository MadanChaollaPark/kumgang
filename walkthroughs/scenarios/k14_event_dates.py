"""Reviewed event dates and a competing browser-tab edit on fictional data."""

from urllib.parse import urlencode


def reviewed_dates(page, expect, screenshots, ctx):
    page.goto("/events?" + urlencode({"year": "2026", "category": "일반행사"}))
    page.get_by_role("link", name="정기 관음기도", exact=True).click()
    detail = page.url
    page.get_by_role("link", name="시작일 / 만료일 변경", exact=True).click()
    page.get_by_label("새 만료일", exact=True).fill("2026-12-30")
    page.get_by_role("button", name="기간 변경 검토", exact=True).click()
    expect(page.get_by_role("heading", name="행사 기간 변경 검토")).to_be_visible()
    other = page.context.new_page()
    try:
        other.goto(detail)
        other.get_by_label("비고", exact=True).fill("가상 개별 행사 메모")
        other.get_by_role("button", name="저장", exact=True).click()
        expect(other.get_by_role("status")).to_have_text("행사를 저장했습니다.")
    finally:
        other.close()
    page.get_by_label("변경할 기간과 적용 대상을 확인했습니다", exact=True).check()
    page.get_by_role("button", name="행사 기간 확정", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("검토한 뒤 행사 또는 연결 내역")
    expect(page.get_by_label("새 만료일", exact=True)).to_have_value("2026-12-30")
    page.get_by_role("button", name="기간 변경 검토", exact=True).click()
    expect(page.get_by_role("cell", name="2026-12-30", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "k14_event_dates_review.png", full_page=True)
    page.get_by_label("변경할 기간과 적용 대상을 확인했습니다", exact=True).check()
    page.get_by_role("button", name="행사 기간 확정", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("검토한 행사 기간을 저장했습니다.")
    expect(page.get_by_label("만료일", exact=True)).to_have_value("2026-12-30")
    expect(page.get_by_label("비고", exact=True)).to_have_value("가상 개별 행사 메모")


SCENARIOS = (
    ("K14. 행사 기간 검토와 다른 화면 편집 확인", reviewed_dates, ("k14_event_dates_review.png",)),
)
