"""K25 문자 발송 준비와 로컬 보관 기록."""

from dataclasses import asdict, dataclass, field as dataclass_field, replace
from datetime import date, timedelta
from hashlib import sha256
from hmac import compare_digest
from http import HTTPStatus
import json
import re
from secrets import token_hex

from .. import auth, birthday_lists, db, services as svc
from ..calendar_entries import date_range, event_expiries
from ..web import (
    badge, button, buttons, check, field, form, h, hidden, input_box, link,
    metrics, panel, select_box, table, textarea, url,
)
from . import birthday_greetings, message_image

SOURCES = {
    "household": ("축원", "household"),
    "search": ("전체신도검색", "search"),
    "modum": ("모듬", "modum"),
    "event": ("행사", "event"),
    "birthday": ("생일", "month"),
    "expiry": ("기간 만료", "days"),
}
CALENDAR_FILTERS = {"start_on": "달력 시작일", "end_on": "달력 종료일"}
SEARCH_FILTERS = {
    "q": "검색어", "field": "검색 기준", "kind": "신도 구분",
    "partial": "검색어 포함", "flags_review": "검토 필요",
    "address_status": "주소 조건", "search_order": "세대 정렬",
}
FILTER_LABELS = {**birthday_lists.LABELS, **CALENDAR_FILTERS, **SEARCH_FILTERS}
SEARCH_FLAGS = {"partial", "flags_review"}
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
BIRTHDAY_HOUSEHOLD_MOBILE = "birthday_household_mobile"
HOUSEHOLD_MOBILE_LABEL = "축원 휴대전화 대체"
HOUSEHOLD_MOBILE_NOTE = "휴대전화가 없는 가족에 축원 휴대전화 대체를 적용했습니다."


@dataclass(frozen=True)
class Recipient:
    key: int | str
    chukwon_no: str
    name: str
    number: str
    event: str
    day: str
    exclusions: tuple
    via_household_mobile: bool = False


@dataclass(frozen=True)
class Audience:
    source: str
    value: int
    label: str
    recipients: list
    filters: dict[str, str] = dataclass_field(default_factory=dict)
    birthday_household_mobile: bool = False


def phone_parts(value, pattern):
    if re.fullmatch(r"[0-9 -]+", value):
        match = pattern.fullmatch(re.sub(r"[ -]", "", value))
        if match:
            return "-".join(part for part in match.groups() if part)


def recipient(household, name, raw_number, day, event="", key=None, *, via_household_mobile=False):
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
        name or "이름 미등록", number or raw_number, event, day, tuple(reasons), via_household_mobile,
    )


def deduplicate_household_mobiles(people):
    claimed = {person.number for person in people if not person.via_household_mobile and not person.exclusions}
    recipients = []
    for person in people:
        if person.via_household_mobile:
            if person.number in claimed:
                person = replace(person, exclusions=("같은 번호의 수신자가 이미 선택 대상에 있습니다.",))
            else:
                claimed.add(person.number)
        recipients.append(person)
    return recipients


def audience_for(conn, source, value, filters=None, *, birthday_household_mobile=False):
    filters = filters or {}
    today = db.today()
    day = today.isoformat()
    title, _ = SOURCES[source]
    if source == "household":
        household = svc.get_household(conn, value)
        person = recipient(household, household["head_name"], household["mobile"], day)
        return Audience(source, value, f'{title} · {household["chukwon_no"]}', [person])

    if source == "search":
        rows = svc.search_households(
            conn, filters.get("q", ""), filters.get("field", "성명"), svc.flag(filters.get("partial")),
            filters.get("kind", ""), review_only=svc.flag(filters.get("flags_review")),
            address_status=filters.get("address_status", ""), sort=filters.get("search_order", ""),
        )
        people = [recipient(row, row["head_name"], row["mobile"], day) for row in rows]
        return Audience(source, value, f"{title} · 검색 결과", people, filters)

    households = {row["id"]: row for row in svc.search_households(conn)}
    if source == "birthday":
        dated = birthday_lists.dated_scope(filters)
        members = birthday_lists.find(conn, filters, month=value)
        if dated:
            label = f"{title} · 달력 목록"
        else:
            label = f"{title} · 생일관리 검색 결과" if filters else f"{title} · {value}월"
        people = []
        for member in members:
            household = households.get(member["household_id"])
            if household is None:
                continue
            mobile = member["mobile"]
            replacement = None
            if member["id"] == household["head_member_id"]:
                mobile = mobile or household["mobile"]
            elif birthday_household_mobile and not mobile.strip() and svc.sms_eligible(household):
                replacement = phone_parts(household["mobile"].strip(), MOBILE)
            birthday = member["birthday_date"]
            key = birthday_lists.occurrence_key(member, dated) if dated else member["id"]
            people.append(recipient(household, member["name"], replacement or mobile, birthday,
                                    key=key, via_household_mobile=bool(replacement)))
        if birthday_household_mobile:
            people = deduplicate_household_mobiles(people)
        return Audience(source, value, label, people, filters, birthday_household_mobile)

    if source == "expiry":
        dated = "start_on" in filters
        start = filters["start_on"] if dated else day
        end = filters["end_on"] if dated else (today + timedelta(days=value)).isoformat()
        people = []
        for row in event_expiries(conn, start, end):
            household = households.get(row["household_id"])
            if household is None:
                continue
            people.append(recipient(
                household, household["head_name"], household["mobile"], row["expiry"],
                row["event_name"], key=row["id"],
            ))
        return Audience(source, value, f"{title} · {start} ~ {end}", people, filters)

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


def source_filters(source, params):
    if source == "birthday":
        return birthday_lists.search_scope(params)
    if source == "expiry" and any(key in params for key in CALENDAR_FILTERS):
        first, last = date_range(params.get("start_on"), params.get("end_on"))
        return {"start_on": first.isoformat(), "end_on": last.isoformat()}
    keys = SEARCH_FILTERS if source == "search" else ()
    return {key: params[key] for key in keys if params.get(key)
            and (key not in SEARCH_FLAGS or svc.flag(params[key]))}


def source_value(source, params, filters):
    title, key = SOURCES[source]
    value = params.get(key, "")
    if "start_on" in filters:
        first, last = date.fromisoformat(filters["start_on"]), date.fromisoformat(filters["end_on"])
        return first.month if source == "birthday" else (last - first).days
    if source == "search":
        return svc.number(value, "검색 결과", 1, 1)
    if source == "birthday":
        return svc.number(value, "생일 월", 1, 12)
    if source == "expiry":
        return svc.number(value, "만료까지 남은 일수", 0, 365)
    return svc.record_id(value, title)


def source_panel(page, source, value):
    title, key = SOURCES[source]
    if source == "search":
        return panel("수신자 출처", link("축원 검색에서 대상 선택", "/chukwon", class_="button quiet"))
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


def audience_fields(audience, batch, preset=None):
    return (hidden("source", audience.source) + hidden(SOURCES[audience.source][1], audience.value)
            + hidden("batch", batch) + "".join(hidden(key, value) for key, value in audience.filters.items())
            + (hidden(BIRTHDAY_HOUSEHOLD_MOBILE, "1") if audience.birthday_household_mobile else "")
            + (hidden("birthday_preset", preset) if preset else ""))


def audience_url(audience, batch, reuse, preset, *, birthday_household_mobile):
    if reuse:
        query = {"reuse": reuse}
    elif preset:
        query = {"birthday_preset": preset, "year": audience.filters.get("year")}
    else:
        query = {"source": audience.source, SOURCES[audience.source][1]: audience.value, **audience.filters}
    return url("/messages", **query, batch=batch,
               birthday_household_mobile="1" if birthday_household_mobile else "")


def batch_navigation(audience, batch, total, reuse=None, preset=None):
    if total <= 1:
        return ""
    adjacent = []
    for number, label in ((batch - 1, "이전 묶음"), (batch + 1, "다음 묶음")):
        if 1 <= number <= total:
            if audience.source == "search" and not reuse:
                adjacent.append(form("/messages", audience_fields(audience, number) + hidden("stage", "handoff")
                                     + button(label, class_="quiet")))
            else:
                page_url = audience_url(audience, number, reuse, preset,
                                        birthday_household_mobile=audience.birthday_household_mobile)
                adjacent.append(link(label, page_url, class_="button quiet"))
    return f'<p class="hint">대상 묶음 {batch} / {total} · 묶음마다 검토하고 보관합니다.</p>{buttons(*adjacent)}'


def recipient_number(number, via_household_mobile=False):
    return h(number) + (" " + badge(HOUSEHOLD_MOBILE_LABEL) if via_household_mobile else "")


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
        rows.append((mark, h(person.chukwon_no), h(person.name),
                     recipient_number(person.number or "—", person.via_household_mobile),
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


def image_fields(image):
    if not image:
        return ""
    return hidden("image_name", image.name) + hidden("image_payload", image.encoded())


def draft_fields(page, draft, image):
    choices = [("", "직접 작성"), *((row["id"], row["name"]) for row in template_list(page.conn))]
    return (
        field("회신번호", input_box, "callback", draft.get("callback", ""),
              type="tel", required=True, maxlength=30, autofocus=True)
        + field("저장 문구", select_box, "template_id", choices, draft.get("template_id", ""))
        + field("문자 본문", textarea, "body", draft.get("body", ""), wide=True, rows=4, maxlength=2000,
                hint="직접 작성할 때 입력하세요. 저장 문구를 고르면 해당 문구를 사용합니다. "
                     "사용할 수 있는 값은 {이름}, {행사}, {날짜}입니다.")
        + field("MMS 이미지", input_box, "image_file", type="file", accept="image/png,image/jpeg",
                hint="PNG 또는 JPEG · 최대 512KB")
        + (image_fields(image) + check("remove_image", f"{image.name} 첨부 해제") if image else "")
    )


def draft_panel(page, audience, people, batch, total, draft, selected, image, reuse):
    preset = draft.get("birthday_preset") if audience.source == "birthday" else None
    scope = audience_filter_summary(audience) + batch_navigation(audience, batch, total, reuse, preset)
    if audience.source == "birthday":
        opt_in = audience.birthday_household_mobile
        option = "축원 휴대전화 대체 해제" if opt_in else "휴대전화 없는 가족에 축원 휴대전화 사용"
        scope += buttons(link(option, audience_url(audience, batch, reuse, preset,
                                                   birthday_household_mobile=not opt_in), class_="button secondary"))
        if opt_in:
            scope += f'<p class="hint">{h(HOUSEHOLD_MOBILE_NOTE)}</p>'
    if reuse:
        scope += '<p class="hint">보관 당시의 수신자 중 현재 이름·번호와 수신 동의가 일치하는 대상을 선택했습니다.</p>'
    if not any(not person.exclusions for person in people):
        return panel(audience.label, scope + recipient_table(people, selected))
    return panel(audience.label, scope + form(
        "/messages", audience_fields(audience, batch, preset)
        + hidden("stage", "review") + recipient_table(people, selected)
        + '<div class="form-grid footer-actions">' + draft_fields(page, draft, image)
        + buttons(button("수신자와 본문 검토", class_="primary")) + "</div>",
        enctype="multipart/form-data",
    ))


def selection_identity(person):
    identity = [person.key, person.chukwon_no, person.name, person.number]
    if person.via_household_mobile:
        identity.append(BIRTHDAY_HOUSEHOLD_MOBILE)
    return identity


def selected_keys(audience, values):
    if audience.source == "birthday" and birthday_lists.dated_scope(audience.filters):
        if any(not re.fullmatch(r"[0-9]{1,18}:[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in values):
            raise svc.RuleError("수신자를 확인해 주세요.")
        return set(values)
    return set(svc.selected_ids(values, "수신자"))


def prepare(page, audience, people, draft, selected, image=None):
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
    selection = []
    for person in allowed.values():
        if person.key not in selected:
            continue
        selection.append(selection_identity(person))
        rendered = merge_body(body, {"이름": person.name, "행사": person.event or SOURCES[audience.source][0],
                                     "날짜": person.day})
        count, _ = measure(rendered)
        records.append({"name": person.name, "number": person.number, "chukwon_no": person.chukwon_no,
                        "event": person.event, "date": person.day, "body": rendered, "byte_count": count})
        if person.via_household_mobile:
            records[-1]["via_household_mobile"] = True
    count = max(row["byte_count"] for row in records)
    return {
        "callback": callback, "body": body, "records": records, "byte_count": count,
        "kind": "MMS" if image or count > 90 else "SMS",
        "template": dict(template_row) if template_row else None,
        "selection": selection,
        "image": image.review_details() if image else None,
    }


def review_signature(page, audience, people, batch, selected, prepared, nonce):
    snapshot = [asdict(person) for person in people]
    if not audience.birthday_household_mobile:
        for row in snapshot:
            del row["via_household_mobile"]
    revision = [
        page.user["id"], page.session_token, nonce, audience.source, audience.value, audience.label,
        batch, sorted(selected), snapshot, prepared,
    ]
    if audience.filters or audience.source == "birthday":
        revision.append(audience.filters)
    if audience.birthday_household_mobile:
        revision.append(BIRTHDAY_HOUSEHOLD_MOBILE)
    return db.signed_review(page.conn, "messaging.compose", revision)


def carry_draft(audience, batch, draft, selected):
    preset = draft.get("birthday_preset") if audience.source == "birthday" else None
    return (audience_fields(audience, batch, preset)
            + "".join(hidden(key, draft.get(key, "")) for key in ("callback", "body", "template_id"))
            + "".join(hidden("household_ids", value) for value in sorted(selected)))


def message_text(value):
    return h(value).replace("\n", "<br>")


def preview_records(records):
    return table(("축원번호", "수신자", "휴대전화", "본문", "바이트"), [
        (h(row["chukwon_no"]), h(row["name"]), recipient_number(row["number"], row.get("via_household_mobile")),
         message_text(row["body"]), h(f'{row["byte_count"]}바이트' if row["byte_count"] else "미기록"))
        for row in records
    ])


def audience_filter_summary(audience):
    if not audience.filters:
        return ""
    choices = {"address_status": svc.SEARCH_ADDRESS, "search_order": svc.SEARCH_ORDER}
    values = []
    for key, value in audience.filters.items():
        if key in SEARCH_FLAGS:
            value = "예"
        elif key in choices:
            value = choices[key][value]
        else:
            value = birthday_lists.display_filter(key, value)
        values.append(f"{FILTER_LABELS[key]} {value}")
    summary = " · ".join(values)
    return f'<p class="hint">{h(summary)}</p>'


def review_panel(audience, people, batch, draft, selected, prepared, nonce, signature, image):
    excluded = [(h(person.name), h(" · ".join(person.exclusions))) for person in people if person.exclusions]
    omitted = sum(not person.exclusions and person.key not in selected for person in people)
    info = (("선택", f"{len(selected)}명"), ("선택 해제", f"{omitted}명"),
            ("회신번호", prepared["callback"]),
            ("문자 종류 및 최대 길이", f'{prepared["kind"]} · {prepared["byte_count"]}바이트'))
    source_label = f'<p class="record-line">출처 <strong>{h(audience.label)}</strong></p>'
    if audience.birthday_household_mobile:
        source_label += f'<p class="hint">{h(HOUSEHOLD_MOBILE_NOTE)}</p>'
    draft_data = carry_draft(audience, batch, draft, selected) + image_fields(image)
    image_preview = ""
    if image:
        image_preview = panel(
            "MMS 이미지 미리보기",
            f'<p>{h(image.name)} · {len(image.data):,}바이트</p>'
            f'<img src="data:{image.mime};base64,{image.encoded()}" alt="{h(image.name)}" width="240">',
        )
    return (
        panel("수신자 검토", source_label + audience_filter_summary(audience) + metrics(info)
              + preview_records(prepared["records"]))
        + image_preview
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


def archive_context(conn, outbox_id):
    return conn.execute("""
        SELECT scope_json, image_name FROM sms_archive_context WHERE outbox_id = ?
    """, (outbox_id,)).fetchone()


def archive(page, audience, batch, prepared, signature, image):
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
    scope = {
        "source": audience.source, "value": audience.value, "filters": audience.filters,
        "batch": batch, "selected": prepared["selection"],
    }
    if audience.birthday_household_mobile:
        scope[BIRTHDAY_HOUSEHOLD_MOBILE] = True
    page.conn.execute("""
        INSERT INTO sms_archive_context (outbox_id, scope_json, image_name, image_mime, image_data)
        VALUES (?, ?, ?, ?, ?)
    """, (outbox_id, json.dumps(scope, ensure_ascii=False), image.name if image else "",
          image.mime if image else "", image.data if image else None))
    audited_fields = ("image",) if image else ()
    related = {"source_type": audience.source, "recipient_count": len(records), "kind": prepared["kind"],
               "template_id": template_row["id"] if template_row else None,
               "byte_count": prepared["byte_count"], "review_digest": review_digest}
    if audience.birthday_household_mobile:
        related["household_mobile_count"] = sum(bool(row.get("via_household_mobile")) for row in records)
    page.record_write(
        "sms_outbox", outbox_id, "body", "recipients_json", "kind", "status", "source", "callback",
        "template_id", "byte_count", *audited_fields,
        related=related,
    )
    return page.redirect("/messages/history", "message-archived", entry=outbox_id)


def compose(page):
    draft = page.fields if page.fields is not None else page.query
    birthday_household_mobile = draft.get(BIRTHDAY_HOUSEHOLD_MOBILE) == "1"
    reuse = None
    previous = None
    if page.fields is None and draft.get("reuse"):
        reuse = svc.record_id(draft["reuse"], "문자 보관 기록")
        context = archive_context(page.conn, reuse)
        if not context:
            raise svc.NotFound("다시 선택할 수신자 기록이 없습니다.")
        previous = json.loads(context["scope_json"])
        source = previous["source"]
        draft = {"source": source, SOURCES[source][1]: str(previous["value"]),
                 "batch": draft.get("batch"), **previous["filters"]}
    elif page.fields is None and draft.get("birthday_preset"):
        preset_id = svc.record_id(draft["birthday_preset"], "반복 인사 조건")
        preset_scope = birthday_greetings.message_scope(page.conn, preset_id, draft.get("year"))
        draft = {**preset_scope, "batch": draft.get("batch")}
    source = draft.get("source") or ("household" if draft.get("household") else "")
    svc.choice(source, "수신자 출처", ("", *SOURCES))
    if page.fields is not None and not source:
        raise svc.RuleError("수신자 출처를 선택해 주세요.")

    body = '<p class="hint">문자는 로컬 보관함에만 기록됩니다.</p>' + source_navigation(source)
    actions = link("문구 관리", "/messages/templates", class_="button quiet") + link(
        "보관 기록", "/messages/history", class_="button quiet")
    if not source:
        return page.content("문자 발송 준비", body, actions=actions)

    handoff = source == "search" and draft.get("stage") == "handoff"
    reading = page.fields is None or handoff
    archive_requested = page.fields is not None and draft.get("stage") == "archive"
    nonce, signature = draft.get("review_id", ""), draft.get("review_token", "")
    confirming = (archive_requested and re.fullmatch(r"[0-9a-f]{32}", nonce)
                  and REVIEW_TOKEN.fullmatch(signature))
    try:
        filters = source_filters(source, draft)
        value = None
        if page.fields is not None or draft.get(SOURCES[source][1], "") != "" or "start_on" in filters:
            value = source_value(source, draft, filters)
        if reading:
            body += source_panel(page, source, value)
        if value is None:
            return page.content("문자 발송 준비", body, actions=actions)
        audience = audience_for(page.conn, source, value, filters,
                                birthday_household_mobile=birthday_household_mobile)
    except (svc.NotFound, svc.RuleError):
        if not confirming:
            raise
        page.error = ARCHIVE_REVIEW_CHANGED
        return page.content("문자 발송 준비", body + source_panel(page, source, None),
                            actions=actions, status=HTTPStatus.CONFLICT)

    total = max(1, (len(audience.recipients) + BATCH_SIZE - 1) // BATCH_SIZE)
    default_batch = min(previous["batch"], total) if previous else 1
    raw_batch = draft.get("batch")
    batch = svc.number(str(default_batch) if raw_batch is None else raw_batch, "대상 묶음", 1, 999_999_999)
    start = (batch - 1) * BATCH_SIZE
    people = audience.recipients[start:start + BATCH_SIZE]
    selected = None
    if previous:
        identities = {tuple(identity) for identity in previous["selected"]}
        selected = {
            person.key for person in people if not person.exclusions and tuple(selection_identity(person)) in identities
        }
    image = None
    conflict = False
    if not reading:
        try:
            stage = svc.choice(draft.get("stage"), "문자 작업", ("review", "edit", "archive"))
            selected = selected_keys(audience, draft.get("household_ids", ()))
            if archive_requested and not confirming:
                raise svc.RuleError(ARCHIVE_REVIEW_CHANGED)
            image = message_image.read(draft)
            if stage in ("review", "archive"):
                prepared = prepare(page, audience, people, draft, selected, image)
                if stage == "review":
                    nonce = token_hex(16)
                    signature = review_signature(page, audience, people, batch, selected, prepared, nonce)
                    body = review_panel(audience, people, batch, draft, selected, prepared, nonce, signature, image)
                    return page.content("문자 보관 검토", body, actions=actions)
                expected = review_signature(page, audience, people, batch, selected, prepared, nonce)
                if not compare_digest(signature, expected):
                    raise svc.RuleError(ARCHIVE_REVIEW_CHANGED)
        except svc.RuleError as exc:
            conflict = bool(confirming)
            page.error = ARCHIVE_REVIEW_CHANGED if conflict else str(exc)
        else:
            if archive_requested:
                return archive(page, audience, batch, prepared, signature, image)

    if batch > total:
        if not conflict:
            raise svc.RuleError("대상 묶음이 바뀌었습니다. 출처에서 대상을 다시 불러와 주세요.")
        body += source_panel(page, source, value)
    else:
        body += draft_panel(page, audience, people, batch, total, draft, selected, image, reuse)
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


def archive_image(page, entry):
    outbox_id = svc.record_id(entry, "문자 보관 기록")
    row = page.conn.execute("""
        SELECT image_mime, image_data FROM sms_archive_context WHERE outbox_id = ? AND image_data IS NOT NULL
    """, (outbox_id,)).fetchone()
    if row is None:
        raise svc.NotFound("첨부 이미지가 없습니다.")
    suffix = "png" if row["image_mime"] == "image/png" else "jpg"
    page.attachment = (f"message-{outbox_id}.{suffix}", row["image_mime"])
    return HTTPStatus.OK, row["image_data"]


def history(page):
    entry = page.query.get("entry", "")
    if page.query.get("image") == "download":
        return archive_image(page, entry)
    rows, detail = [], ""
    for row, people in svc.sms_outbox(page.conn):
        outbox_id = row["id"]
        if str(outbox_id) == entry or (not entry and not rows):
            records = [{
                "chukwon_no": person.get("chukwon_no", ""), "name": person.get("name", ""),
                "number": person.get("number", ""), "body": person.get("body", row["body"]),
                "byte_count": person.get("byte_count") or row["byte_count"],
                "via_household_mobile": person.get("via_household_mobile", False),
            } for person in people]
            context = archive_context(page.conn, outbox_id)
            actions = []
            if context and context["image_name"]:
                actions.append(link(f'{context["image_name"]} 저장',
                                    url("/messages/history", entry=outbox_id, image="download"),
                                    class_="button quiet"))
            if context and page.user["role"] != auth.VIEWER:
                actions.append(link("이 수신자 선택 다시 사용", url("/messages", reuse=outbox_id),
                                    class_="button quiet"))
            scope = json.loads(context["scope_json"]) if context else {}
            policy_note = (f'<p class="hint">{h(HOUSEHOLD_MOBILE_NOTE)}</p>'
                           if scope.get(BIRTHDAY_HOUSEHOLD_MOBILE) else "")
            detail = panel(f"{outbox_id}번 수신자와 본문", policy_note + preview_records(records),
                           action=buttons(*actions) if actions else "")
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
