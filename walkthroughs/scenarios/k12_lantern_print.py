"""Review the paired family lantern forms using a fictional event."""

import re


def family_lanterns(page, expect, screenshots, ctx):
    page.goto("/print?scope=event")
    page.get_by_label("양식", exact=True).select_option("lamp")
    page.get_by_label("행사", exact=True).select_option(label="2026 · 연꽃마당 연등")
    page.get_by_label("등표 형태", exact=True).select_option("horizontal")
    page.get_by_label("등표 인쇄 면", exact=True).select_option("pair")
    page.get_by_label("등표 용지", exact=True).select_option("landscape")
    page.get_by_role("button", name="미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="등표 미리보기", exact=True)).to_be_visible()
    sheets = page.locator(".lamp-sheet")
    expect(sheets).to_have_count(4)
    first = sheets.first
    front = first.get_by_role("region", name="앞면", exact=True)
    back = first.get_by_role("region", name="뒷면", exact=True)
    expect(front).to_contain_text("연꽃마당 연등")
    expect(back).to_contain_text(front.locator(".lamp-location").inner_text())
    expect(back.locator(".lamp-name")).to_have_text(re.compile(r".+"), use_inner_text=True)
    expect(page.get_by_text("위에 앞면, 아래에 뒷면", exact=False)).to_be_visible()
    page.screenshot(path=screenshots / "k12_lantern_horizontal.png")

    page.get_by_role("link", name="돌아가기", exact=True).click()
    event = page.get_by_label("행사", exact=True)
    expect(event.locator("option:checked")).to_have_text("2026 · 연꽃마당 연등")
    expect(page.get_by_label("등표 용지", exact=True)).to_have_value("landscape")
    expect(page.get_by_label("등표 인쇄 면", exact=True)).to_have_value("pair")
    page.get_by_role("button", name="미리보기", exact=True).click()
    page.get_by_label("등표 형태", exact=True).select_option("vertical")
    page.get_by_label("등표 용지", exact=True).select_option("portrait")
    page.get_by_role("button", name="등표 미리보기 갱신", exact=True).click()
    expect(sheets).to_have_count(4)
    expect(page.get_by_text("왼쪽에 앞면, 오른쪽에 뒷면", exact=False)).to_be_visible()
    page.screenshot(path=screenshots / "k12_lantern_vertical.png")


SCENARIOS = (
    ("K12·K13. 가족·행사 등표의 앞·뒤와 가로 배치", family_lanterns,
     ("k12_lantern_horizontal.png", "k12_lantern_vertical.png")),
)
