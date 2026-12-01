"""가상 축원과 행사 자료를 사용해 문자 선택, 검토, 보관을 확인한다."""

from datetime import datetime, timedelta, timezone
import re


LABELS = (
    ("/events?year=2026", "행사 문자 준비", "link"),
    ("/birthdays?start=03-01&end=03-31", "이 달 생일자 문자 준비", "link"),
    ("/modum?modum=1", "이 모듬 문자 준비", "link"),
    ("/messages", "문자 발송 준비", "heading"),
    ("/messages?source=event&event={event}", "행사", None),
    ("/messages?source=event&event={event}", "대상 불러오기", "button"),
    ("/messages?source=birthday", "생일 월", None),
    ("/messages?source=expiry", "만료까지 남은 일수", None),
    ("/messages?source=modum", "모듬", None),
    ("/messages?household={household}", "회신번호", None),
    ("/messages?household={household}", "저장 문구", None),
    ("/messages?household={household}", "문자 본문", None),
    ("/messages?household={household}", "수신자와 본문 검토", "button"),
    ("/messages#review", "수신자 검토", "heading"),
    ("/messages#review", "선택·본문 수정", "button"),
    ("/messages#review", "보관함에 저장", "button"),
    ("/messages/templates", "문구 이름", None),
    ("/messages/templates", "문구 본문", None),
    ("/messages/history", "문자 보관 기록", "heading"),
)


def add_household(page, expect, name, mobile="", consent=False, kind="신도"):
    page.goto("/chukwon/new")
    page.get_by_label("대주 성명", exact=True).fill(name)
    page.get_by_label("신도 구분", exact=True).select_option(label=kind)
    page.get_by_label("휴대전화", exact=True).fill(mobile)
    page.get_by_label("문자 수신 동의", exact=True).set_checked(consent)
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    path = re.search(r"/chukwon/[0-9]+", page.url)[0]
    editor = page.get_by_role("link", name=f"{name} 가족 수정", exact=True).get_attribute("href")
    return path, editor


def local_archive_journey(page, expect, screenshots, ctx):
    today = datetime.now(timezone(timedelta(hours=9))).date()
    ending = today + timedelta(days=2)
    selected = "가상해온"
    omitted = "가상다온"
    no_consent = "가상여울"
    no_number = "가상나루"
    households = {}
    for name, mobile, consent in (
        (selected, "010-0000-7251", True),
        (omitted, "010-0000-7252", True),
        (no_consent, "010-0000-7253", False),
        (no_number, "", True),
    ):
        households[name] = add_household(page, expect, name, mobile, consent,
                                         kind="비신도" if name == omitted else "신도")

    household, member_editor = households[selected]
    page.goto(household)
    page.get_by_role("link", name="이 축원 문자 준비", exact=True).click()
    expect(page.get_by_role("checkbox", name=f"{selected} 선택", exact=True)).to_be_checked()

    for editor, calendar, day in ((member_editor, "양", "5"), (households[omitted][1], "음", "25")):
        page.goto(editor)
        page.get_by_label("음양", exact=True).select_option(calendar)
        page.get_by_label("생년", exact=True).fill(str(today.year - 45))
        page.get_by_label("생월", exact=True).fill("5")
        page.get_by_label("생일", exact=True).fill(day)
        page.get_by_role("button", name="저장", exact=True).click()
        expect(page.get_by_role("status")).to_have_text("가족 정보를 저장했습니다.")
    page.goto("/birthdays")
    page.get_by_label("양력 시작 월일", exact=True).fill("05-01")
    page.get_by_label("양력 끝 월일", exact=True).fill("05-07")
    page.get_by_label("최소 나이", exact=True).fill("45")
    page.get_by_label("최대 나이", exact=True).fill("50")
    page.get_by_label("신도 구분", exact=True).select_option(label="신도")
    page.get_by_role("button", name="검색", exact=True).click()
    expect(page.get_by_role("cell", name=selected, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=omitted, exact=True)).to_have_count(0)
    page.get_by_role("link", name="이 달 생일자 문자 준비", exact=True).click()
    expect(page.get_by_label("생일 월", exact=True)).to_have_value("5")
    expect(page.get_by_role("checkbox", name=f"{selected} 선택", exact=True)).to_be_checked()
    expect(page.get_by_role("checkbox", name=f"{omitted} 선택", exact=True)).to_have_count(0)
    page.get_by_label("회신번호", exact=True).fill("010-0000-7250")
    page.get_by_label("문자 본문", exact=True).fill("{이름}님, {날짜} 생일을 축하합니다.")
    page.get_by_role("button", name="수신자와 본문 검토", exact=True).click()
    expect(page.get_by_role("heading", name="수신자 검토", exact=True)).to_be_visible()
    expected_scope = ("양력 시작 월일 05-01 · 양력 끝 월일 05-07 · 최소 나이 45 · 최대 나이 50 · 신도 구분 신도"
                      " · 생일 기준 저장된 생일 월일 · 정렬 기준 생일 · 정렬 순서 오름차순")
    expect(page.get_by_text(expected_scope, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=selected, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=omitted, exact=True)).to_have_count(0)
    page.screenshot(path=screenshots / "k25_handoff.png", full_page=True)

    page.goto("/modum")
    group = page.get_by_label("모듬", exact=True)
    group.select_option(label="공양 봉사")
    group_id = group.input_value()
    page.get_by_role("checkbox", name=f"{selected} 선택", exact=True).check()
    page.get_by_label("변경할 모듬", exact=True).select_option(group_id)
    page.get_by_role("button", name="모듬에 추가", exact=True).click()
    expect(page.get_by_role("heading", name="모듬 소속 변경 확인", exact=True)).to_be_visible()
    page.get_by_role("button", name="변경 확정", exact=True).click()
    expect(page.get_by_text("1세대의 모듬 소속을 변경했습니다.", exact=True)).to_be_visible()
    page.goto(f"/modum?modum={group_id}")
    expect(page.get_by_role("cell", name=selected, exact=True)).to_be_visible()
    page.get_by_role("link", name="이 모듬 문자 준비", exact=True).click()
    expect(page.get_by_label("모듬", exact=True)).to_have_value(group_id)
    expect(page.get_by_role("checkbox", name=f"{selected} 선택", exact=True)).to_be_checked()

    event_name = "가상 연꽃 법회"
    response = page.request.post("/events/new", form={
        "year": today.year, "category": "일반행사", "name": event_name, "start_on": today.isoformat(),
        "end_on": ending.isoformat(), "intake_type": "일반접수", "fee_type": "동참금", "amount": 0,
    }, max_redirects=0)
    assert response.status == 303, response.text()
    event_list = f"/events?year={today.year}"
    page.goto(event_list)
    event_link = page.get_by_role("link", name=f"{event_name} 행사 문자 준비", exact=True)
    event_id = re.search(r"[?&]event=(\d+)$", event_link.get_attribute("href"))[1]
    for path, editor in households.values():
        response = page.request.post("/intake", form={
            "household": path.rsplit("/", 1)[1], "event": event_id, "member_ids": editor.rsplit("/", 1)[1],
        }, max_redirects=0)
        assert response.status == 303, response.text()

    page.goto("/messages?source=expiry")
    page.get_by_label("만료까지 남은 일수", exact=True).fill("2")
    page.get_by_role("button", name="대상 불러오기", exact=True).click()
    matching = page.get_by_role("row").filter(has=page.get_by_role("checkbox", name=f"{selected} 선택", exact=True))
    expect(matching.get_by_role("cell", name=ending.isoformat(), exact=True)).to_be_visible()

    template_name = "가상 법회 안내"
    page.goto("/messages")
    page.get_by_role("link", name="문구 관리", exact=True).click()
    page.get_by_label("문구 이름", exact=True).fill(template_name)
    page.get_by_label("문구 본문", exact=True).fill("{이름}님, {날짜} {행사} 안내입니다.")
    page.get_by_role("button", name="문구 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("문구를 저장했습니다.")

    page.goto(event_list)
    expect(page.get_by_role("heading", name="행사설정", exact=True)).to_be_visible()
    event_link.click()
    expect(page.get_by_label("행사", exact=True)).to_have_value(event_id)
    expect(page.get_by_role("heading", name=f"행사 · {today.year}년 {event_name}", exact=True)).to_be_visible()
    expect(page.get_by_role("checkbox", name=f"{selected} 선택", exact=True)).to_be_checked()
    expect(page.get_by_role("checkbox", name=f"{omitted} 선택", exact=True)).to_be_checked()
    expect(page.get_by_role("cell", name="수신 동의 없음", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="휴대전화 없음", exact=True)).to_be_visible()

    page.get_by_role("checkbox", name=f"{omitted} 선택", exact=True).uncheck()
    page.get_by_label("회신번호", exact=True).fill("010-0000-7250")
    page.get_by_label("저장 문구", exact=True).select_option(label=template_name)
    page.get_by_role("button", name="수신자와 본문 검토", exact=True).click()

    page.get_by_role("button", name="선택·본문 수정", exact=True).click()
    expect(page.get_by_role("checkbox", name=f"{omitted} 선택", exact=True)).not_to_be_checked()
    expect(page.get_by_label("회신번호", exact=True)).to_have_value("010-0000-7250")
    page.get_by_role("button", name="수신자와 본문 검토", exact=True).click()

    # Change the stored number while the first review is displayed to exercise the stale review path.
    record_path = households[selected][0]
    response = page.request.post(record_path, form={
        "kind": "신도", "mobile": "010-0000-7259", "sms_ok": "1",
    }, max_redirects=0)
    assert response.status == 303, response.text()
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(lambda response: response.url.endswith("/messages")
                              and response.request.method == "POST") as stale:
        page.get_by_role("button", name="보관함에 저장", exact=True).click()
    assert stale.value.status == 409
    expect(page.get_by_role("alert")).to_contain_text("다시 검토해 주세요")
    page.get_by_role("button", name="수신자와 본문 검토", exact=True).click()

    result = f"{selected}님, {today.isoformat()} {event_name} 안내입니다."
    expect(page.get_by_role("heading", name="수신자 검토", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="010-0000-7259", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=result, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=omitted, exact=True)).to_have_count(0)
    expect(page.get_by_role("cell", name="수신 동의 없음", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="휴대전화 없음", exact=True)).to_be_visible()
    expect(page.get_by_role("definition").filter(has_text=re.compile(r"^SMS · \d+바이트$"))).to_be_visible()
    page.screenshot(path=screenshots / "k25_review.png", full_page=True)

    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="보관함에 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("문자 보관함에 기록했습니다. 실제로 보내지 않았습니다.")
    expect(page.get_by_role("heading", name="문자 보관 기록", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="보관(미발송)", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=f"행사 · {today.year}년 {event_name}", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="010-0000-7250", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=template_name, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=result, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name=omitted, exact=True)).to_have_count(0)
    page.screenshot(path=screenshots / "k25_archived.png", full_page=True)

    page.goto("/admin/audit")
    expect(page.get_by_role("cell", name="messaging.compose", exact=True)).to_have_count(1)


SCENARIOS = (
    ("K25 · 문자 수신자 검토 및 로컬 보관", local_archive_journey,
     ("k25_handoff.png", "k25_review.png", "k25_archived.png")),
)
