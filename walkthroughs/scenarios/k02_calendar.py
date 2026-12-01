"""Calendar navigation and linked registration reminder, using fictional data."""

import re


def calendar_reminder(page, expect, screenshots, ctx):
    page.goto("/schedule?month=2026-11")
    expect(page.get_by_role("heading", name="2026년 11월 달력")).to_be_visible()
    page.get_by_role("link", name="이전 달", exact=True).click()
    expect(page.get_by_role("heading", name="2026년 10월 달력")).to_be_visible()
    page.get_by_role("link", name="다음 해", exact=True).click()
    expect(page.get_by_role("heading", name="2027년 10월 달력")).to_be_visible()
    page.get_by_role("link", name="10년 전", exact=True).click()
    expect(page.get_by_role("heading", name="2017년 10월 달력")).to_be_visible()
    page.get_by_role("link", name="오늘", exact=True).click()
    expect(page.get_by_role("heading", name=re.compile(r"\d{4}-\d{2}-\d{2} 전체일정"))).to_be_visible()
    page.screenshot(path=screenshots / "k02_calendar_today.png", full_page=True)

    page.goto("/schedule?month=2026-12&day=2026-12-31")
    expect(page.get_by_role("link", name="행사 기간 만료 문자 준비")).to_have_attribute(
        "href", "/messages?source=expiry&start_on=2026-12-31&end_on=2026-12-31",
    )
    page.get_by_role("link", name="일정 초안", exact=True).first.click()
    expect(page.get_by_label("날짜", exact=True)).to_have_value("2026-12-31")
    expect(page.get_by_label("제목", exact=True)).to_have_value(re.compile("기간 만료$"))
    expect(page.get_by_label("메모", exact=True)).to_have_value(re.compile("^접수 "))
    title = page.get_by_label("제목", exact=True).input_value()
    page.screenshot(path=screenshots / "k02_calendar_draft.png", full_page=True)
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("일정을 저장했습니다.")
    page.get_by_role("link", name=title, exact=True).click()
    page.get_by_label("메모", exact=True).fill("가상 만료 확인 완료")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_text("가상 만료 확인 완료", exact=True)).to_be_visible()
    page.get_by_role("link", name=title, exact=True).click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="일정삭제", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("일정을 삭제했습니다.")


SCENARIOS = (
    ("K02–K03. 달력 이동·만료 일정 초안", calendar_reminder, ("k02_calendar_today.png", "k02_calendar_draft.png")),
)
