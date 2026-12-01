"""종무원이 등 연장을 대체하고 미수를 정정하며 후속 접수의 입금을 보호한다."""

import re
from secrets import token_urlsafe


CONFIRM = "새 기간과 동참금을 확인했습니다"
REPLACEMENT_CONFIRM = "대체 접수 내용을 확인했습니다"
CANCEL_REASON = "가상 연장 접수 취소"
REASON = "가상 미수 정리"
DRAFT_REASON = "가상 다른 탭의 수정 초안"
CHAIN_CANCEL_REASON = "가상 후속 접수 확인 전 취소 초안"
CAPTURES = ("k17_extended.png", "k17_adjusted.png")
LABELS = (
    ("{prior}", "기간 연장", "link"),
    ("{prior}", "미수 정정", "link"),
    ("{prior}/extend", "연장 미리보기", "heading"),
    ("{prior}/extend", CONFIRM, None),
    ("{prior}/extend", "기간 연장 저장", "button"),
    ("{canceled}", "대체 접수 확인", "link"),
    ("{canceled}", CANCEL_REASON, "cell"),
    ("{replacement}", "대체 접수 미리보기", "heading"),
    ("{replacement}", "배정할 등 위치", None),
    ("{replacement}", REPLACEMENT_CONFIRM, None),
    ("{replacement}", "대체 접수 저장", "button"),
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


def change_event_amount(page, expect, ctx):
    admin = page.context.browser.new_page(base_url=ctx.base_url)
    try:
        admin.goto("/login")
        admin.get_by_label("아이디", exact=True).fill("admin")
        admin.get_by_label("비밀번호", exact=True).fill(ctx.admin_password)
        admin.get_by_role("button", name="로그인", exact=True).click()
        admin.goto("/events?year=2026")
        admin.get_by_role("link", name="대웅전 인등", exact=True).click()
        admin.get_by_label("금액 (원)", exact=True).fill("150000")
        admin.get_by_role("button", name="저장", exact=True).click()
        expect(admin.get_by_role("status")).to_have_text("행사를 저장했습니다.")
    finally:
        admin.close()


def confirm_extension(page, expect, *, replacement=False):
    page.get_by_label(REPLACEMENT_CONFIRM if replacement else CONFIRM, exact=True).check()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="대체 접수 저장" if replacement else "기간 연장 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("기간을 연장하고 새 동참금을 등록했습니다.")


def race_cancellation_and_renewal(page, expect, ctx):
    prior_detail = page.get_by_role("link", name="돌아가기", exact=True).get_attribute("href")
    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_role("link", name="기간 연장", exact=True).click()
    confirm_extension(page, expect)
    middle = page.url.split("?")[0]
    extension = middle.removesuffix("/adjust") + "/extend"
    competing = page.context.new_page()
    try:
        competing.goto(extension)
        competing.get_by_label(CONFIRM, exact=True).check()
        page.get_by_label("처리 방법", exact=True).select_option("취소")
        page.get_by_label("정정 사유", exact=True).fill(CHAIN_CANCEL_REASON)

        # Release both real form submissions once both tabs have sent them.
        held = []

        def hold_post(route):
            if route.request.method != "POST":
                route.continue_()
                return
            held.append(route)
            if len(held) == 2:
                for pending in held:
                    pending.continue_()

        page.route(middle, hold_post)
        competing.route(extension, hold_post)
        page.once("dialog", lambda dialog: dialog.accept())
        competing.once("dialog", lambda dialog: dialog.accept())
        with (page.expect_response(lambda response: response.url == middle and response.request.method == "POST")
              as canceled, competing.expect_response(lambda response: response.url == extension
                                                     and response.request.method == "POST") as renewed):
            page.get_by_role("button", name="미수 정정 저장", exact=True).evaluate(
                "button => { setTimeout(() => button.click(), 0); }")
            competing.get_by_role("button", name="기간 연장 저장", exact=True).evaluate(
                "button => { setTimeout(() => button.click(), 0); }")
        page.unroute(middle, hold_post)
        outcome = canceled.value.status, renewed.value.status
        assert outcome in ((303, 422), (409, 303)), outcome
        if outcome[0] == 303:
            expect(page.get_by_role("cell", name=CHAIN_CANCEL_REASON, exact=True)).to_be_visible()
            expect(competing.get_by_role("alert")).to_contain_text("진행 중인 동참금 접수만")
            page.get_by_role("link", name="대체 접수 확인", exact=True).click()
            page.get_by_label("배정할 등 위치", exact=True).select_option(label="2번 · 대웅전 A열 02")
            confirm_extension(page, expect, replacement=True)
            middle = page.url.split("?")[0]
            page.get_by_role("link", name="돌아가기", exact=True).click()
            page.get_by_role("link", name="기간 연장", exact=True).click()
            confirm_extension(page, expect)
        else:
            expect(page.get_by_role("alert")).to_contain_text("후속 연장 접수가 있어 취소할 수 없습니다")
            expect(page.get_by_label("정정 사유", exact=True)).to_have_value(CHAIN_CANCEL_REASON)
            expect(competing.get_by_role("status")).to_have_text("기간을 연장하고 새 동참금을 등록했습니다.")
            page.get_by_role("link", name=re.compile(r"^연장 접수 [0-9]+번 보기$")).click()
            assert page.url.split("?")[0] == competing.url.split("?")[0]
    finally:
        competing.close()

    descendant = page.url.split("?")[0]
    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_role("link", name="입금", exact=True).click()
    page.get_by_label("금액 (원)", exact=True).fill("25000")
    page.get_by_label("내역", exact=True).fill("가상 후속 연장 접수 입금")
    page.get_by_role("button", name="입금 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("입금을 기록했습니다.")

    page.goto(middle)
    page.get_by_label("처리 방법", exact=True).select_option("취소")
    page.get_by_label("정정 사유", exact=True).fill(CHAIN_CANCEL_REASON)
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(lambda response: response.url == middle and response.request.method == "POST") as denied:
        page.get_by_role("button", name="미수 정정 저장", exact=True).click()
    assert denied.value.status == 409
    expect(page.get_by_label("정정 사유", exact=True)).to_have_value(CHAIN_CANCEL_REASON)

    page.goto(f"{prior_detail}/extend")
    paid_link = page.locator(f'a[href="{descendant.removeprefix(ctx.base_url)}"]')
    expect(paid_link).to_be_visible()
    expect(page.get_by_role("button", name="대체 접수 저장", exact=True)).to_have_count(0)
    paid_link.click()
    expect(page.get_by_role("cell", name="2029-01-01 ~ 2029-12-31", exact=True)).to_be_visible()
    expect(page.get_by_role("definition")).to_have_text(["150,000원", "25,000원", "125,000원"])
    expect(page.get_by_role("cell", name="2번 · 대웅전 A열 02", exact=True)).to_be_visible()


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
    page.get_by_role("button", name="동참·입금 검토", exact=True).click()
    page.get_by_role("button", name="검토한 접수 확정", exact=True).click()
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

    change_event_amount(page, expect, ctx)
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(lambda response: response.url.endswith("/extend")
                              and response.request.method == "POST") as stale:
        save.click()
    assert stale.value.status == 409
    expect(page.get_by_role("alert")).to_contain_text("새 미리보기를 확인해 주세요.")
    expect(page.get_by_role("cell", name="150,000원", exact=True)).to_be_visible()
    expect(confirmation).not_to_be_checked()
    confirm_extension(page, expect)
    expect(page.get_by_role("cell", name="2027-01-01 ~ 2027-12-31", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="2번 · 대웅전 A열 02", exact=True)).to_be_visible()
    expect(page.get_by_role("definition")).to_have_text(["150,000원", "0원", "150,000원"])
    canceled = page.url.split("?")[0]
    page.get_by_label("처리 방법", exact=True).select_option("취소")
    page.get_by_label("정정 사유", exact=True).fill(CANCEL_REASON)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="미수 정정 저장", exact=True).click()
    expect(page.get_by_role("cell", name=CANCEL_REASON, exact=True)).to_be_visible()
    page.get_by_role("link", name="대체 접수 확인", exact=True).click()
    expect(page.get_by_role("heading", name="대체 접수 미리보기", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name=re.compile(r"^취소 접수 [0-9]+번 보기$"))).to_have_attribute(
        "href", canceled.removeprefix(ctx.base_url))
    for value in ("2027-01-01", "2027-12-31", "150,000원"):
        expect(page.get_by_role("cell", name=value, exact=True).last).to_be_visible()
    page.get_by_label("배정할 등 위치", exact=True).select_option(label="2번 · 대웅전 A열 02")
    reviewed = page.get_by_label(REPLACEMENT_CONFIRM, exact=True)
    expect(reviewed).not_to_be_checked()
    confirm_extension(page, expect, replacement=True)
    assert page.url.split("?")[0] != canceled
    expect(page.get_by_role("cell", name="2번 · 대웅전 A열 02", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name=re.compile(r"^이전 접수 [0-9]+번 보기$"))).to_have_attribute("href", prior)
    page.screenshot(path=screenshots / CAPTURES[0], full_page=True)

    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_role("link", name="입금", exact=True).click()
    page.get_by_label("금액 (원)", exact=True).fill("30000")
    page.get_by_label("내역", exact=True).fill("가상 연장 접수 일부 입금")
    page.get_by_role("button", name="입금 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("입금을 기록했습니다.")
    page.get_by_role("link", name="미수 정정", exact=True).click()
    stale_tab = page.context.browser.new_page(base_url=ctx.base_url, storage_state=page.context.storage_state())
    try:
        stale_tab.goto(page.url)
        stale_tab.get_by_label("동참금 (원)", exact=True).fill("75000")
        stale_tab.get_by_label("정정 사유", exact=True).fill(DRAFT_REASON)
        page.get_by_label("처리 방법", exact=True).select_option("0원")
        page.get_by_label("정정 사유", exact=True).fill(REASON)
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_response(lambda response: response.url.endswith("/adjust")
                                  and response.request.method == "POST") as waiver:
            page.get_by_role("button", name="미수 정정 저장", exact=True).click()
        assert waiver.value.status == 303
        request = waiver.value.request
        replay = page.request.post(request.url, data=request.post_data,
                                   headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert replay.status == 200
        assert "미수 금액을 정정했습니다." in replay.text()

        stale_tab.once("dialog", lambda dialog: dialog.accept())
        with stale_tab.expect_response(lambda response: response.url.endswith("/adjust")
                                       and response.request.method == "POST") as stale:
            stale_tab.get_by_role("button", name="미수 정정 저장", exact=True).click()
        assert stale.value.status == 409
        expect(stale_tab.get_by_role("alert")).to_contain_text("현재 금액과 정정 내용을 다시 확인해 주세요.")
        expect(stale_tab.get_by_label("동참금 (원)", exact=True)).to_have_value("75000")
        expect(stale_tab.get_by_label("정정 사유", exact=True)).to_have_value(DRAFT_REASON)
        expect(stale_tab.get_by_role("definition")).to_have_text(["30,000원", "30,000원", "0원"])
    finally:
        stale_tab.close()
    page.reload(wait_until="domcontentloaded", timeout=30_000)
    expect(page.get_by_role("status")).to_have_text("미수 금액을 정정했습니다.")
    expect(page.get_by_role("definition")).to_have_text(["30,000원", "30,000원", "0원"])
    row = page.get_by_role("row").filter(has=page.get_by_role("cell", name=REASON, exact=True))
    expect(row).to_have_count(1)
    for value in ("0원 처리", "150,000원", "30,000원", REASON):
        expect(row.get_by_role("cell", name=value, exact=True)).to_be_visible()
    page.screenshot(path=screenshots / CAPTURES[1], full_page=True)
    race_cancellation_and_renewal(page, expect, ctx)


SCENARIOS = (("K17. 등접수 기간 연장·취소 후 대체와 미수 0원 처리", renew_and_adjust, CAPTURES),)
