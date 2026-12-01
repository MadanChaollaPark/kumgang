"""K18 생전예수재·생전위패 saved records and correction walkthrough."""

from urllib.parse import urlsplit


LABELS = (
    ("/chukwon/{household}", "생전예수재·위패", "link"),
    ("/rites/new?household={household}", "생전예수재·위패 입력", "heading"),
    *(("/rites/new?household={household}", label, None) for label in (
        "대상 가족", "종류", "연결할 행사 접수", "음양", "윤달", "의식 연도", "의식 월", "의식 일", "위패 문구", "비고",
    )),
    ("/rites/new?household={household}", "저장", "button"),
    ("/rites/{rite}", "생전예수재·위패 기록", "heading"),
    ("/rites/{rite}", "축원 보기", "link"),
    ("/rites/{rite}", "인쇄 미리보기", "link"),
    ("/rites/{rite}", "기록 취소", "button"),
    ("/rites/{rite}", "기록 삭제", "button"),
    ("/rites/{rite}/print", "생전예수재 미리보기", "heading"),
    ("/rites/{rite}/print", "생전예수재 접수표", "heading"),
    ("/rites/{rite}/print", "인쇄", "button"),
    ("/rites", "종류", None),
    ("/rites", "연도", None),
    ("/rites", "상태", None),
    ("/rites", "검색", "button"),
)


def living_rites_journey(page, expect, screenshots, ctx):
    head, patron = "가상서연등", "가상하늘등"
    corrected_patron = "가상솔빛등"
    inscription = "가상 연꽃 발원 문구"

    def label(name):
        return page.get_by_label(name, exact=True)

    def role(name, accessible_name):
        return page.get_by_role(name, name=accessible_name, exact=True)

    page.goto("/chukwon/new")
    label("대주 성명").fill(head)
    label("휴대전화").fill("010-0000-7818")
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    household_path = urlsplit(page.url).path
    role("link", "가족입력").click()
    label("성명").fill(patron)
    label("관계").fill("배우자")
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("가족 정보를 저장했습니다.")
    role("link", "가족입력").click()
    label("성명").fill(corrected_patron)
    label("관계").fill("자녀")
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("가족 정보를 저장했습니다.")

    role("link", "생전예수재·위패").click()
    label("종류").select_option("생전위패")
    label("의식 연도").fill("2026")
    label("의식 월").fill("7")
    label("의식 일").fill("12")
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("생전예수재·위패 자료를 저장했습니다.")
    tablet_path = urlsplit(page.url).path
    role("link", "인쇄 미리보기").click()
    expect(role("heading", "생전위패 기재표")).to_be_visible()
    paper = page.locator(".print-paper")
    expect(paper).to_contain_text(head + " 생전위패")
    expect(paper).to_contain_text("(직인)")

    page.goto(tablet_path)
    role("link", "축원 보기").click()
    expect(page).to_have_url(ctx.base_url + household_path)
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(ctx.base_url + household_path + "/delete") as deletion:
        role("button", "축원삭제").click()
    assert deletion.value.status == 422
    expect(page.get_by_role("alert")).to_have_text(
        "생전예수재·위패 기록이 있는 축원은 삭제할 수 없습니다. 해당 기록을 먼저 정리해 주세요."
    )
    page.goto(tablet_path)
    expect(page.locator(".record-line")).to_contain_text(head)
    role("link", "축원 보기").click()

    role("link", "행사접수").click()
    label("행사").select_option(label="2026 · 일반행사 · 정기 관음기도")
    role("button", "행사 선택").click()
    role("checkbox", patron).check()
    role("button", "동참·입금 검토").click()
    role("button", "검토한 접수 확정").click()
    expect(page.get_by_role("status")).to_have_text("행사 접수를 저장했습니다.")
    registration_id = urlsplit(page.url).path.rsplit("/", 1)[1]

    page.goto(household_path)
    role("link", "생전예수재·위패").click()
    member = label("대상 가족")
    expect(member).to_be_focused()
    expect(member.locator("option:checked")).to_have_text(head + " · 본인")
    member.select_option(label=patron + " · 배우자")
    label("연결할 행사 접수").select_option(registration_id)
    label("윤달").select_option("1")
    label("의식 연도").fill("2025")
    label("의식 월").fill("6")
    label("의식 일").fill("12")
    label("비고").fill("가상 종무실 보관 메모")
    label("의식 일").press("Enter")
    expect(page.get_by_role("alert")).to_have_text("윤달은 음력 날짜에만 선택할 수 있습니다.")
    expect(member.locator("option:checked")).to_have_text(patron + " · 배우자")
    label("음양").select_option("음")
    label("의식 일").press("Enter")
    expect(page.get_by_role("status")).to_have_text("생전예수재·위패 자료를 저장했습니다.")
    rite_path = urlsplit(page.url).path
    expect(label("연결할 행사 접수")).to_have_value(registration_id)
    expect(role("link", "행사 접수 보기")).to_have_attribute("href", f"/intake/{registration_id}")
    expect(label("위패 문구")).to_have_value(patron + " 생전예수재")

    editing_context = page.context.browser.new_context(base_url=ctx.base_url, locale="ko-KR",
                                                       storage_state=page.context.storage_state())
    try:
        editing = editing_context.new_page()
        editing.goto(rite_path)
        editing.get_by_label("의식 일", exact=True).fill("13")
        editing.get_by_label("위패 문구", exact=True).fill(inscription)
        editing.get_by_role("button", name="저장", exact=True).click()
        expect(editing.get_by_role("status")).to_have_text("생전예수재·위패 자료를 저장했습니다.")
        assert urlsplit(editing.url).path == rite_path
    finally:
        editing_context.close()
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(ctx.base_url + rite_path) as stale_cancel:
        role("button", "기록 취소").click()
    assert stale_cancel.value.status == 409
    expect(page.get_by_role("alert")).to_contain_text("현재 기록을 다시 확인해 주세요.")
    expect(page.locator(".record-line")).to_contain_text("음력 윤달 2025년 6월 13일")
    expect(page.locator(".record-line")).to_contain_text("접수")
    expect(label("위패 문구")).to_have_value(inscription)
    member.select_option(label=corrected_patron + " · 자녀")
    role("button", "저장").click()
    expect(page.get_by_role("status")).to_have_text("생전예수재·위패 자료를 저장했습니다.")
    expect(page.locator(".record-line")).to_contain_text(corrected_patron)
    expect(label("위패 문구")).to_have_value(inscription)
    page.screenshot(path=screenshots / "k18_custom_kept.png", full_page=True)
    role("link", "인쇄 미리보기").click()
    expect(role("heading", "생전예수재 미리보기")).to_be_visible()
    expect(paper).to_contain_text("음력 윤달 2025년 6월 13일")
    expect(paper).to_contain_text(corrected_patron)
    expect(paper).to_contain_text(inscription)
    expect(paper).to_contain_text("(직인)")
    expect(paper).not_to_contain_text("가상 종무실 보관 메모")
    expect(role("button", "인쇄")).to_be_enabled()
    page.emulate_media(media="print")
    expect(paper).to_be_visible()
    expect(role("button", "인쇄")).to_be_hidden()
    page.emulate_media(media="screen")
    page.screenshot(path=screenshots / "k18_rite_print.png", full_page=True)

    menu_entry = page.get_by_role("navigation", name="업무 메뉴").locator('a[data-shortcut="Y"]')
    expect(menu_entry).to_have_attribute("href", "/rites")
    expect(menu_entry).to_contain_text("생전예수재·위패")
    expect(menu_entry).to_contain_text("Alt Y")
    page.keyboard.press("Alt+y")
    expect(page).to_have_url(ctx.base_url + "/rites")
    expect(menu_entry).to_have_attribute("aria-current", "page")
    expect(role("heading", "기록 목록")).to_be_visible()
    expect(role("link", head)).to_have_attribute("href", tablet_path)
    expect(role("link", corrected_patron)).to_have_attribute("href", rite_path)
    expect(page.get_by_role("row").filter(has_text=corrected_patron)).to_contain_text("음력 윤달 2025년 6월 13일")
    expect(page.get_by_role("row").filter(has_text=head)).to_contain_text("양력 2026년 7월 12일")
    expect(role("cell", "접수")).to_have_count(2)
    page.screenshot(path=screenshots / "k18_rite_list.png", full_page=True)

    label("종류").select_option("생전예수재")
    label("연도").fill("2026")
    role("button", "검색").click()
    expect(page.get_by_text("조건에 맞는 기록이 없습니다.", exact=True)).to_be_visible()
    label("연도").fill("2025")
    role("button", "검색").click()
    expect(role("link", head)).to_have_count(0)
    role("link", corrected_patron).click()
    page.once("dialog", lambda dialog: dialog.dismiss())
    role("button", "기록 취소").click()
    expect(page.locator(".record-line")).to_contain_text("접수")
    page.once("dialog", lambda dialog: dialog.accept())
    role("button", "기록 취소").click()
    expect(page.get_by_role("status")).to_have_text("생전예수재·위패 자료를 저장했습니다.")
    expect(page.locator(".record-line")).to_contain_text("취소")
    expect(label("의식 일")).not_to_be_editable()
    role("link", "인쇄 미리보기").click()
    expect(paper).to_contain_text("취소")
    expect(paper).not_to_contain_text(corrected_patron)
    expect(role("button", "인쇄")).to_be_disabled()
    page.emulate_media(media="print")
    expect(paper).to_be_hidden()
    page.emulate_media(media="screen")

    page.keyboard.press("Alt+y")
    expect(page).to_have_url(ctx.base_url + "/rites")
    expect(role("link", head)).to_have_attribute("href", tablet_path)
    expect(role("link", corrected_patron)).to_have_count(0)
    label("상태").select_option("취소")
    role("button", "검색").click()
    expect(role("link", head)).to_have_count(0)
    expect(role("link", corrected_patron)).to_have_attribute("href", rite_path)
    expect(role("link", corrected_patron + " 생전예수재 미리보기")).to_have_count(0)
    role("link", corrected_patron).click()
    review = page.locator('input[name="review_token"]').input_value()

    role("button", "로그아웃").click()
    ctx.login("viewer", ctx.viewer_password)
    page.goto(rite_path)
    expect(role("button", "기록 삭제")).to_have_count(0)
    denied = page.request.post(rite_path + "/delete", form={"review_token": review})
    assert denied.status == 403, f"조회 계정의 삭제 응답 {denied.status}"
    role("button", "로그아웃").click()
    ctx.login("admin", ctx.admin_password)
    page.goto(rite_path)
    page.once("dialog", lambda dialog: dialog.dismiss())
    role("button", "기록 삭제").click()
    expect(page.locator(".record-line")).to_contain_text(corrected_patron)
    page.once("dialog", lambda dialog: dialog.accept())
    role("button", "기록 삭제").click()
    expect(page.get_by_role("status")).to_have_text("생전예수재·위패 자료를 삭제했습니다.")
    expect(role("link", corrected_patron)).to_have_count(0)
    expect(role("link", head)).to_have_attribute("href", tablet_path)
    assert page.request.get(rite_path + "/print").status == 404

    page.goto("/admin/audit?action=rites.editor")
    expect(role("cell", "rites.editor")).to_have_count(5)
    expect(page.get_by_role("status")).to_have_text("감사 기록 연결이 정상입니다.")
    page.goto("/admin/audit?action=rites.remove")
    expect(role("cell", "rites.remove")).to_have_count(1)
    expect(page.get_by_role("status")).to_have_text("감사 기록 연결이 정상입니다.")


SCENARIOS = (("K18. 생전예수재·생전위패 접수·정정·인쇄", living_rites_journey,
              ("k18_rite_print.png", "k18_rite_list.png", "k18_custom_kept.png")),)
