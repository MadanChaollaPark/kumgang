"""K25 문자 발송 준비와 로컬 보관 기록."""

from dataclasses import asdict, dataclass, field as dataclass_field
from datetime import date, timedelta
from hashlib import sha256
from hmac import compare_digest
from http import HTTPStatus
import json
import re
from secrets import token_hex

from .. import auth, db, services as svc
from ..web import (
    badge, button, buttons, check, field, form, h, hidden, input_box, link,
    metrics, panel, select_box, table, textarea, url,
)

SOURCES = {
    "household": ("축원", "household"),
    "modum": ("모듬", "modum"),
    "event": ("행사", "event"),
    "birthday": ("생일", "month"),
    "expiry": ("기간 만료", "days"),
}
BIRTHDAY_FILTERS = {
    "start": "양력 시작 월일", "end": "양력 끝 월일", "min_age": "최소 나이",
    "max_age": "최대 나이", "kind": "신도 구분",
}
PLACEHOLDERS = ("이름", "행사", "날짜")
TOKEN = re.compile(r"\{([^{}]+)\}|([{}])")
MOBILE = re.compile(r"(01[016789])([0-9]{3,4})([0-9]{4})")
CALLBACK = re.compile(
    r"(02|0[3-6][1-5]|070|050[2-8]|01[016789])([0-9]{3,4})([0-9]{4})"
    r"|(1[568][0-9]{2})([0-9]{4})"
)
BATCH_SIZE = 1000
REVIEW_TOKEN = re.compile(r"[0-9a-f]{64}")
ARCHIVE_REVIEW_CHANGED = "검토 내용이 바뀌었거나 유효하지 않습니다. 다시 검토해 주세요."


@dataclass(frozen=True)
class Recipient:
    key: int
    chukwon_no: str
    name: str
    number: str
    event: str
    day: str
    exclusions: tuple


@dataclass(frozen=True)
class Audience:
    source: str
    value: int
    label: str
    recipients: list
    filters: dict[str, str] = dataclass_field(default_factory=dict)


def phone_parts(value, pattern):
    if re.fullmatch(r"[0-9 -]+", value):
        match = pattern.fullmatch(re.sub(r"[ -]", "", value))
        if match:
            return "-".join(part for part in match.groups() if part)


def recipient(household, name, raw_number, day, event="", key=None):
    raw_number = raw_number.strip()
    number = phone_parts(raw_number, MOBILE)
    reasons = []
    if not svc.sms_eligible({**household, "mobile": raw_number}):
        if not household["sms_ok"]:
            reasons.append("수신 동의 없음")
        if household["flags_review"]:
            reasons.append("수신 동의 확인 필요")
        if not raw_number:
            reasons.append("휴대전화 없음")
    if raw_number and not number:
        reasons.append("휴대전화 형식 확인 필요")
    return Recipient(
        key if key is not None else household["id"], household["chukwon_no"],
        name or "이름 미등록", number or raw_number, event, day, tuple(reasons),
    )


def expiry_entries(conn, start, end):
    return conn.execute("""
        SELECT r.id, r.household_id, e.name AS event_name,
               COALESCE(r.term_end, e.end_on) AS expiry
        FROM registration r JOIN event e ON e.id = r.event_id
        WHERE r.status = '접수'
          AND COALESCE(r.term_end, e.end_on) BETWEEN ? AND ?
          AND NOT EXISTS (
              SELECT 1 FROM registration newer WHERE newer.renewed_from_id = r.id AND newer.status = '접수'
          )
        ORDER BY expiry, e.id, r.reg_no, r.id
    """, (start, end)).fetchall()


def audience_for(conn, source, value, filters=None):
    today = db.today()
    day = today.isoformat()
    title, _ = SOURCES[source]
    if source == "household":
        household = svc.get_household(conn, value)
        person = recipient(household, household["head_name"], household["mobile"], day)
        return Audience(source, value, f'{title} · {household["chukwon_no"]}', [person])

    households = {row["id"]: row for row in svc.search_households(conn)}
    if source == "birthday":
        filters = filters or {}
        people = []
        for member in svc.birthdays(conn, **filters):
            month = member["birth_m"]
            if not filters and month != value:
                continue
            household = households.get(member["household_id"])
            if household is None:
                continue
            mobile = member["mobile"]
            if member["id"] == household["head_member_id"]:
                mobile = mobile or household["mobile"]
            month_day = f'{month:02d}-{member["birth_d"]:02d}'
            birthday = month_day
            if member["calendar"] == "양":
                try:
                    birthday = date(today.year, month, member["birth_d"]).isoformat()
                except ValueError:
                    pass
            else:
                birthday = f"음력 {month_day}"
            people.append(recipient(household, member["name"], mobile, birthday, key=member["id"]))
        label = f"{title} · 생일관리 검색 결과" if filters else f"{title} · {value}월"
        return Audience(source, value, label, people, filters)

    if source == "expiry":
        end = (today + timedelta(days=value)).isoformat()
        people = []
        for row in expiry_entries(conn, day, end):
            household = households.get(row["household_id"])
            if household is None:
                continue
            people.append(recipient(
                household, household["head_name"], household["mobile"], row["expiry"],
                row["event_name"], key=row["id"],
            ))
        return Audience(source, value, f"{title} · {day} ~ {end}", people)

    if source == "modum":
        ids = svc.modum_household_ids(conn, value)
        group = next(row for row in svc.modum_groups(conn) if row["id"] == value)
        label = f'{title} · {group["name"]}'
        event_name = ""
    else:
        event = svc.get_event(conn, value)
        ids = {row[0] for row in conn.execute(
            "SELECT DISTINCT household_id FROM registration WHERE event_id = ? AND status = '접수'", (value,)
        )}
        label = f'{title} · {event["year"]}년 {event["name"]}'
        event_name = event["name"]
        day = event["start_on"]
    people = [recipient(row, row["head_name"], row["mobile"], day, event_name)
              for row in households.values() if row["id"] in ids]
    return Audience(source, value, label, people)


def source_value(source, params):
    title, key = SOURCES[source]
    value = params.get(key, "")
    if source == "birthday":
        return svc.number(value, "생일 월", 1, 12)
    if source == "expiry":
        return svc.number(value, "만료까지 남은 일수", 0, 365)
    return svc.record_id(value, title)


def source_panel(page, source, value):
    title, key = SOURCES[source]
    if source == "expiry":
        control = field("만료까지 남은 일수", input_box, key, value if value is not None else 7,
                        type="number", min=0, max=365, required=True, autofocus=value is None)
    elif source == "birthday":
        control = field("생일 월", select_box, key, tuple((m, f"{m}월") for m in range(1, 13)),
                        value if value is not None else db.today().month, autofocus=value is None)
    else:
        if source == "household":
            rows = svc.search_households(page.conn)
            choices = [(row["id"], f'{row["chukwon_no"]} · {row["head_name"] or "이름 미등록"}') for row in rows]
        elif source == "modum":
            choices = [(row["id"], row["name"]) for row in svc.modum_groups(page.conn)]
        else:
            choices = [(row["id"], f'{row["year"]}년 · {row["category"]} · {row["name"]}')
                       for row in svc.events(page.conn)]
        control = field(title, select_box, key, [("", f"{title} 선택"), *choices],
                        value, required=True, autofocus=value is None)
    return panel("수신자 출처", form(
        "/messages", hidden("source", source) + control + buttons(button("대상 불러오기")),
        method="get", class_="filters",
    ))


def source_navigation(source):
    links = [
        link(title, url("/messages", source=key), class_="button primary" if key == source else "button quiet",
             aria_current="true" if key == source else None)
        for key, (title, _) in SOURCES.items()
    ]
    return f'<nav aria-label="문자 대상 출처">{buttons(*links)}</nav>'


def audience_fields(audience, batch):
    return (hidden("source", audience.source) + hidden(SOURCES[audience.source][1], audience.value)
            + hidden("batch", batch) + "".join(hidden(key, value) for key, value in audience.filters.items()))


def batch_navigation(audience, batch, total):
    if total <= 1:
        return ""
    adjacent = []
    for number, label in ((batch - 1, "이전 묶음"), (batch + 1, "다음 묶음")):
        if 1 <= number <= total:
            adjacent.append(link(label, url(
                "/messages", source=audience.source, batch=number,
                **{SOURCES[audience.source][1]: audience.value, **audience.filters},
            ), class_="button quiet"))
    return f'<p class="hint">대상 묶음 {batch} / {total} · 묶음마다 검토하고 보관합니다.</p>{buttons(*adjacent)}'


def recipient_table(people, selected=None):
    rows = []
    for person in people:
        if person.exclusions:
            mark = h("제외")
            reason = h(" · ".join(person.exclusions))
        else:
            mark = check("household_ids", f"{person.name} 선택",
                         selected is None or person.key in selected, value=person.key)
            reason = ""
        rows.append((mark, h(person.chukwon_no), h(person.name), h(person.number or "—"),
                     h(person.event or "—"), h(person.day), reason))
    return table(("선택", "축원번호", "이름", "휴대전화", "행사", "날짜", "제외 사유"),
                 rows, "이 출처에 해당하는 대상이 없습니다.")


def merge_body(body, values):
    def replace(match):
        key = match[1]
        if key not in PLACEHOLDERS:
            raise svc.RuleError("문구에는 {이름}, {행사}, {날짜}만 사용할 수 있습니다.")
        return values[key]
    return TOKEN.sub(replace, body)


def message_body(value):
    body = (value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise svc.RuleError("문자 본문을(를) 입력해 주세요.")
    if len(body) > 2000:
        raise svc.RuleError("문자는 2,000바이트까지 보관할 수 있습니다.")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", body):
        raise svc.RuleError("문자 본문에 사용할 수 없는 문자가 있습니다.")
    return body


def measure(body):
    count = 0
    for char in body:
        try:
            count += len(char.encode("cp949"))
        except UnicodeEncodeError:
            count += len(char.encode("utf-8"))
    if count > 2000:
        raise svc.RuleError("문자는 2,000바이트까지 보관할 수 있습니다.")
    return count, "SMS" if count <= 90 else "MMS"


def get_template(conn, template_id):
    row = conn.execute("SELECT * FROM sms_template WHERE id = ?", (template_id,)).fetchone()
    if row is None:
        raise svc.NotFound("저장 문구를 찾을 수 없습니다.")
    return row


def template_list(conn):
    return conn.execute("SELECT * FROM sms_template ORDER BY name, id").fetchall()


def draft_fields(page, draft):
    choices = [("", "직접 작성"), *((row["id"], row["name"]) for row in template_list(page.conn))]
    return (
        field("회신번호", input_box, "callback", draft.get("callback", ""),
              type="tel", required=True, maxlength=30, autofocus=True)
        + field("저장 문구", select_box, "template_id", choices, draft.get("template_id", ""))
        + field("문자 본문", textarea, "body", draft.get("body", ""), wide=True, rows=4, maxlength=2000,
                hint="직접 작성할 때 입력하세요. 저장 문구를 고르면 해당 문구를 사용합니다. "
                     "사용할 수 있는 값은 {이름}, {행사}, {날짜}입니다.")
    )


def draft_panel(page, audience, people, batch, total, draft, selected):
    scope = audience_filter_summary(audience) + batch_navigation(audience, batch, total)
    if not any(not person.exclusions for person in people):
        return panel(audience.label, scope + recipient_table(people, selected))
    return panel(audience.label, scope + form(
        "/messages", audience_fields(audience, batch)
        + hidden("stage", "review") + recipient_table(people, selected)
        + '<div class="form-grid footer-actions">' + draft_fields(page, draft)
        + buttons(button("수신자와 본문 검토", class_="primary")) + "</div>",
    ))


def prepare(page, audience, people, draft, selected):
    callback = phone_parts(svc.clean(draft.get("callback"), "회신번호", required=True, limit=30), CALLBACK)
    if not callback:
        raise svc.RuleError("회신번호를 국내 전화번호 형식으로 입력해 주세요.")
    allowed = {person.key: person for person in people if not person.exclusions}
    if not selected:
        raise svc.RuleError("수신자를 한 명 이상 선택해 주세요.")
    if not selected <= allowed.keys():
        raise svc.RuleError("대상 또는 수신 동의가 바뀌었습니다. 목록을 다시 검토해 주세요.")
    template_id = svc.number(draft.get("template_id"), "저장 문구", 1, 999_999_999_999_999_999, optional=True)
    template_row = get_template(page.conn, template_id) if template_id else None
    body = message_body(template_row["body"] if template_row else draft.get("body"))
    records = []
    for person in allowed.values():
        if person.key not in selected:
            continue
        rendered = merge_body(body, {"이름": person.name, "행사": person.event or SOURCES[audience.source][0],
                                     "날짜": person.day})
        count, _ = measure(rendered)
        records.append({"name": person.name, "number": person.number, "chukwon_no": person.chukwon_no,
                        "event": person.event, "date": person.day, "body": rendered, "byte_count": count})
    count = max(row["byte_count"] for row in records)
    return {
        "callback": callback, "body": body, "records": records, "byte_count": count,
        "kind": "SMS" if count <= 90 else "MMS",
        "template": dict(template_row) if template_row else None,
    }


def review_signature(page, audience, people, batch, selected, prepared, nonce):
    revision = [
        page.user["id"], page.session_token, nonce, audience.source, audience.value, audience.label,
        batch, sorted(selected), [asdict(person) for person in people], prepared,
    ]
    if audience.source == "birthday":
        revision.append(audience.filters)
    return db.signed_review(page.conn, "messaging.compose", revision)


def carry_draft(audience, batch, draft, selected):
    return (audience_fields(audience, batch)
            + "".join(hidden(key, draft.get(key, "")) for key in ("callback", "body", "template_id"))
            + "".join(hidden("household_ids", value) for value in sorted(selected)))


def message_text(value):
    return h(value).replace("\n", "<br>")


def preview_records(records):
    return table(("축원번호", "수신자", "휴대전화", "본문", "바이트"), [
        (h(row["chukwon_no"]), h(row["name"]), h(row["number"]),
         message_text(row["body"]), h(f'{row["byte_count"]}바이트' if row["byte_count"] else "미기록"))
        for row in records
    ])


def audience_filter_summary(audience):
    if not audience.filters:
        return ""
    summary = " · ".join(f"{BIRTHDAY_FILTERS[key]} {value}" for key, value in audience.filters.items())
    return f'<p class="hint">{h(summary)}</p>'


def review_panel(audience, people, batch, draft, selected, prepared, nonce, signature):
    excluded = [(h(person.name), h(" · ".join(person.exclusions))) for person in people if person.exclusions]
    omitted = sum(not person.exclusions and person.key not in selected for person in people)
    info = (("선택", f"{len(selected)}명"), ("선택 해제", f"{omitted}명"),
            ("회신번호", prepared["callback"]),
            ("문자 종류 및 최대 길이", f'{prepared["kind"]} · {prepared["byte_count"]}바이트'))
    source_label = f'<p class="record-line">출처 <strong>{h(audience.label)}</strong></p>'
    draft_data = carry_draft(audience, batch, draft, selected)
    return (
        panel("수신자 검토", source_label + audience_filter_summary(audience) + metrics(info)
              + preview_records(prepared["records"]))
        + panel("자동 제외", table(("이름", "제외 사유"), excluded, "자동 제외 대상이 없습니다."))
        + buttons(
            form("/messages", draft_data + hidden("stage", "edit") + button("선택·본문 수정", class_="secondary")),
            form(
                "/messages", draft_data + hidden("stage", "archive") + hidden("review_id", nonce)
                + hidden("review_token", signature) + button("보관함에 저장", class_="primary"),
                data_confirm=f"{len(selected)}명의 문자를 보관함에 기록하시겠습니까?",
            ),
        )
    )


def archive(page, audience, prepared, signature):
    review_digest = sha256(signature.encode("ascii")).hexdigest()
    prior = page.conn.execute("""
        SELECT o.id FROM audit_log a JOIN sms_outbox o ON o.id = a.entity_id
        WHERE a.actor_id = ? AND a.action = 'messaging.compose'
          AND json_extract(a.detail_json, '$.related.review_digest') = ?
    """, (page.user["id"], review_digest)).fetchone()
    if prior:
        page.query.update(entry=str(prior["id"]), notice="message-archived")
        return history(page)

    template_row = prepared["template"]
    records = prepared["records"]
    if template_row:
        records[0]["template_name"] = template_row["name"]
    outbox_id = page.conn.execute("""
        INSERT INTO sms_outbox
            (created_at, recipients_json, body, kind, status, source, callback, template_id, byte_count)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (db.now().isoformat(timespec="seconds"), json.dumps(records, ensure_ascii=False), prepared["body"],
          prepared["kind"], svc.SMS_ARCHIVED, audience.label, prepared["callback"],
          template_row["id"] if template_row else None, prepared["byte_count"])).lastrowid
    page.record_write(
        "sms_outbox", outbox_id, "body", "recipients_json", "kind", "status", "source", "callback",
        "template_id", "byte_count",
        related={"source_type": audience.source, "recipient_count": len(records), "kind": prepared["kind"],
                 "template_id": template_row["id"] if template_row else None,
                 "byte_count": prepared["byte_count"], "review_digest": review_digest},
    )
    return page.redirect("/messages/history", "message-archived", entry=outbox_id)


def compose(page):
    draft = page.fields if page.fields is not None else page.query
    source = draft.get("source") or ("household" if draft.get("household") else "")
    svc.choice(source, "수신자 출처", ("", *SOURCES))
    if page.fields is not None and not source:
        raise svc.RuleError("수신자 출처를 선택해 주세요.")

    body = '<p class="hint">문자는 로컬 보관함에만 기록됩니다.</p>' + source_navigation(source)
    actions = link("문구 관리", "/messages/templates", class_="button quiet") + link(
        "보관 기록", "/messages/history", class_="button quiet")
    if not source:
        return page.content("문자 발송 준비", body, actions=actions)

    value = None
    if page.fields is not None or draft.get(SOURCES[source][1], "") != "":
        value = source_value(source, draft)
    if page.fields is None:
        body += source_panel(page, source, value)
    if value is None:
        return page.content("문자 발송 준비", body, actions=actions)

    archive_requested = page.fields is not None and draft.get("stage") == "archive"
    nonce, signature = draft.get("review_id", ""), draft.get("review_token", "")
    confirming = (archive_requested and re.fullmatch(r"[0-9a-f]{32}", nonce)
                  and REVIEW_TOKEN.fullmatch(signature))
    filters = {key: draft[key] for key in BIRTHDAY_FILTERS if draft.get(key)} if source == "birthday" else {}
    try:
        audience = audience_for(page.conn, source, value, filters)
    except (svc.NotFound, svc.RuleError):
        if not confirming:
            raise
        page.error = ARCHIVE_REVIEW_CHANGED
        return page.content("문자 발송 준비", body + source_panel(page, source, None),
                            actions=actions, status=HTTPStatus.CONFLICT)

    total = max(1, (len(audience.recipients) + BATCH_SIZE - 1) // BATCH_SIZE)
    batch = svc.number(draft.get("batch", "1"), "대상 묶음", 1, 999_999_999)
    start = (batch - 1) * BATCH_SIZE
    people = audience.recipients[start:start + BATCH_SIZE]
    selected = None
    conflict = False
    if page.fields is not None:
        try:
            stage = svc.choice(draft.get("stage"), "문자 작업", ("review", "edit", "archive"))
            selected = set(svc.selected_ids(draft.get("household_ids", ()), "수신자"))
            if archive_requested and not confirming:
                raise svc.RuleError(ARCHIVE_REVIEW_CHANGED)
            if stage in ("review", "archive"):
                prepared = prepare(page, audience, people, draft, selected)
                if stage == "review":
                    nonce = token_hex(16)
                    signature = review_signature(page, audience, people, batch, selected, prepared, nonce)
                    body = review_panel(audience, people, batch, draft, selected, prepared, nonce, signature)
                    return page.content("문자 보관 검토", body, actions=actions)
                expected = review_signature(page, audience, people, batch, selected, prepared, nonce)
                if not compare_digest(signature, expected):
                    raise svc.RuleError(ARCHIVE_REVIEW_CHANGED)
        except svc.RuleError as exc:
            conflict = bool(confirming)
            page.error = ARCHIVE_REVIEW_CHANGED if conflict else str(exc)
        else:
            if archive_requested:
                return archive(page, audience, prepared, signature)

    if batch > total:
        if not conflict:
            raise svc.RuleError("대상 묶음이 바뀌었습니다. 출처에서 대상을 다시 불러와 주세요.")
        body += source_panel(page, source, value)
    else:
        body += draft_panel(page, audience, people, batch, total, draft, selected)
    status = HTTPStatus.CONFLICT if conflict else page.error_status()
    return page.content("문자 발송 준비", body, actions=actions, status=status)


def template_editor(values, path, label):
    return form(
        path, field("문구 이름", input_box, "name", values.get("name", ""),
                    required=True, maxlength=100, autofocus=True)
        + field("문구 본문", textarea, "body", values.get("body", ""), required=True, rows=4, maxlength=2000,
                wide=True, hint="치환할 값은 {이름}, {행사}, {날짜}입니다.")
        + buttons(button(label)), class_="form-grid",
    )


def save_template(page, previous=None):
    name = svc.clean(page.fields.get("name"), "문구 이름", required=True, limit=100)
    body = message_body(page.fields.get("body"))
    merge_body(body, {key: key for key in PLACEHOLDERS})
    _, kind = measure(body)
    duplicate = page.conn.execute("SELECT id FROM sms_template WHERE name = ?", (name,)).fetchone()
    if duplicate and (previous is None or duplicate["id"] != previous["id"]):
        raise svc.RuleError("같은 이름의 저장 문구가 있습니다.")
    stamp = db.now().isoformat(timespec="seconds")
    if previous is None:
        template_id = page.conn.execute("""
            INSERT INTO sms_template (name, body, kind, created_at, updated_at) VALUES (?, ?, ?, ?, ?)
        """, (name, body, kind, stamp, stamp)).lastrowid
        page.record_write("sms_template", template_id, "name", "body", "kind", related={"kind": kind})
    else:
        template_id = previous["id"]
        page.conn.execute("""
            UPDATE sms_template SET name = ?, body = ?, kind = ?, updated_at = ? WHERE id = ?
        """, (name, body, kind, stamp, template_id))
        current = {"name": name, "body": body, "kind": kind}
        page.record_update("sms_template", template_id, previous, current, {"kind"})
    return page.redirect("/messages/templates", "template-saved")


def templates(page):
    if page.fields is not None:
        saved = page.attempt(lambda: save_template(page))
        if saved is not None:
            return saved
    rows = [(h(row["name"]), h(row["kind"]), link("수정", f'/messages/templates/{row["id"]}',
             aria_label=f'{row["name"]} 수정')) for row in template_list(page.conn)]
    return page.content(
        "문구 관리", panel("저장 문구", table(("문구 이름", "기준 종류", "수정"), rows))
        + panel("새 문구", template_editor(page.fields or {}, "/messages/templates", "문구 저장")),
        back="/messages", status=page.error_status(),
    )


def template_delete_signature(page, row):
    return db.signed_review(page.conn, "messaging.remove_template",
                            [page.user["id"], page.session_token, dict(row)])


def template(page, template_id):
    row = get_template(page.conn, template_id)
    if page.fields is not None:
        saved = page.attempt(lambda: save_template(page, row))
        if saved is not None:
            return saved
    path = f"/messages/templates/{template_id}"
    body = template_editor(page.fields if page.fields is not None else dict(row), path, "문구 저장")
    if page.user["role"] == auth.ADMIN:
        body += form(
            f"{path}/delete", hidden("confirm", "1") + hidden("review_token", template_delete_signature(page, row))
            + button("문구 삭제", class_="danger"),
            data_confirm="저장 문구를 삭제하시겠습니까?", class_="footer-actions",
        )
    return page.content("문구 수정", panel(row["name"], body), back="/messages/templates", status=page.error_status())


def remove_template(page, template_id):
    signature = page.fields.get("review_token", "")
    if page.fields.get("confirm") != "1" or not REVIEW_TOKEN.fullmatch(signature):
        raise svc.RuleError("문구 삭제를 확인해 주세요.")
    try:
        row = get_template(page.conn, template_id)
    except svc.NotFound as exc:
        page.error = str(exc)
        return page.content("문구 삭제 확인", "", back="/messages/templates", status=HTTPStatus.CONFLICT)
    if not compare_digest(signature, template_delete_signature(page, row)):
        page.error = "저장 문구가 바뀌었습니다. 다시 검토해 주세요."
        return page.content("문구 삭제 확인", "", back=f"/messages/templates/{template_id}",
                            status=HTTPStatus.CONFLICT)
    page.conn.execute("DELETE FROM sms_template WHERE id = ?", (template_id,))
    page.record_write("sms_template", template_id, "deleted")
    return page.redirect("/messages/templates", "template-deleted")


def history(page):
    entry = page.query.get("entry", "")
    rows, detail = [], ""
    for row, people in svc.sms_outbox(page.conn):
        outbox_id = row["id"]
        if str(outbox_id) == entry or (not entry and not rows):
            records = [{
                "chukwon_no": person.get("chukwon_no", ""), "name": person.get("name", ""),
                "number": person.get("number", ""), "body": person.get("body", row["body"]),
                "byte_count": person.get("byte_count") or row["byte_count"],
            } for person in people]
            detail = panel(f"{outbox_id}번 수신자와 본문", preview_records(records))
        template_name = next((person["template_name"] for person in people if person.get("template_name")), "—")
        rows.append((
            h(outbox_id), h(row["created_at"][:19].replace("T", " ")), badge(row["status"]),
            h(row["source"] or "이전 보관 기록"), h(row["callback"] or "—"), h(template_name),
            h(row["kind"]), h(f'{row["byte_count"]}바이트' if row["byte_count"] else "미기록"),
            h(f"{len(people)}명"), link("상세 보기", url("/messages/history", entry=outbox_id),
                                     aria_label=f"{outbox_id}번 수신자와 본문 보기"),
        ))
    back = "/messages" if page.user["role"] != auth.VIEWER else "/"
    return page.content("문자 보관 기록", panel("로컬 보관함", table(
        ("번호", "보관 시간", "상태", "출처", "회신번호", "저장 문구", "종류", "최대 길이", "수신자", "내용"),
        rows, "보관된 문자가 없습니다.",
    )) + detail, back=back)
