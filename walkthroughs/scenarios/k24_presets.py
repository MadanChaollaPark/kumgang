"""Reopen and print a saved financial scope on the fictional office database."""


def report_presets(page, expect, screenshots, ctx):
    page.goto("/accounting")
    page.get_by_label("결산 단위", exact=True).select_option("월")
    page.get_by_label("기간", exact=True).fill("2026-11")
    page.get_by_label("수입/지출", exact=True).select_option("수입")
    page.get_by_label("입금자 이름", exact=True).fill("가상 필터 확인")
    page.get_by_role("button", name="조회", exact=True).click()
    page.get_by_role("link", name="저장한 보고서 조건", exact=True).click()
    expect(page.get_by_label("기간", exact=True)).to_have_value("2026-11")
    expect(page.get_by_label("수입/지출", exact=True)).to_have_value("수입")
    expect(page.get_by_label("입금자 이름", exact=True)).to_have_count(0)
    page.get_by_label("조건 이름", exact=True).fill("11월 수입 계표")
    page.get_by_label("계정과목", exact=True).select_option(label="수입 · 목 · 보시금 › 시주금 › 시주금")
    page.get_by_label("계표·결의서 결제일자", exact=True).fill("2026-11-30")
    page.get_by_label("계표 이전 잔고 합산", exact=True).select_option("1")
    page.get_by_role("button", name="보고서 조건 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("보고서 조건을 저장했습니다.")
    row = page.get_by_role("row").filter(has_text="11월 수입 계표")
    expect(row).to_contain_text("결제일자 2026-11-30 · 잔고 표시 · 이전 잔고 합산")
    page.screenshot(path=screenshots / "k24_report_presets.png", full_page=True)
    row.get_by_role("link", name="11월 수입 계표 미리보기").click()
    expect(page.get_by_role("heading", name="계표 미리보기", exact=True)).to_be_visible()
    expect(page.get_by_text("2026-11-01 ~ 2026-11-30 · 수입", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="인쇄", exact=True)).to_be_enabled()
    page.screenshot(path=screenshots / "k24_report_preset_preview.png", full_page=True)
    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.once("dialog", lambda dialog: dialog.accept())
    row.get_by_role("button", name="11월 수입 계표 삭제").click()
    expect(page.get_by_role("status")).to_have_text("저장한 보고서 조건을 삭제했습니다.")
    expect(row).to_have_count(0)


SCENARIOS = (
    ("K24. 개인 회계 보고서 조건 저장과 인쇄", report_presets,
     ("k24_report_presets.png", "k24_report_preset_preview.png")),
)
