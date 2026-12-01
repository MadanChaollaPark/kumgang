"""Search, correct and print a fictional memorial record."""

import re


CAPTURES = ("k08_memorial_search.png", "k08_tablet_preview.png")


def search_and_print(page, expect, screenshots, ctx):
    page.goto("/chukwon/1/spirit/new")
    page.get_by_label("영가명", exact=True).fill("가상 추모물결")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_contain_text("영가 정보를 저장했습니다")

    page.get_by_role("link", name=re.compile(r"영가관리")).click()
    page.get_by_label("검색어", exact=True).fill("가상 추모물결")
    page.get_by_role("button", name="검색", exact=True).click()
    row = page.get_by_role("row").filter(has_text="가상 추모물결")
    expect(row).to_have_count(1)
    code = row.get_by_role("cell", name=re.compile(r"^YG[A-F0-9]{16}$")).inner_text()
    expect(row.get_by_role("link", name="가상 추모물결", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / CAPTURES[0], full_page=True)

    row.get_by_role("link", name="가상 추모물결", exact=True).click()
    expect(page.get_by_text("영가코드 " + code, exact=True)).to_be_visible()
    page.get_by_label("영가명", exact=True).fill("가상 추모물결 정정")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_contain_text("영가 정보를 저장했습니다")

    page.goto("/spirits?q=" + code.lower())
    page.get_by_role("row").filter(has_text="가상 추모물결 정정").get_by_role("link", name="위패", exact=True).click()
    expect(page.get_by_role("heading", name="위패 미리보기", exact=True)).to_be_visible()
    page.get_by_role("link", name="소", exact=True).click()
    expect(page.locator(".tablet-card.memorial-small")).to_have_count(1)
    expect(page.locator(".tablet-card")).to_contain_text("가상 추모물결 정정")
    page.screenshot(path=screenshots / CAPTURES[1], full_page=True)


SCENARIOS = (("K08. 영가코드 검색·정정·위패 미리보기", search_and_print, CAPTURES),)
