"""K26 browser walkthrough from 축원검색 through cancellation."""

from secrets import token_urlsafe

EDITOR = "/chukwon/{household}/spirit/{spirit}"
PLAN = EDITOR + "/49jae"
LABELS = (
    ("/chukwon", "검색어", None),
    ("/chukwon/new", "대주 성명", None),
    ("/chukwon/{household}/spirit/new", "영가명", None),
    ("/chukwon/{household}/spirit/new", "사망일", None),
    (EDITOR, "영가명", None),
    (EDITOR, "저장", "button"),
    ("/chukwon/{household}", "영가입력", "link"),
    ("/chukwon/{household}", "49재 일정", "link"),
    (PLAN, "별세일 (양력)", None),
    (PLAN, "일정 미리보기", "button"),
    (PLAN, "저장된 확정 일정", "heading"),
    (PLAN, "일정관리에서 보기", "link"),
    (PLAN, "인쇄 미리보기", "link"),
    (PLAN, "49재 일정 취소", "button"),
    (PLAN + "?death_date={draft_date}", "저장 전 일정 미리보기", "heading"),
    (PLAN + "?death_date={draft_date}", "확정 저장", "button"),
    (PLAN + "/print", "49재 일정표 미리보기", "heading"),
    (PLAN + "/print", "인쇄", "button"),
    (PLAN + "/print", "돌아가기", "link"),
    ("/schedule?month={month}", "조회할 달", None),
    ("/schedule?month={month}", "조회", "button"),
)


def memorial_journey(page, expect, screenshots, ctx):
    def role(kind, name):
        return page.get_by_role(kind, name=name, exact=True)

    def label(name):
        return page.get_by_label(name, exact=True)

    def menu(text):
        page.get_by_role("navigation", name="업무 메뉴").get_by_text(text, exact=True).click()

    def confirm(button, accept=True, *, tab=None):
        tab = tab or page
        tab.once("dialog", lambda dialog: dialog.accept() if accept else dialog.dismiss())
        tab.get_by_role("button", name=button, exact=True).click()

    def conflict(tab, button):
        with tab.expect_response(lambda response: response.request.method == "POST") as submitted:
            confirm(button, tab=tab)
        assert submitted.value.status == 409
        expect(tab.get_by_role("alert")).to_contain_text("현재 일정을 확인한 뒤 다시 진행해 주세요.")
        expect(tab.get_by_role("heading", name="저장된 확정 일정", exact=True)).to_be_visible()

    clerk = "k26-clerk"
    clerk_name = "가상 49재 종무원"
    password = token_urlsafe(16)
    menu("계정 관리")
    label("아이디").fill(clerk)
    label("이름").fill(clerk_name)
    label("역할").select_option("종무원")
    label("비밀번호").fill(password)
    role("button", "계정 추가").click()
    expect(page.get_by_role("status")).to_have_text("계정을 저장했습니다.")
    role("button", "로그아웃").click()
    ctx.login(clerk, password)

    head, spirit = "가상한연꽃", "가상솔연꽃"
    corrected = "가상솔빛연꽃"
    initial, revision = "2027-12-26", "2027-12-28"
    revised_dates = ("2028-01-03", "2028-01-10", "2028-01-17", "2028-01-24", "2028-01-31",
                     "2028-02-07", "2028-02-14")
    menu("축원검색")
    role("link", "축원입력").click()
    label("대주 성명").fill(head)
    label("대주 성명").press("Enter")
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    role("link", "영가입력").click()
    label("영가명").fill(spirit)
    label("사망일").fill(initial)
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("영가 정보를 저장했습니다.")

    menu("축원검색")
    label("검색어").fill(head)
    label("검색어").press("Enter")
    role("link", head).click()
    role("link", spirit + " 49재 일정").click()
    death = label("별세일 (양력)")
    expect(death).to_be_focused()
    expect(death).to_have_value(initial)
    expect(role("heading", "저장 전 일정 미리보기")).to_be_visible()
    expect(role("cell", "2028-01-01")).to_be_visible()
    expect(role("cell", "2028-02-12")).to_be_visible()
    plan_url = page.url
    stale_save = page.context.new_page()
    stale_save.goto(plan_url)
    stale_death = stale_save.get_by_label("별세일 (양력)", exact=True)
    stale_death.fill("2027-12-30")
    stale_death.press("Enter")
    expect(stale_save.get_by_role("heading", name="저장 전 일정 미리보기")).to_be_visible()
    confirm("확정 저장", accept=False)
    expect(role("heading", "저장 전 일정 미리보기")).to_be_visible()
    expect(role("heading", "저장된 확정 일정")).to_have_count(0)
    confirm("확정 저장")
    expect(page.get_by_role("status")).to_have_text("49재 일정을 저장했습니다.")
    expect(role("heading", "저장된 확정 일정")).to_be_visible()
    expect(role("heading", "저장 전 일정 미리보기")).to_have_count(0)
    conflict(stale_save, "확정 저장")
    expect(stale_death).to_have_value("2027-12-30")
    expect(stale_save.get_by_role("cell", name="2028-01-01", exact=True)).to_be_visible()
    expect(stale_save.get_by_role("cell", name="2028-02-16", exact=True)).to_be_visible()
    stale_death.press("Enter")
    expect(stale_save.get_by_role("heading", name="저장 전 일정 미리보기")).to_be_visible()
    stale_cancel = page.context.new_page()
    stale_cancel.goto(plan_url)

    first_title = spirit + " 영가 초재"
    role("link", "일정관리에서 보기").click()
    expect(label("조회할 달")).to_have_value("2028-01")
    first_row = page.get_by_role("row").filter(has=role("link", first_title))
    expect(first_row.get_by_role("cell", name="2028-01-01", exact=True)).to_be_visible()
    first_link = role("link", first_title).get_attribute("href")
    role("link", first_title).click()
    expect(role("heading", "저장된 확정 일정")).to_be_visible()

    death.fill(revision)
    death.press("Enter")
    expect(role("heading", "저장 전 일정 미리보기")).to_be_visible()
    expect(role("cell", "2028-01-01")).to_be_visible()
    expect(role("cell", revised_dates[0])).to_be_visible()
    confirm("확정 저장")
    expect(page.get_by_role("status")).to_have_text("49재 일정을 저장했습니다.")
    expect(role("cell", "2028-01-01")).to_have_count(0)
    expect(death).to_have_value(revision)
    conflict(stale_save, "확정 저장")
    expect(stale_death).to_have_value("2027-12-30")
    conflict(stale_cancel, "49재 일정 취소")
    for tab in (stale_save, stale_cancel):
        for day in revised_dates:
            expect(tab.get_by_role("cell", name=day, exact=True)).to_be_visible()
        tab.close()

    role("link", "돌아가기").click()
    role("link", spirit + " 영가 수정").click()
    expect(label("영가명")).to_have_value(spirit)
    label("영가명").fill(corrected)
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("영가 정보를 저장했습니다.")
    entry = corrected + " 49재 일정"
    role("link", entry).click()
    role("link", "인쇄 미리보기").click()
    expect(role("heading", "49재 일정표 미리보기")).to_be_visible()
    paper = page.locator(".print-paper")
    expect(paper.locator("strong")).to_have_text(corrected + " 영가")
    printed_name = paper.locator("strong").inner_text()
    expect(paper).to_contain_text("일정 기준 별세일 (양력) " + revision)
    expect(paper).to_contain_text("현지 운영 가정")
    expect(paper).to_contain_text("(직인)")
    expect(paper.locator("tbody tr")).to_have_count(7)
    for day in revised_dates:
        expect(paper.get_by_role("cell", name=day, exact=True)).to_be_visible()
    page.evaluate("window.print = () => { window.k26PrintInvoked = true; }")
    role("button", "인쇄").click()
    assert page.evaluate("window.k26PrintInvoked") is True
    page.emulate_media(media="print")
    expect(paper).to_be_visible()
    expect(role("button", "인쇄")).to_be_hidden()
    page.emulate_media(media="screen")
    page.screenshot(path=screenshots / "k26_plan_print.png", full_page=True)

    role("link", "돌아가기").click()
    role("link", "일정관리에서 보기").click()
    expect(role("link", printed_name + " 초재")).to_have_attribute("href", first_link)
    rites = ("초재", "이재", "삼재", "사재", "오재", "육재", "칠칠재(49재)")
    for month in ("2028-01", "2028-02"):
        if month == "2028-02":
            label("조회할 달").fill(month)
            role("button", "조회").click()
        for rite, day in zip(rites, revised_dates):
            if day.startswith(month):
                row = page.get_by_role("row").filter(has=role("link", f"{printed_name} {rite}"))
                expect(row.get_by_role("cell", name=day, exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=spirit + " 영가")).to_have_count(0)
    role("link", printed_name + " 칠칠재(49재)").click()
    confirm("49재 일정 취소", accept=False)
    expect(role("heading", "저장된 확정 일정")).to_be_visible()
    confirm("49재 일정 취소")
    expect(page.get_by_role("status")).to_have_text("49재 일정을 삭제했습니다.")
    expect(role("link", "인쇄 미리보기")).to_have_count(0)
    expect(page.get_by_text("저장된 49재 일정이 없습니다.", exact=True)).to_be_visible()
    role("link", "돌아가기").click()
    expect(role("link", entry)).to_be_visible()

    menu("일정관리")
    for month in ("2028-01", "2028-02"):
        label("조회할 달").fill(month)
        role("button", "조회").click()
        expect(page.get_by_role("link", name=printed_name)).to_have_count(0)
    role("button", "로그아웃").click()
    ctx.login("admin", ctx.admin_password)
    for action, count in (("jae49.plan", 2), ("jae49.remove", 1)):
        page.goto("/admin/audit?action=" + action)
        expect(role("cell", action)).to_have_count(count)
        expect(role("cell", clerk_name)).to_have_count(count)
        expect(page.get_by_role("status")).to_have_text("감사 기록 연결이 정상입니다.")


SCENARIOS = (("K26. 49재 일정 미리보기·확정·정정·인쇄·취소", memorial_journey, ("k26_plan_print.png",)),)
