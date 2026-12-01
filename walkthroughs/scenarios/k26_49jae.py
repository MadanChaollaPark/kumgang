"""가상 영가의 49재 일정을 확정하고 정정한 뒤 인쇄하고 삭제한다."""

from urllib.parse import urlsplit


FIRST_DATES = ("2027-12-31", "2028-01-07", "2028-01-14", "2028-01-21", "2028-01-28", "2028-02-04", "2028-02-11")
CORRECTED_DATES = ("2028-02-29", "2028-03-07", "2028-03-14", "2028-03-21", "2028-03-28", "2028-04-04", "2028-04-11")
CYCLES = ("초재", "2재", "3재", "4재", "5재", "6재", "칠칠재(49재)")
PLAN_PATH = "/chukwon/{household}/spirit/{spirit}/49jae"
CALENDAR_LOCK_NOTICE = "49재 일정에 연결된 일정의 날짜·구분·제목 변경과 삭제는 49재 일정 화면에서 해 주세요."
LABELS = (
    ("/chukwon/{household}", "{name} 49재 일정", "link"),
    (PLAN_PATH + "#preview", "별세일", None),
    (PLAN_PATH + "#preview", "일곱 날짜 미리보기", "button"),
    (PLAN_PATH + "#preview", "확정 저장", "button"),
    (PLAN_PATH, "49재 일정표", "link"),
    (PLAN_PATH, "상주", None),
    (PLAN_PATH, "초재 준비물", None),
    (PLAN_PATH, "칠칠재(49재) 준비물", None),
    (PLAN_PATH, "상주와 준비물 저장", "button"),
    (PLAN_PATH, "49재 일정 삭제", "button"),
    (PLAN_PATH + "?death_date=2028-02-23", "정정 저장", "button"),
    (PLAN_PATH + "/print", "인쇄", "button"),
    ("/schedule?month=2028-02", "조회할 달", None),
    ("/schedule/{schedule}", CALENDAR_LOCK_NOTICE, "note"),
    ("/schedule/{schedule}", "메모", None),
    ("/schedule/{schedule}", "49재 일정에서 정정·삭제", "link"),
)


def check_dates(page, expect, dates):
    rows = page.locator("main tbody tr")
    expect(rows).to_have_count(7)
    for row, cycle, day in zip(rows.all(), CYCLES, dates):
        expect(row.get_by_role("cell", name=cycle, exact=True)).to_be_visible()
        expect(row.get_by_role("cell", name=day, exact=True)).to_be_visible()


def calendar_links(page, expect, spirit, dates):
    links = {}
    for month in dict.fromkeys(day[:7] for day in dates):
        page.goto(f"/schedule?month={month}")
        for cycle, day in zip(CYCLES, dates):
            if day.startswith(month):
                title = page.get_by_role("link", name=f"{spirit} 영가 {cycle}", exact=True)
                row = page.get_by_role("row").filter(has=title)
                expect(row.get_by_role("cell", name=day, exact=True)).to_be_visible()
                expect(row.get_by_role("cell", name="49재", exact=True)).to_be_visible()
                links[cycle] = title.get_attribute("href")
    return links


def memorial_plan_lifecycle(page, expect, screenshots, ctx):
    page.goto("/chukwon/new")
    page.get_by_label("대주 성명", exact=True).fill("가상솔마루")
    page.get_by_label("도로명주소", exact=True).fill("가상시 솔마루로 49")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    page.get_by_role("link", name="영가입력", exact=True).click()
    spirit = "가상달빛솔"
    page.get_by_label("영가명", exact=True).fill(spirit)
    page.get_by_label("사망일", exact=True).fill("2027-12-25")
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("영가 정보를 저장했습니다.")
    page.get_by_role("link", name=f"{spirit} 49재 일정", exact=True).click()
    path = urlsplit(page.url).path
    death_date = page.get_by_label("별세일", exact=True)
    expect(death_date).to_have_value("2027-12-25")
    expect(death_date).to_be_focused()
    check_dates(page, expect, FIRST_DATES)
    expect(page.get_by_role("link", name="49재 일정표", exact=True)).to_have_count(0)

    confirm = page.get_by_role("button", name="확정 저장", exact=True)
    page.once("dialog", lambda dialog: dialog.dismiss())
    confirm.click()
    expect(confirm).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    confirm.click()
    expect(page.get_by_role("status")).to_have_text("49재 일정을 저장했습니다.")
    expect(page.get_by_role("heading", name="저장된 일정", exact=True)).to_be_visible()
    mourner = "가상 상주 <확인>"
    preparation = "가상 첫 줄 <표시>\n  가상 둘째 줄"
    final_preparation = "가상 막재 준비물"
    page.get_by_label("상주", exact=True).fill(mourner)
    page.get_by_label("초재 준비물", exact=True).fill(preparation)
    page.get_by_label("칠칠재(49재) 준비물", exact=True).fill(final_preparation)
    page.get_by_role("button", name="상주와 준비물 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("49재 상주와 준비물을 저장했습니다.")
    initial_links = calendar_links(page, expect, spirit, FIRST_DATES)

    page.goto(path)
    death_date.fill("2028-02-23")
    death_date.press("Enter")
    check_dates(page, expect, CORRECTED_DATES)

    spirit_path = path.removesuffix("/49jae")
    with page.expect_popup() as opened:
        page.evaluate("path => { window.open(path); }", spirit_path)
    editor = opened.value
    editor.get_by_label("사망일", exact=True).fill("2028-02-22")
    editor.get_by_role("button", name="저장", exact=True).click()
    expect(editor.get_by_role("status")).to_have_text("영가 정보를 저장했습니다.")
    editor.close()
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(lambda response: response.request.method == "POST") as stale:
        page.get_by_role("button", name="정정 저장", exact=True).click()
    assert stale.value.status == 409
    page.get_by_role("link", name="49재 일정 다시 검토", exact=True).click()
    expect(death_date).to_have_value("2028-02-22")
    death_date.fill("2028-02-23")
    death_date.press("Enter")
    check_dates(page, expect, CORRECTED_DATES)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="정정 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("49재 일정을 저장했습니다.")
    assert calendar_links(page, expect, spirit, CORRECTED_DATES) == initial_links

    page.get_by_role("link", name=f"{spirit} 영가 칠칠재(49재)", exact=True).click()
    lock_notice = page.get_by_role("note").filter(has_text=CALENDAR_LOCK_NOTICE)
    expect(lock_notice).to_be_visible()
    for label in ("날짜", "제목"):
        expect(page.get_by_label(label, exact=True)).to_have_attribute("readonly", "")
    category = page.get_by_label("구분", exact=True)
    expect(category).to_have_value("49재")
    expect(category.locator("option")).to_have_count(1)
    expect(page.get_by_role("button", name="일정삭제", exact=True)).to_have_count(0)
    memo = "가상 칠칠재 준비 메모"
    page.get_by_label("시간", exact=True).fill("09:30")
    page.get_by_label("메모", exact=True).fill(memo)
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("일정을 저장했습니다.")
    title = page.get_by_role("link", name=f"{spirit} 영가 칠칠재(49재)", exact=True)
    row = page.get_by_role("row").filter(has=title)
    for value in (CORRECTED_DATES[-1], "09:30", "49재", memo):
        expect(row.get_by_role("cell", name=value, exact=True)).to_be_visible()
    title.click()
    expect(lock_notice).to_be_visible()
    expect(page.get_by_label("메모", exact=True)).to_have_value(memo)
    page.screenshot(path=screenshots / "k26_calendar_locked.png", full_page=True)
    return_to_plan = page.get_by_role("link", name="49재 일정에서 정정·삭제", exact=True)
    expect(return_to_plan).to_have_attribute("href", path)
    return_to_plan.click()
    check_dates(page, expect, CORRECTED_DATES)
    expect(page.get_by_label("상주", exact=True)).to_have_value(mourner)
    expect(page.get_by_label("초재 준비물", exact=True)).to_have_value(preparation)
    expect(page.get_by_label("칠칠재(49재) 준비물", exact=True)).to_have_value(final_preparation)

    page.goto(spirit_path)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="삭제", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("49재 일정이 있는 영가는 삭제할 수 없습니다.")
    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="축원삭제", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("49재 일정이 있는 축원은 삭제할 수 없습니다.")

    page.goto(path)
    page.get_by_role("link", name="49재 일정표", exact=True).click()
    sheet = page.locator("article.print-paper")
    expect(sheet).to_contain_text(spirit)
    expect(sheet).to_contain_text("2028-02-23")
    expect(sheet).to_contain_text(mourner)
    expect(sheet).to_contain_text(final_preparation)
    assert sheet.locator(".memorial-preparation").first.text_content() == preparation
    expect(sheet).not_to_contain_text(memo)
    check_dates(page, expect, CORRECTED_DATES)
    page.screenshot(path=screenshots / "k26_plan_print.png", full_page=True)
    page.evaluate("window.print = () => { window.printInvoked = true; }")
    page.get_by_role("button", name="인쇄", exact=True).click()
    assert page.evaluate("window.printInvoked")
    page.emulate_media(media="print")
    expect(sheet.get_by_role("heading", name="49재 일정표", exact=True)).to_be_visible()
    expect(page.get_by_role("navigation", name="업무 메뉴")).to_be_hidden()
    check_dates(page, expect, CORRECTED_DATES)
    page.emulate_media(media="screen")

    page.get_by_role("link", name="돌아가기", exact=True).click()
    delete = page.get_by_role("button", name="49재 일정 삭제", exact=True)
    page.once("dialog", lambda dialog: dialog.dismiss())
    delete.click()
    expect(page.get_by_role("link", name="49재 일정표", exact=True)).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    delete.click()
    expect(page.get_by_role("status")).to_have_text("49재 일정을 삭제했습니다.")
    expect(death_date).to_have_value("2028-02-23")
    assert page.request.get(ctx.base_url + path + "/print").status == 404
    for month in ("2028-02", "2028-03", "2028-04"):
        page.goto(f"/schedule?month={month}")
        expect(page.get_by_role("link", name=f"{spirit} 영가")).to_have_count(0)


SCENARIOS = (("K26. 49재 일정 확정·정정·인쇄·삭제", memorial_plan_lifecycle,
              ("k26_calendar_locked.png", "k26_plan_print.png")),)
