"""생전예수재·생전위패 기록과 인쇄 미리보기."""

from hmac import compare_digest

from .. import auth, db
from .. import services as svc
from ..web import (badge, button, buttons, field, form, h, hidden, household_label,
                   input_box, link, panel, select_box, table, textarea, url)


KINDS = ("생전예수재", "생전위패")
CALENDARS = (("양", "양력"), ("음", "음력"))
STATUSES = ("접수", "취소", "가족 연결 없음")
AUDIT_VALUES = ("household_id", "member_id", "registration_id", "kind", "calendar",
                "leap_month", "rite_y", "rite_m", "rite_d", "status")
REVIEW_CONFLICT = "검토한 뒤 축원, 가족, 행사 접수 또는 기록이 바뀌었습니다. 현재 기록을 다시 확인해 주세요."


def get_rite(conn, rite_id):
    row = conn.execute("SELECT * FROM living_rite WHERE id = ?", (rite_id,)).fetchone()
    if row is None:
        raise svc.NotFound("생전예수재·위패 기록을 찾을 수 없습니다.")
    return row


def rite_date(row):
    calendar = "음력 윤달" if row["leap_month"] else dict(CALENDARS)[row["calendar"]]
    return f'{calendar} {row["rite_y"]}년 {row["rite_m"]}월 {row["rite_d"]}일'


def index(page):
    kind = svc.choice(page.query.get("kind", ""), "종류", ("", *KINDS))
    year = svc.number(page.query.get("year"), "연도", 1900, 2100, optional=True)
    status = svc.choice(page.query.get("status", "접수"), "상태", STATUSES)
    records = page.conn.execute("""
        SELECT r.*, h.chukwon_no FROM living_rite r JOIN household h ON h.id = r.household_id
        LEFT JOIN member m ON m.id = r.member_id AND m.household_id = r.household_id
        WHERE (CASE WHEN r.status = '취소' THEN '취소' WHEN m.id IS NULL THEN '가족 연결 없음'
                    ELSE '접수' END) = ?
          AND (? = '' OR r.kind = ?) AND (? IS NULL OR r.rite_y = ?)
        ORDER BY r.rite_y DESC, r.rite_m DESC, r.leap_month DESC, r.rite_d DESC, r.id DESC
    """, (status, kind, kind, year, year))
    rows = []
    for row in records:
        path = f'/rites/{row["id"]}'
        preview = link("미리보기", path + "/print", class_="button quiet",
                       aria_label=f'{row["patron_name"]} {row["kind"]} 미리보기') if status == "접수" else "—"
        rows.append((h(row["kind"]), link(row["patron_name"], path), h(row["chukwon_no"]),
                     h(rite_date(row)), badge(status), preview))
    filters = form("/rites", (
        field("종류", select_box, "kind", (("", "전체"), *KINDS), kind, autofocus=True)
        + field("연도", input_box, "year", year, type="number", min=1900, max=2100)
        + field("상태", select_box, "status", STATUSES, status)
        + buttons(button("검색", class_="primary"), link("초기화", "/rites", class_="button quiet"))
    ), method="get", class_="filters")
    actions = ""
    if page.user["role"] in auth.ROLE_POLICY[("rites.editor", "POST")]:
        actions = link("축원에서 새 기록", "/chukwon", class_="button primary")
    body = filters + table(("종류", "대상 성명", "축원번호", "의식 날짜", "상태", "출력"), rows,
                           "조건에 맞는 기록이 없습니다.")
    return page.content("생전예수재·위패", panel("기록 목록", body), actions=actions)


def default_tablet(kind, name):
    return f"{name} {kind}"


def validated_fields(fields, household_id, prior, members, registrations):
    member = None
    if fields.get("member_id") or prior is None or prior["member_id"] is not None:
        member_id = svc.record_id(fields.get("member_id"), "대상 가족")
        member = next((row for row in members if row["id"] == member_id), None)
        if member is None:
            raise svc.RuleError("이 축원에 속한 대상 가족을 선택해 주세요.")
    registration_id = None
    if fields.get("registration_id"):
        registration_id = svc.record_id(fields["registration_id"], "연결할 행사 접수")
        if not any(row["id"] == registration_id for row in registrations):
            raise svc.RuleError("이 축원에 속한 행사 접수를 선택해 주세요.")
    kind = svc.choice(fields.get("kind"), "종류", KINDS)
    calendar = svc.choice(fields.get("calendar"), "음양", ("양", "음"))
    leap_month = svc.number(fields.get("leap_month", "0"), "윤달", 0, 1)
    if leap_month and calendar != "음":
        raise svc.RuleError("윤달은 음력 날짜에만 선택할 수 있습니다.")
    year = svc.number(fields.get("rite_y"), "의식 연도", 1900, 2100)
    month = svc.number(fields.get("rite_m"), "의식 월", 1, 12)
    day = svc.number(fields.get("rite_d"), "의식 일", 1, 30 if calendar == "음" else 31)
    if calendar == "양":
        svc.date_value(f"{year:04d}-{month:02d}-{day:02d}", "의식")
    member_id = member["id"] if member is not None else None
    name = member["name"] if member is not None else prior["patron_name"]
    tablet = svc.clean(fields.get("tablet_text"), "위패 문구", limit=200)
    if not tablet or (prior is not None and (
        tablet == default_tablet(prior["kind"], prior["patron_name"])
        or (member_id != prior["member_id"] and tablet == prior["tablet_text"])
    )):
        tablet = default_tablet(kind, name)
    return dict(household_id=household_id, member_id=member_id, registration_id=registration_id,
                kind=kind, patron_name=name, calendar=calendar, leap_month=leap_month, rite_y=year,
                rite_m=month, rite_d=day, tablet_text=tablet,
                memo=svc.clean(fields.get("memo"), "비고", limit=2000), updated_at=db.now().isoformat())


def save_rite(page, prior, values):
    if prior is None:
        # Reserve IDs from deleted records too, so stale links never resolve to a new rite.
        rite_id = page.conn.execute("""
            INSERT INTO living_rite (id, household_id, member_id, registration_id, kind, patron_name, calendar,
                                     leap_month, rite_y, rite_m, rite_d, tablet_text, memo, created_at, updated_at)
            VALUES (MAX(COALESCE((SELECT MAX(id) FROM living_rite), 0),
                        COALESCE((SELECT MAX(entity_id) FROM audit_log WHERE entity = 'living_rite'), 0)) + 1,
                    :household_id, :member_id, :registration_id, :kind, :patron_name, :calendar,
                    :leap_month, :rite_y, :rite_m, :rite_d, :tablet_text, :memo, :updated_at, :updated_at)
        """, values).lastrowid
    else:
        rite_id = prior["id"]
        page.conn.execute("""
            UPDATE living_rite SET member_id = :member_id, registration_id = :registration_id, kind = :kind,
                patron_name = :patron_name, calendar = :calendar, leap_month = :leap_month, rite_y = :rite_y,
                rite_m = :rite_m, rite_d = :rite_d, tablet_text = :tablet_text, memo = :memo, updated_at = :updated_at
            WHERE id = :id
        """, {**values, "id": rite_id})
    return record_saved(page, prior, rite_id)


def record_saved(page, prior, rite_id):
    saved = get_rite(page.conn, rite_id)
    page.record_update("living_rite", rite_id, {} if prior is None else prior, saved, AUDIT_VALUES,
                       related={"household": saved["household_id"]})
    return page.redirect(f"/rites/{rite_id}", "rite-saved")


def rite_context(page, household_id):
    return (svc.get_household(page.conn, household_id), svc.members(page.conn, household_id),
            svc.registrations(page.conn, household_id=household_id))


def rite_review(page, action, prior, context):
    household, members, registrations = context
    return db.signed_review(page.conn, f"rites.{action}", [
        page.user["id"], page.session_token, dict(prior) if prior is not None else None,
        dict(household), [dict(row) for row in members], [dict(row) for row in registrations],
    ])


def matches_review(page, action, prior, context):
    supplied = page.fields.get("review_token", "")
    if not supplied:
        raise svc.RuleError("기록을 열고 내용을 확인한 뒤 다시 시도해 주세요.")
    return compare_digest(supplied.encode(), rite_review(page, action, prior, context).encode())


def cancel_rite(page, prior):
    page.conn.execute("UPDATE living_rite SET status = '취소', updated_at = ? WHERE id = ?",
                      (db.now().isoformat(), prior["id"]))
    return record_saved(page, prior, prior["id"])


def rite_fields(values, members, registrations, *, allow_detached=False, readonly=False):
    member_choices = [(row["id"], f'{row["name"]} · {row["relation"]}') for row in members]
    empty_label = f'{values["patron_name"]} (가족 연결 없음)' if allow_detached else "대상 가족 선택"
    registration_choices = [(row["id"], f'{row["event_year"]} · {row["event_name"]} · 접수 {row["reg_no"]}번')
                            for row in registrations]
    return (
        field("대상 가족", select_box, "member_id", (("", empty_label), *member_choices),
              values.get("member_id") or "", required=not allow_detached, autofocus=not readonly, disabled=readonly)
        + field("종류", select_box, "kind", KINDS, values.get("kind"), disabled=readonly)
        + field("연결할 행사 접수", select_box, "registration_id", (("", "연결 없음"), *registration_choices),
                values.get("registration_id") or "", disabled=readonly)
        + field("음양", select_box, "calendar", CALENDARS, values.get("calendar"), disabled=readonly)
        + field("윤달", select_box, "leap_month", ((0, "평달"), (1, "윤달")), values.get("leap_month"),
                hint="음력 날짜에만 윤달을 선택해 주세요.", disabled=readonly)
        + field("의식 연도", input_box, "rite_y", values.get("rite_y"), type="number", min=1900, max=2100,
                required=True, readonly=readonly)
        + field("의식 월", input_box, "rite_m", values.get("rite_m"), type="number", min=1, max=12,
                required=True, readonly=readonly)
        + field("의식 일", input_box, "rite_d", values.get("rite_d"), type="number", min=1, max=31,
                required=True, readonly=readonly)
        + field("위패 문구", input_box, "tablet_text", values.get("tablet_text"), maxlength=200, wide=True,
                hint="비워 두면 대상 이름과 종류로 채웁니다." if not readonly else "", readonly=readonly)
        + field("비고", textarea, "memo", values.get("memo"), maxlength=2000, rows=2, wide=True, readonly=readonly)
    )


def editor(page, rite_id=None, *, status=None):
    prior = get_rite(page.conn, rite_id) if rite_id is not None else None
    household_key = prior["household_id"] if prior is not None else page.query.get("household")
    if not household_key:
        if page.fields is not None:
            raise svc.RuleError("축원을 먼저 선택해 주세요.")
        return page.content("생전예수재·위패 입력", panel("축원 선택",
                            link("축원검색에서 선택", "/chukwon", class_="button primary")), back="/rites")
    household_id = svc.record_id(household_key, "축원")
    context = rite_context(page, household_id)
    household, members, registrations = context
    path = f"/rites/{rite_id}" if prior is not None else url("/rites/new", household=household_id)
    today = db.today()
    values = dict(prior) if prior is not None else dict(member_id=household["head_member_id"], kind=KINDS[0],
                                                       calendar="양", leap_month=0, rite_y=today.year,
                                                       rite_m=today.month, rite_d=today.day)
    canceled = prior is not None and prior["status"] == "취소"
    if page.fields is not None:
        intent = svc.choice(page.fields.get("intent", "save"), "기록 처리", ("save", "cancel"))
        if intent == "cancel" and prior is None:
            raise svc.RuleError("취소할 기록을 먼저 열어 주세요.")
        if not matches_review(page, intent, prior, context):
            page.error = REVIEW_CONFLICT
            status = 409
        elif canceled:
            raise svc.RuleError("취소한 기록은 수정할 수 없습니다.")
        elif intent == "cancel":
            return cancel_rite(page, prior)
        else:
            values.update(page.fields)
            saved = page.attempt(lambda: validated_fields(page.fields, household_id, prior, members, registrations))
            if saved is not None:
                return save_rite(page, prior, saved)

    can_edit = not canceled and page.user["role"] in auth.ROLE_POLICY[("rites.editor", "POST")]
    allow_detached = prior is not None and prior["member_id"] is None
    if allow_detached:
        values["patron_name"] = prior["patron_name"]
    controls = rite_fields(values, members, registrations, allow_detached=allow_detached, readonly=not can_edit)
    if can_edit:
        body = form(path, hidden("review_token", rite_review(page, "save", prior, context))
                    + controls + buttons(button("저장", class_="primary")), class_="form-grid")
    else:
        body = f'<div class="form-grid">{controls}</div>'
    actions = ""
    if prior is not None:
        summary = (f'<p class="record-line"><strong>{h(prior["patron_name"])}</strong>'
                   f'<span>{h(rite_date(prior))}</span>{badge(prior["status"])}</p>')
        body = summary + body
        if can_edit:
            body += form(path, hidden("intent", "cancel") + hidden("review_token", rite_review(page, "cancel", prior, context))
                         + button("기록 취소", class_="secondary"), class_="footer-actions",
                         data_confirm="이 기록을 취소하시겠습니까?")
        if page.user["role"] in auth.ROLE_POLICY[("rites.remove", "POST")]:
            body += form(path + "/delete", hidden("review_token", rite_review(page, "remove", prior, context))
                         + button("기록 삭제", class_="danger"),
                         class_="footer-actions", data_confirm="이 기록을 영구 삭제하시겠습니까?")
        actions = link("인쇄 미리보기", path + "/print", class_="button secondary")
    title = "생전예수재·위패 기록" if prior is not None else "생전예수재·위패 입력"
    related = link("축원 보기", f"/chukwon/{household_id}")
    if prior is not None and prior["registration_id"] is not None:
        related = buttons(related, link("행사 접수 보기", f'/intake/{prior["registration_id"]}'))
    body = panel(household_label(household), body, action=related)
    return page.content(title, body, actions=actions, back="/rites", status=status or page.error_status())


def remove(page, rite_id):
    prior = get_rite(page.conn, rite_id)
    if not matches_review(page, "remove", prior, rite_context(page, prior["household_id"])):
        page.error = REVIEW_CONFLICT
        page.fields = None
        return editor(page, rite_id, status=409)
    page.conn.execute("DELETE FROM living_rite WHERE id = ?", (rite_id,))
    page.record_write("living_rite", rite_id, "deleted", before={key: prior[key] for key in AUDIT_VALUES},
                      after={}, related={"household": prior["household_id"]})
    return page.redirect("/rites", "rite-deleted")


def print_rite(page, rite_id):
    row = get_rite(page.conn, rite_id)
    kind = row["kind"]
    preview, back = f"{kind} 미리보기", f"/rites/{rite_id}"
    if row["status"] == "취소":
        body = ('<div class="print-stack no-print"><article class="print-paper receipt-sheet">'
                '<strong class="void-watermark">취소</strong><p>취소한 기록은 인쇄할 수 없습니다.</p></article></div>')
        return page.print_document(preview, body, back, printable=False)
    linked = page.conn.execute("SELECT 1 FROM member WHERE id = ? AND household_id = ?",
                               (row["member_id"], row["household_id"])).fetchone()
    if linked is None:
        page.error = "연결된 가족이 없습니다. 대상 가족을 선택한 뒤 인쇄해 주세요."
        return page.print_document(preview, "", back, printable=False)
    title = "생전예수재 접수표" if kind == KINDS[0] else "생전위패 기재표"
    details = [("대상 성명", row["patron_name"]), ("의식 날짜", rite_date(row)), ("상태", row["status"])]
    details_html = "".join(f"<div><dt>{h(label)}</dt><dd>{h(value)}</dd></div>" for label, value in details)
    inscription = f'<h3>위패 문구</h3><p>{h(row["tablet_text"])}</p>'
    details_block = f'<dl class="print-details">{details_html}</dl>'
    content = details_block + inscription if kind == KINDS[0] else inscription + details_block
    body = ('<div class="print-stack"><article class="print-paper receipt-sheet">'
            f'<h2>{h(title)}</h2><p class="hint">연화사 · 견본</p>{content}'
            '<div class="receipt-sign"><p>연화사 <span class="seal">(직인)</span></p></div>'
            '</article></div>')
    return page.print_document(preview, body, back)
