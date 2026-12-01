"""Named recurring birthday greetings with live recipient review."""

from hmac import compare_digest
from http import HTTPStatus
import json
import re

from .. import birthday_lists as lists, db, services as svc
from ..web import button, buttons, field, form, h, hidden, input_box, link, panel, select_box, table, url


PATH = "/birthdays/presets"
EDIT_CHANGED = "반복 인사 조건이 바뀌었습니다. 현재 조건을 다시 확인해 주세요."


def filter_controls(scope, *, include_year):
    controls = (
        field("생일 기준", select_box, "basis", lists.BASIS, scope.get("basis", "recorded"))
        + field("양력 시작 월일", input_box, "start", scope.get("start"), placeholder="MM-DD", maxlength=5,
                autofocus=include_year)
        + field("양력 끝 월일", input_box, "end", scope.get("end"), placeholder="MM-DD", maxlength=5)
        + field("최소 나이", input_box, "min_age", scope.get("min_age"), type="number", min=1, max=150)
        + field("최대 나이", input_box, "max_age", scope.get("max_age"), type="number", min=1, max=150)
        + field("신도 구분", select_box, "kind", (("", "전체신도"), *svc.HOUSEHOLD_KINDS), scope.get("kind", ""))
        + field("대상 범위", select_box, "people", lists.PEOPLE, scope.get("people", ""))
        + field("주소 조건", select_box, "address", lists.ADDRESSES, scope.get("address", ""))
        + field("정렬 기준", select_box, "sort", lists.SORTS, scope.get("sort", "birthday"))
        + field("정렬 순서", select_box, "direction", lists.DIRECTIONS, scope.get("direction", "asc"))
    )
    if include_year:
        controls += field("기준 연도", input_box, "year", scope.get("year"), type="number", min=1900, max=9999,
                          placeholder=str(db.today().year))
    return controls


def preset(conn, preset_id):
    row = conn.execute("SELECT * FROM birthday_greeting_preset WHERE id = ?", (preset_id,)).fetchone()
    if row is None:
        raise svc.NotFound("반복 인사 조건을 찾을 수 없습니다.")
    return row


def default_year(scope):
    today = db.today()
    start, end = scope.get("start"), scope.get("end")
    began_last_year = start and end and start > end and today.strftime("%m-%d") <= end
    return today.year - bool(began_last_year)


def message_scope(conn, preset_id, raw_year=None):
    row = preset(conn, preset_id)
    scope = lists.search_scope(json.loads(row["scope_json"]))
    year = svc.number(raw_year, "기준 연도", 1900, 9999, optional=True)
    start = scope.get("start") or scope.get("end") or "01-01"
    if not scope.get("start") and not scope.get("end"):
        scope["whole_year"] = "1"
    return {
        **scope, "source": "birthday", "month": start[:2],
        "year": str(year or default_year(scope)), "birthday_preset": str(preset_id),
        "template_id": row["template_id"] or "", "callback": row["callback"],
    }


def signature(page, previous):
    return db.signed_review(page.conn, "birthday.greeting-preset",
                            [page.user["id"], page.session_token, dict(previous)])


def edit_form(page, scope, values, *, previous=None):
    from .messaging import template_list

    choices = [(0, "직접 작성"), *((row["id"], row["name"]) for row in template_list(page.conn))]
    action = f'{PATH}/{previous["id"]}' if previous else PATH
    controls = (
        field("조건 이름", input_box, "name", values.get("name"), maxlength=100, required=True, autofocus=True)
        + filter_controls(scope, include_year=False)
        + field("저장 문구", select_box, "template_id", choices, values.get("template_id") or 0)
        + field("회신번호", input_box, "callback", values.get("callback"), type="tel", maxlength=30)
    )
    if previous:
        controls += hidden("review_token", signature(page, previous))
    return form(action, controls + buttons(button("조건 저장", class_="primary")), class_="form-grid")


def save(page, previous=None):
    from .messaging import CALLBACK, get_template, phone_parts

    name = svc.clean(page.fields.get("name"), "조건 이름", required=True, limit=100)
    scope = lists.search_scope(page.fields)
    recurring = {key: value for key, value in scope.items() if key not in ("year", "whole_year", "start_on", "end_on")}
    callback = svc.clean(page.fields.get("callback"), "회신번호", limit=30)
    if callback:
        callback = phone_parts(callback, CALLBACK)
        if not callback:
            raise svc.RuleError("회신번호를 국내 전화번호 형식으로 입력해 주세요.")
    raw_template = page.fields.get("template_id")
    template_id = svc.record_id(raw_template, "저장 문구") if raw_template not in (None, "", "0") else None
    if template_id:
        get_template(page.conn, template_id)
    duplicate = page.conn.execute(
        "SELECT id FROM birthday_greeting_preset WHERE name = ? COLLATE NOCASE", (name,),
    ).fetchone()
    if duplicate and (not previous or duplicate["id"] != previous["id"]):
        raise svc.RuleError("같은 이름의 반복 인사 조건이 있습니다.")
    encoded = json.dumps(recurring, ensure_ascii=False, sort_keys=True)
    stamp = db.now().isoformat()
    if previous:
        preset_id = previous["id"]
        page.conn.execute("""
            UPDATE birthday_greeting_preset
            SET name = ?, scope_json = ?, template_id = ?, callback = ?, updated_at = ?
            WHERE id = ?
        """, (name, encoded, template_id, callback, stamp, preset_id))
    else:
        preset_id = page.conn.execute("""
            INSERT INTO birthday_greeting_preset (name, scope_json, template_id, callback, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (name, encoded, template_id, callback, stamp)).lastrowid
    page.record_write("birthday_greeting_preset", preset_id, "name", "scope", "template_id", "callback")
    return page.redirect(PATH, "birthday-preset-saved")


def presets(page):
    values = page.fields if page.fields is not None else page.query
    if page.fields is not None:
        saved = page.attempt(lambda: save(page))
        if saved:
            return saved
    raw_year = page.query.get("year")
    year = svc.number(raw_year, "기준 연도", 1900, 9999, optional=True)
    rows = []
    for row in page.conn.execute("""
        SELECT p.*, t.name AS template_name
        FROM birthday_greeting_preset p LEFT JOIN sms_template t ON t.id = p.template_id
        ORDER BY p.name COLLATE NOCASE, p.id
    """):
        scope = json.loads(row["scope_json"])
        lookup = url("/messages", birthday_preset=row["id"], year=year)
        rows.append((
            h(row["name"]), h(f'{scope.get("start") or "01-01"} ~ {scope.get("end") or "12-31"}'),
            h(row["template_name"] or "—"), h(year or default_year(scope)),
            link("문자 준비", lookup, class_="button primary", aria_label=f'{row["name"]} 문자 준비')
            + link("수정", f'{PATH}/{row["id"]}', class_="button quiet", aria_label=f'{row["name"]} 수정'),
        ))
    year_form = form(PATH, field("기준 연도", input_box, "year", year, type="number", min=1900, max=9999)
                     + buttons(button("연도 적용", class_="secondary")), method="get", class_="filters")
    body = panel("저장한 반복 인사", year_form + table(
        ("조건 이름", "월일 범위", "문구", "기준 연도", "관리"), rows, "저장된 조건이 없습니다.",
    ))
    body += panel("새 반복 인사 조건", edit_form(page, values, values))
    return page.content("생일 반복 인사", body, back="/birthdays", status=page.error_status())


def edit(page, preset_id):
    previous = preset(page.conn, preset_id)
    values = dict(previous)
    scope = json.loads(previous["scope_json"])
    status = HTTPStatus.OK
    if page.fields is not None:
        token = page.fields.get("review_token", "")
        if not re.fullmatch(r"[0-9a-f]{64}", token) or not compare_digest(token, signature(page, previous)):
            page.error = EDIT_CHANGED
            status = HTTPStatus.CONFLICT
        else:
            saved = page.attempt(lambda: save(page, previous))
            if saved:
                return saved
            values = scope = page.fields
            status = page.error_status()
    return page.content("반복 인사 조건 수정", panel(previous["name"], edit_form(
        page, scope, values, previous=previous,
    )), back=PATH, status=status)
