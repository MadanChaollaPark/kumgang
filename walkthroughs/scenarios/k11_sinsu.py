"""K11 staff workflow from a family row to a saved, printable reading."""

import re
import secrets
from urllib.parse import urlencode


NEW = "/sinsu/new?member={member}"
RECORD = "/sinsu/{reading}"
LABELS = (
    ("/chukwon", "검색어", None),
    ("/chukwon/{household}", "신수 입력", "link"),
    ("/sinsu", "저장된 신수", "heading"),
    ("/sinsu", "축원에서 신수 입력", "link"),
    ("/sinsu", "{name}", "link"),
    *((NEW, name, None) for name in ("성명", "음양", "생년", "생월", "생일", "생시", "성별", "윤달",
                                      "조회 연도", "신수 범위", "신수 내용")),
    (NEW, "저장", "button"),
    (NEW, "전통 연도 참고", "heading"),
    (RECORD, "신수 기록", "heading"),
    (RECORD, "전통 연도 참고", "heading"),
    (RECORD, "신수 내용", None),
    (RECORD, "인쇄 미리보기", "link"),
    (RECORD, "신수 삭제", "button"),
    (RECORD + "/print", "신수 인쇄 미리보기", "heading"),
    (RECORD + "/print", "전통 연도 참고", "heading"),
    (RECORD + "/print", "인쇄", "button"),
    (RECORD + "/print", "돌아가기", "link"),
)


def reading_journey(page, expect, screenshots, ctx):
    def role(kind, name):
        return page.get_by_role(kind, name=name, exact=True)

    def label(name):
        return page.get_by_label(name, exact=True)

    def status(message):
        expect(page.get_by_role("status")).to_have_text(message)

    def save_family(name, hour):
        for field, value in (("성명", name), ("관계", "자녀"), ("생년", "1992"), ("생월", "4"),
                             ("생일", "18"), ("생시", hour)):
            label(field).fill(value)
        label("음양").select_option("음")
        role("button", "저장").click()
        status("가족 정보를 저장했습니다.")

    def open_draft(tab, path, text):
        tab.goto(path)
        tab.get_by_label("신수 내용", exact=True).fill(text)
        tab.get_by_label("윤달", exact=True).select_option("1")

    def check_draft_conflict(tab, text):
        tab.get_by_role("button", name="저장", exact=True).click()
        expect(tab.get_by_role("alert")).to_contain_text("가족 정보가 변경되었습니다.")
        expect(tab.get_by_label("제출한 초안 내용", exact=True)).to_have_value(text)
        expect(tab.get_by_role("link", name="축원에서 대상 선택", exact=True)).to_have_attribute("href", "/chukwon")
        expect(tab.get_by_role("button", name="저장", exact=True)).to_have_count(0)
        expect(tab.get_by_role("link", name="가족사항 보기", exact=True)).to_have_count(0)

    def reference(container, year, age, phase):
        expect(container.get_by_role("heading", name="전통 연도 참고", exact=True)).to_be_visible()
        for text in (f"기록된 생년 1992년 · 조회 연도 {year}년", "띠 · 원숭이띠", f"세는나이 · {age}세",
                     f"삼재 · {phase}", "음력 설이나 입춘 기준의 출생 경계는 판단할 수 없습니다."):
            expect(container.get_by_text(text)).to_be_visible()
        expect(container.get_by_text("만 나이")).to_have_count(0)

    clerk, clerk_name = "k11-clerk", "가상 신수 종무원"
    password = secrets.token_urlsafe(16)
    role("link", "계정 관리").click()
    label("아이디").fill(clerk)
    label("이름").fill(clerk_name)
    label("역할").select_option("종무원")
    label("비밀번호").fill(password)
    role("button", "계정 추가").click()
    status("계정을 저장했습니다.")
    role("button", "로그아웃").click()
    ctx.login(clerk, password)

    head, member = "가상연화대주", "가상연화 <별>"
    page.goto("/chukwon/new")
    label("대주 성명").fill(head)
    label("대주 성명").press("Enter")
    status("축원을 저장했습니다.")
    household_path = page.url.split("?")[0]
    role("link", "가족입력").click()
    save_family(member, "오전 9시")
    member_edit = role("link", member + " 가족 수정").get_attribute("href")

    page.wait_for_load_state("load")
    page.keyboard.press("Alt+n")
    expect(role("heading", "저장된 신수")).to_be_visible()
    role("link", "축원에서 신수 입력").click()
    label("검색어").fill(head)
    label("검색어").press("Enter")
    role("link", head).click()
    entry = role("link", member + " 신수 입력")
    expect(entry).to_have_attribute("href", re.compile(r"^/sinsu/new\?member=\d+$"))
    new_path = entry.get_attribute("href")
    entry.click()
    expect(label("조회 연도")).to_be_focused()
    expect(label("조회 연도")).to_have_value(re.compile(r"^20\d\d$"))
    for name, value in (("성명", member), ("음양", "음력"), ("생년", "1992"), ("생월", "4"),
                        ("생일", "18"), ("생시", "오전 9시")):
        expect(label(name)).to_have_value(value)
        expect(label(name)).not_to_be_editable()
    expect(label("성별")).to_have_value("")
    expect(label("윤달")).to_have_value("")
    expect(label("신수 내용")).to_have_value("")
    expect(role("heading", "전통 연도 참고")).to_be_visible()
    label("조회 연도").fill("2034")
    label("성별").select_option("여")
    label("윤달").select_option("1")
    original = "한 해를 돌아보며 고마웠던 순간을 기록합니다."
    label("신수 내용").fill(original)
    entry_fields = page.locator("form.form-grid").evaluate("form => Object.fromEntries(new FormData(form))")
    label("조회 연도").press("Enter")
    status("신수 자료를 저장했습니다.")
    expect(role("button", "신수 삭제")).to_have_count(0)
    role("link", "돌아가기").click()
    saved = role("link", member)
    record_path = saved.get_attribute("href")
    replay = page.request.post(new_path, data=urlencode(entry_fields), max_redirects=0,
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert replay.status == 303, f"Replay returned HTTP {replay.status}"
    assert replay.headers["location"].split("?")[0] == record_path
    page.reload()
    expect(saved).to_have_count(1)
    expect(role("cell", "2034년 년신수")).to_be_visible()
    saved.click()
    reference(page, 2034, 43, "들삼재")

    other_tab = page.context.new_page()
    other_tab.goto(new_path)
    for name, key in (("조회 연도", "reading_year"), ("신수 내용", "text")):
        other_tab.get_by_label(name, exact=True).fill(entry_fields[key])
    other_tab.get_by_label("성별", exact=True).select_option("여")
    other_tab.get_by_label("윤달", exact=True).select_option("1")
    other_tab.get_by_role("button", name="저장", exact=True).click()
    expect(other_tab.get_by_role("status")).to_have_text("신수 자료를 저장했습니다.")
    assert other_tab.url.split("?")[0] != page.url.split("?")[0]

    other_tab.goto(record_path)
    stale_text = "오래된 탭에 작성한 초안입니다."
    other_tab.get_by_label("신수 내용", exact=True).fill(stale_text)

    paper = page.locator(".print-paper")
    role("link", "인쇄 미리보기").click()
    expect(paper.get_by_role("heading", name="2034년 년신수", exact=True)).to_be_visible()
    expect(paper).to_contain_text(original)
    reference(paper, 2034, 43, "들삼재")
    role("link", "돌아가기").click()
    label("신수 범위").select_option("평생신수")
    label("조회 연도").fill("2035")
    revised = "소중한 인연과 마음에 남은 일을 기록합니다.\n<em>함께한 시간</em>"
    label("신수 내용").fill(revised)
    role("button", "저장").click()
    status("신수 자료를 저장했습니다.")
    expect(label("신수 내용")).to_have_value(revised)
    reference(page, 2035, 44, "누울삼재")
    other_tab.get_by_role("button", name="저장", exact=True).click()
    expect(other_tab.get_by_role("alert")).to_contain_text("신수 기록이 변경되었습니다.")
    expect(other_tab.get_by_label("현재 신수 내용", exact=True)).to_have_value(revised)
    expect(other_tab.get_by_label("제출한 초안 내용", exact=True)).to_have_value(stale_text)
    expect(other_tab.get_by_label("신수 내용", exact=True)).to_have_value(stale_text)
    expect(other_tab.get_by_role("button", name="비교 후 다시 저장", exact=True)).to_be_visible()
    other_tab.close()
    role("link", "인쇄 미리보기").click()
    expect(paper).to_have_count(1)
    expect(paper.get_by_role("heading", name="평생신수", exact=True)).to_be_visible()
    expect(paper).to_contain_text(member)
    expect(paper).to_contain_text("<em>함께한 시간</em>")
    expect(paper.locator("em")).to_have_count(0)
    reference(paper, 2035, 44, "누울삼재")
    expect(paper).not_to_contain_text("2034")
    expect(paper).not_to_contain_text(original)
    page.evaluate("window.print = () => { window.k11PrintInvoked = true; }")
    role("button", "인쇄").click()
    assert page.evaluate("window.k11PrintInvoked") is True
    page.emulate_media(media="print")
    expect(paper).to_be_visible()
    reference(paper, 2035, 44, "누울삼재")
    expect(role("button", "인쇄")).to_be_hidden()
    page.emulate_media(media="screen")
    page.screenshot(path=screenshots / "k11_reading.png", full_page=True)

    other_tab = page.context.new_page()
    source_draft = "가족 정보를 확인하기 전에 작성한 초안입니다."
    open_draft(other_tab, new_path, source_draft)
    page.goto(member_edit)
    label("생시").fill("오후 3시")
    role("button", "저장").click()
    status("가족 정보를 저장했습니다.")
    check_draft_conflict(other_tab, source_draft)
    expect(other_tab.get_by_role("cell", name="오전 9시", exact=True)).to_be_visible()
    expect(other_tab.get_by_role("cell", name="오후 3시", exact=True)).to_have_count(0)
    other_tab.close()

    role("button", "로그아웃").click()
    ctx.login("viewer", ctx.viewer_password)
    page.goto(record_path)
    expect(label("신수 내용")).to_have_value(revised)
    expect(label("신수 내용")).not_to_be_editable()
    expect(role("button", "저장")).to_have_count(0)
    expect(role("button", "신수 삭제")).to_have_count(0)
    reference(page, 2035, 44, "누울삼재")
    role("link", "인쇄 미리보기").click()
    expect(paper).to_be_visible()

    role("button", "로그아웃").click()
    ctx.login("admin", ctx.admin_password)
    page.goto(record_path)
    delete = role("button", "신수 삭제")
    other_tab = page.context.new_page()
    other_tab.goto(record_path)
    latest = "삭제하기 전에 다른 탭에서 정정한 내용입니다."
    other_tab.get_by_label("신수 내용", exact=True).fill(latest)
    other_tab.get_by_role("button", name="저장", exact=True).click()
    expect(other_tab.get_by_role("status")).to_have_text("신수 자료를 저장했습니다.")
    other_tab.close()
    page.once("dialog", lambda dialog: dialog.accept())
    delete.click()
    expect(page.get_by_role("alert")).to_contain_text("신수 기록이 변경되었습니다.")
    expect(label("신수 내용")).to_have_value(latest)
    page.once("dialog", lambda dialog: dialog.dismiss())
    delete.click()
    expect(role("heading", "신수 기록")).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    delete.click()
    status("신수 자료를 삭제했습니다.")
    expect(role("link", member)).to_have_count(1)
    assert page.goto(record_path + "/print").status == 404

    def delete_family():
        page.goto(member_edit)
        page.once("dialog", lambda dialog: dialog.accept())
        role("button", "삭제").click()
        status("가족 정보를 삭제했습니다.")

    other_tab = page.context.new_page()
    same_household_draft = "같은 세대에서 삭제한 가족에게 작성한 초안입니다."
    open_draft(other_tab, new_path, same_household_draft)
    delete_family()
    page.goto(household_path)
    role("link", "가족입력").click()
    save_family(member, "오후 3시")
    expect(role("link", member + " 신수 입력")).to_have_attribute("href", new_path)
    check_draft_conflict(other_tab, same_household_draft)

    other_household_draft = "다른 세대에서 번호를 다시 쓰기 전에 작성한 초안입니다."
    open_draft(other_tab, new_path, other_household_draft)
    delete_family()
    page.goto("/chukwon/new")
    replacement = "가상 대체 세대 대주"
    label("대주 성명").fill(replacement)
    label("대주 성명").press("Enter")
    status("축원을 저장했습니다.")
    expect(role("link", replacement + " 신수 입력")).to_have_attribute("href", new_path)
    check_draft_conflict(other_tab, other_household_draft)
    expect(other_tab.get_by_text(replacement)).to_have_count(0)
    other_tab.close()
    page.goto("/sinsu")
    expect(role("link", member)).to_have_count(1)
    expect(role("link", replacement)).to_have_count(0)

    for action, count in (("sinsu.editor", 4), ("sinsu.remove", 1)):
        page.goto("/admin/audit?action=" + action)
        expect(role("cell", action)).to_have_count(count)
        status("감사 기록 연결이 정상입니다.")
        if action == "sinsu.editor":
            expect(role("cell", clerk_name)).to_have_count(3)


SCENARIOS = (("K11. 가족 신수 입력·저장·정정·인쇄·삭제", reading_journey, ("k11_reading.png",)),)
