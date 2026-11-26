"""종무원이 등접수 기간을 연장하고 일부 입금 후 미수를 0원 처리한다."""

import re
from secrets import token_urlsafe


CONFIRM = "새 기간과 동참금을 확인했습니다"
REASON = "가상 미수 정리"
CAPTURES = ("k17_extended.png", "k17_adjusted.png")
LABELS = (
    ("{prior}", "기간 연장", "link"),
    ("{prior}", "미수 정정", "link"),
    ("{prior}/extend", "연장 미리보기", "heading"),
    ("{prior}/extend", CONFIRM, None),
    ("{prior}/extend", "기간 연장 저장", "button"),
    ("{saved}", "접수 정보", "heading"),
    ("{saved}", "이전 접수 {reg_no}번 보기", "link"),
    ("{saved}", "돌아가기", "link"),
    ("{result}", "미수 정정 이력", "heading"),
    ("{result}", "처리 방법", None),
    ("{result}", "동참금 (원)", None),
    ("{result}", "정정 사유", None),
    ("{result}", "미수 정정 저장", "button"),
    ("{result}", "0원 처리", "cell"),
    ("{result}", REASON, "cell"),
)


def sign_in_as_clerk(page, expect, ctx):
    login_name = "clerk-k17"
    password = token_urlsafe(16)
    page.get_by_role("link", name="계정 관리", exact=True).click()
    page.get_by_label("아이디", exact=True).fill(login_name)
    page.get_by_label("이름", exact=True).fill("가상 기간담당")
    page.get_by_label("역할", exact=True).select_option("종무원")
    page.get_by_label("비밀번호", exact=True).fill(password)
    page.get_by_role("button", name="계정 추가", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("계정을 저장했습니다.")
    page.get_by_role("button", name="로그아웃", exact=True).click()
    ctx.login(login_name, password)


def renew_and_adjust(page, expect, screenshots, ctx):
    sign_in_as_clerk(page, expect, ctx)
    name = "가상연장연화"
    page.goto("/chukwon/new")
    page.get_by_label("대주 성명", exact=True).fill(name)
    page.get_by_label("대주 성명", exact=True).press("Enter")
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    page.get_by_role("link", name="행사접수", exact=True).click()
    page.get_by_label("행사", exact=True).select_option(label="2026 · 인등행사 · 대웅전 인등")
    page.get_by_role("button", name="행사 선택", exact=True).click()
    page.get_by_role("radio", name=name, exact=True).check()
    page.get_by_role("radio", name="2번 A열 02", exact=True).check()
    page.get_by_role("button", name="접수 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("행사 접수를 저장했습니다.")
    prior = page.url.removeprefix(ctx.base_url).split("?")[0]
    page.get_by_role("link", name="기간 연장", exact=True).click()
    expect(page.get_by_role("heading", name="연장 미리보기", exact=True)).to_be_visible()
    for value in ("2027-01-01", "2027-12-31", "100,000원"):
        expect(page.get_by_role("cell", name=value, exact=True).last).to_be_visible()
    confirmation = page.get_by_label(CONFIRM, exact=True)
    expect(confirmation).to_be_focused()
    confirmation.check()
    save = page.get_by_role("button", name="기간 연장 저장", exact=True)
    page.once("dialog", lambda dialog: dialog.dismiss())
    save.click()
    expect(save).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    save.click()
    expect(page.get_by_role("status")).to_have_text("기간을 연장하고 새 동참금을 등록했습니다.")
    expect(page.get_by_role("cell", name="2027-01-01 ~ 2027-12-31", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="2번 · 대웅전 A열 02", exact=True)).to_be_visible()
    expect(page.get_by_role("definition")).to_have_text(["100,000원", "0원", "100,000원"])
    expect(page.get_by_role("link", name=re.compile(r"^이전 접수 [0-9]+번 보기$"))).to_have_attribute("href", prior)
    page.screenshot(path=screenshots / CAPTURES[0], full_page=True)

    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_role("link", name="입금", exact=True).click()
    page.get_by_label("금액 (원)", exact=True).fill("30000")
    page.get_by_label("내역", exact=True).fill("가상 연장 접수 일부 입금")
    page.get_by_role("button", name="입금 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("입금을 기록했습니다.")
    page.get_by_role("link", name="미수 정정", exact=True).click()
    page.get_by_label("처리 방법", exact=True).select_option("0원")
    page.get_by_label("정정 사유", exact=True).fill(REASON)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="미수 정정 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("미수 금액을 정정했습니다.")
    expect(page.get_by_role("definition")).to_have_text(["30,000원", "30,000원", "0원"])
    row = page.get_by_role("row").filter(has=page.get_by_role("cell", name=REASON, exact=True))
    for value in ("0원 처리", "100,000원", "30,000원", REASON):
        expect(row.get_by_role("cell", name=value, exact=True)).to_be_visible()
    page.screenshot(path=screenshots / CAPTURES[1], full_page=True)


SCENARIOS = (("K17. 등접수 기간 연장과 미수 0원 처리", renew_and_adjust, CAPTURES),)
