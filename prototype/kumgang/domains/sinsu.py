"""K11 staff-authored reading records and their print previews."""

import hmac
import json
import re
import secrets
from datetime import date

from .. import auth, db
from .. import services as svc
from ..web import (button, buttons, field, form, h, hidden, input_box, link, panel,
                   select_box, table, textarea, url)


ANNUAL, LIFETIME = KINDS = ("년신수", "평생신수")
CALENDARS = {"양": "양력", "음": "음력"}
BIRTH_PARTS = ("birth_y", "birth_m", "birth_d")
SOURCE_FIELDS = ("reading_identity", "household_id", "name", "calendar", *BIRTH_PARTS, "birth_hour")
AUDIT_VALUES = ("kind", "reading_year")
ENTRY_FIELDS = ("kind", "reading_year", "gender", "leap_month", *BIRTH_PARTS, "birth_hour", "text")
TEXT_LIMIT = 2000
REFERENCE_VERSION = 1
ZODIAC = ("쥐", "소", "호랑이", "토끼", "용", "뱀", "말", "양", "원숭이", "닭", "개", "돼지")
SAMJAE_START = {
    "뱀": "돼지", "닭": "돼지", "소": "돼지",
    "원숭이": "호랑이", "쥐": "호랑이", "용": "호랑이",
    "돼지": "뱀", "토끼": "뱀", "양": "뱀",
    "호랑이": "원숭이", "말": "원숭이", "개": "원숭이",
}
SAMJAE_PHASES = ("들삼재", "누울삼재", "날삼재")


def get_reading(conn, reading_id, *, required=True):
    row = conn.execute("SELECT * FROM sinsu_reading WHERE id = ?", (reading_id,)).fetchone()
    if row is None and required:
        raise svc.NotFound("신수 자료를 찾을 수 없습니다.")
    return row


def reading_result(row):
    try:
        result = json.loads(row["result_json"])
    except (ValueError, TypeError):
        return {}
    return result if isinstance(result, dict) else {"text": result}


def reading_text(result):
    text = result.get("text")
    return text if isinstance(text, str) else ""


def reading_revision(row):
    return f'{row["id"]}:{row["revision"]}'


def source_signature(page, source):
    return db.signed_review(page.conn, "sinsu.source", [source[field] for field in SOURCE_FIELDS])


def submission_signature(page, member_id, nonce, review):
    values = [page.user["id"], member_id, nonce]
    if review is None:
        # Schema 8 forms may still retry a committed submission.
        return db.signed_review(page.conn, "sinsu.new", values)
    return db.signed_review(page.conn, "sinsu.new.reviewed", [*values, review])


def submission_key(page, source):
    nonce = secrets.token_hex(16)
    review = source_signature(page, source)
    return ".".join((nonce, review, submission_signature(page, source["id"], nonce, review)))


def submitted_key(page, member_id):
    key = page.fields.get("submission_key", "")
    match = re.fullmatch(r"([0-9a-f]{32})\.(?:([0-9a-f]{64})\.)?([0-9a-f]{64})", key)
    if match:
        nonce, review, signature = match.groups()
        if hmac.compare_digest(signature, submission_signature(page, member_id, nonce, review)):
            return nonce, review
    return None, None


def year_reference(values):
    calendar = values["calendar"]
    try:
        svc.choice(calendar, "음양", CALENDARS)
        birth_year = svc.number(values.get("birth_y"), "생년", 1900, 2100)
        reading_year = svc.number(values.get("reading_year"), "조회 연도", birth_year, 2100)
        leap_month = svc.number(values.get("leap_month"), "윤달", 0, 1, optional=True)
        _, month, day = svc.birth_parts(values)
    except svc.RuleError:
        return None
    if (calendar == "양" and leap_month) or (calendar == "음" and day == 31):
        return None
    zodiac = ZODIAC[(birth_year - 4) % 12]
    phase = (reading_year - 4 - ZODIAC.index(SAMJAE_START[zodiac])) % 12
    solar_age = solar_age_as_of = None
    if calendar == "양" and month is not None and day is not None:
        as_of = date(reading_year, 1, 1)
        if date(birth_year, month, day) <= as_of:
            solar_age = reading_year - birth_year - ((month, day) > (as_of.month, as_of.day))
            solar_age_as_of = as_of.isoformat()
    return dict(version=REFERENCE_VERSION, birth_year=birth_year, reading_year=reading_year, zodiac=zodiac,
                counting_age=reading_year - birth_year + 1, samjae=SAMJAE_PHASES[phase] if phase < 3 else None,
                solar_age=solar_age, solar_age_as_of=solar_age_as_of)


def saved_reference(row, result):
    reference = result.get("year_reference")
    if not isinstance(reference, dict) or reference.get("version") != REFERENCE_VERSION:
        return None
    # Validate the saved v1 snapshot against its recorded inputs before displaying it.
    expected = year_reference(dict(row))
    if reference == expected and all(type(reference[key]) is type(value) for key, value in expected.items()):
        return reference
    return None


def reference_section(reference):
    if reference is None:
        return ""
    details = (f'띠 · {h(reference["zodiac"])}띠 / 세는나이 · {h(reference["counting_age"])}세 / '
               f'삼재 · {h(reference.get("samjae") or "해당 없음")}')
    solar_age = reference.get("solar_age")
    age = (f'<p>만 나이 · {h(solar_age)}세 (양력 {h(reference["solar_age_as_of"])} 기준)</p>'
           if solar_age is not None else "")
    return ('<section class="wide"><h3>전통 연도 참고</h3>'
            f'<p>기록된 생년 {h(reference["birth_year"])}년 · 조회 연도 {h(reference["reading_year"])}년</p>'
            f'<p>{details}</p>{age}'
            '<p>띠와 삼재는 연도만으로 분류하므로 음력 설이나 입춘 기준의 출생 경계는 판단할 수 없습니다. '
            '민속 분류이며 운세를 예측하지 않습니다.</p></section>')


def scope_label(row):
    return f'{row["reading_year"]}년 {ANNUAL}' if row["kind"] == ANNUAL else LIFETIME


def index(page):
    records = page.conn.execute("SELECT id, name, kind, reading_year FROM sinsu_reading ORDER BY updated_at DESC, id DESC")
    rows = []
    for row in records:
        path = f'/sinsu/{row["id"]}'
        rows.append((link(row["name"], path), h(scope_label(row)),
                     link("인쇄 미리보기", path + "/print", class_="button quiet")))
    actions = ""
    if page.user["role"] in auth.ROLE_POLICY[("sinsu.editor", "POST")]:
        actions = link("축원에서 신수 입력", "/chukwon", class_="button primary")
    return page.content("신수보기", panel("저장된 신수", table(("성명", "범위", "출력"), rows,
                        "저장된 신수 자료가 없습니다.")), actions=actions)


def validated_values(fields, source, prior):
    calendar = source["calendar"]
    leap_month = svc.number(fields.get("leap_month", "0" if calendar == "양" else ""), "윤달", 0, 1)
    if leap_month and calendar != "음":
        raise svc.RuleError("윤달은 음력 날짜에만 선택할 수 있습니다.")
    birth = {key: source[key] if source[key] is not None else fields.get(key) for key in BIRTH_PARTS}
    year = svc.number(birth["birth_y"], "생년", 1900, 2100)
    if prior is None or any(source[key] is None and birth[key] not in (None, "") for key in BIRTH_PARTS):
        _, month, day = svc.birth_parts({**birth, "calendar": calendar})
    else:
        # Existing snapshots may predate current date validation.
        month, day = source["birth_m"], source["birth_d"]
    text = svc.clean(fields.get("text"), "신수 내용", required=True, limit=TEXT_LIMIT)
    values = dict(
        household_id=source["household_id"], member_id=prior["member_id"] if prior is not None else source["id"],
        name=source["name"], gender=svc.choice(fields.get("gender", ""), "성별", ("", "남", "여")),
        calendar=calendar, leap_month=leap_month, birth_y=year, birth_m=month, birth_d=day,
        birth_hour=source["birth_hour"] or svc.clean(fields.get("birth_hour"), "생시", limit=40),
        kind=svc.choice(fields.get("kind"), "신수 범위", KINDS),
        reading_year=svc.number(fields.get("reading_year"), "조회 연도", 1900, 2100),
        updated_at=db.now().isoformat(),
    )
    values["result_json"] = json.dumps({"text": text.replace("\r\n", "\n").replace("\r", "\n"),
                                        "year_reference": year_reference(values)}, ensure_ascii=False)
    return values


def audit_links(row):
    return {label: row[column] for label, column in (("household", "household_id"), ("member", "member_id"))
            if row[column] is not None}


def save_reading(page, prior, values, *, submission=None):
    if prior is None:
        # Keep deleted reading links from resolving to newly created records.
        reading_id = page.conn.execute("""
            INSERT INTO sinsu_reading (id, household_id, member_id, name, gender, calendar, leap_month,
                birth_y, birth_m, birth_d, birth_hour, kind, reading_year, result_json, created_at, updated_at)
            VALUES (MAX(COALESCE((SELECT MAX(id) FROM sinsu_reading), 0),
                        COALESCE((SELECT MAX(entity_id) FROM audit_log WHERE entity = 'sinsu_reading'), 0)) + 1,
                :household_id, :member_id, :name, :gender, :calendar, :leap_month, :birth_y, :birth_m, :birth_d,
                :birth_hour, :kind, :reading_year, :result_json, :updated_at, :updated_at)
        """, values).lastrowid
        page.conn.execute("INSERT INTO sinsu_submission (nonce, request_digest, reading_id) VALUES (?, ?, ?)",
                          (*submission, reading_id))
    else:
        reading_id = prior["id"]
        page.conn.execute("""
            UPDATE sinsu_reading SET gender = :gender, leap_month = :leap_month, birth_y = :birth_y,
                birth_m = :birth_m, birth_d = :birth_d, birth_hour = :birth_hour, kind = :kind,
                reading_year = :reading_year, result_json = :result_json, updated_at = :updated_at,
                revision = revision + 1
            WHERE id = :id
        """, {**values, "id": reading_id})
    saved = get_reading(page.conn, reading_id)
    page.record_update("sinsu_reading", reading_id, {} if prior is None else prior, saved, AUDIT_VALUES,
                       related=audit_links(saved))
    return page.redirect(f"/sinsu/{reading_id}", "sinsu-saved")


def editor_controls(source, values, can_edit):
    controls = (
        field("조회 연도", input_box, "reading_year", values["reading_year"], type="number", min=1900, max=2100,
              required=True, readonly=not can_edit, autofocus=can_edit, hint="전통 연도 참고는 저장할 때 갱신됩니다.")
        + field("신수 범위", select_box, "kind", KINDS, values["kind"], disabled=not can_edit)
        + field("성명", input_box, "name", source["name"], readonly=True)
        + field("음양", input_box, "calendar", CALENDARS.get(source["calendar"], "확인 필요"), readonly=True)
    )
    for key, label, minimum, maximum in (("birth_y", "생년", 1900, 2100), ("birth_m", "생월", 1, 12),
                                         ("birth_d", "생일", 1, 30 if source["calendar"] == "음" else 31)):
        stored = source[key] is not None
        controls += field(label, input_box, key, source[key] if stored else values.get(key), type="number",
                          min=minimum, max=maximum, readonly=stored or not can_edit,
                          required=can_edit and key == "birth_y", hint="" if stored else "미입력")
    controls += field("생시", input_box, "birth_hour", source["birth_hour"] or values.get("birth_hour"),
                      maxlength=40, readonly=bool(source["birth_hour"]) or not can_edit,
                      hint="" if source["birth_hour"] else "미입력")
    controls += field("성별", select_box, "gender", (("", "미입력"), "남", "여"), values["gender"],
                      disabled=not can_edit)
    if source["calendar"] == "음":
        controls += field("윤달", select_box, "leap_month", (("", "확인 필요"), (0, "평달"), (1, "윤달")),
                          values["leap_month"], required=True, disabled=not can_edit)
    return controls + field("신수 내용", textarea, "text", values["text"], rows=6, maxlength=TEXT_LIMIT,
                            wide=True, required=True, readonly=not can_edit,
                            hint="담당자가 작성한 내용을 입력해 주세요." if can_edit else "")


def render_editor(page, path, source, values, *, prior=None, key="", comparison="", status=None):
    role = page.user["role"]
    can_edit = role in auth.ROLE_POLICY[("sinsu.editor", "POST")]
    if prior is not None and (page.fields is None or page.path.endswith("/delete")):
        reference = saved_reference(prior, reading_result(prior))
    else:
        reference = year_reference({**values, "calendar": source["calendar"], **{
            key: source[key] if source[key] is not None else values.get(key) for key in BIRTH_PARTS
        }})
    controls = editor_controls(source, values, can_edit) + reference_section(reference)
    revision = hidden("revision", reading_revision(prior)) if prior is not None else ""
    if can_edit:
        protection = revision if prior is not None else hidden("submission_key", key)
        submit = "비교 후 다시 저장" if comparison else "저장"
        body = form(path, protection + controls + buttons(button(submit, class_="primary")), class_="form-grid")
    else:
        body = f'<div class="form-grid">{controls}</div>'
    actions = ""
    if prior is not None:
        actions = link("인쇄 미리보기", path + "/print", class_="button secondary")
        if not comparison and role in auth.ROLE_POLICY[("sinsu.remove", "POST")]:
            body += form(path + "/delete", revision + hidden("confirm", "1") + button("신수 삭제", class_="danger"),
                         class_="footer-actions", data_confirm="이 신수 자료를 삭제하시겠습니까?")
    related = ""
    if source["household_id"] is not None:
        related = link("가족사항 보기", f'/chukwon/{source["household_id"]}#family', class_="button quiet")
    title = "신수 입력" if prior is None else "신수 기록"
    return page.content(title, comparison + panel("신수 자료", body, action=related),
                        back="/sinsu", actions=actions, status=status or page.error_status())


def record_values(row):
    return {**dict(row), "text": reading_text(reading_result(row))}


def draft_comparison(fields, current):
    current_values = record_values(current) if current is not None else {}
    rows = []
    labels = (("name", "성명"), ("calendar", "음양"), ("birth_y", "생년"), ("birth_m", "생월"),
              ("birth_d", "생일"), ("birth_hour", "생시"), ("gender", "성별"), ("leap_month", "윤달"),
              ("kind", "신수 범위"), ("reading_year", "조회 연도"))
    for key, label in labels:
        saved, submitted = current_values.get(key), fields.get(key)
        if key == "calendar":
            saved = CALENDARS.get(saved, saved)
        if key == "leap_month":
            names = {"0": "평달", "1": "윤달"}
            saved, submitted = (names.get(str(value), value) for value in (saved, submitted))
        rows.append((h(label), h(saved), h(submitted)))
    rows.append(("신수 내용", textarea("current_text", current_values.get("text"), rows=6, readonly=True,
                                       aria_label="현재 신수 내용") if current is not None else "",
                 textarea("submitted_text", fields.get("text"), rows=6, readonly=True, aria_label="제출한 초안 내용")))
    if current is None:
        return panel("제출한 초안", table(("항목", "제출한 초안"), [(label, draft) for label, _, draft in rows]))
    return panel("기록과 초안 비교", table(("항목", "현재 기록", "제출한 초안"), rows))


def new_draft_conflict(page, message, *, current=None, fresh_path=None):
    page.error = message
    action = (link("새 신수 양식 열기", fresh_path, class_="button secondary") if fresh_path else
              link("축원에서 대상 선택", "/chukwon", class_="button secondary"))
    return page.content("신수 입력", draft_comparison(page.fields, current), back="/sinsu", status=409,
                        actions=action)


def new_reading(page):
    member = page.query.get("member")
    if not member:
        if page.fields is not None:
            raise svc.RuleError("축원에서 대상 가족을 선택해 주세요.")
        return page.content("신수 입력", panel("대상 가족 선택", link("축원에서 대상 선택", "/chukwon",
                            class_="button primary")), back="/sinsu")
    member_id = svc.record_id(member, "대상 가족")
    path = url("/sinsu/new", member=member_id)
    values = dict(kind=ANNUAL, reading_year=db.today().year, gender="", leap_month="", text="")
    if page.fields is None:
        source = page.conn.execute("SELECT * FROM member WHERE id = ?", (member_id,)).fetchone()
        if source is None:
            raise svc.NotFound("대상 가족을 찾을 수 없습니다.")
        can_edit = page.user["role"] in auth.ROLE_POLICY[("sinsu.editor", "POST")]
        return render_editor(page, path, source, values, key=submission_key(page, source) if can_edit else "")

    nonce, review = submitted_key(page, member_id)
    expired = "신수 입력 양식을 다시 열어 대상 가족과 제출한 초안을 확인해 주세요."
    if nonce is None:
        return new_draft_conflict(page, expired)

    # The POST write transaction covers the receipt lookup, live source check, and both inserts.
    digest = db.signed_review(page.conn, "sinsu.submission", [nonce, [page.fields.get(k) for k in ENTRY_FIELDS]])
    receipt = page.conn.execute("SELECT * FROM sinsu_submission WHERE nonce = ?", (nonce,)).fetchone()
    if receipt is not None:
        current = get_reading(page.conn, receipt["reading_id"], required=False)
        if current is not None and hmac.compare_digest(receipt["request_digest"], digest):
            return page.replay_redirect(f'/sinsu/{current["id"]}', "sinsu-saved")

    source = page.conn.execute("SELECT * FROM member WHERE id = ?", (member_id,)).fetchone()
    reviewed_source = source is not None and review is not None and hmac.compare_digest(
        review, source_signature(page, source))
    if receipt is not None:
        message = ("이 양식으로 저장한 신수 기록이 이미 있습니다. 별도 기록은 새 양식을 열어 저장해 주세요."
                   if current is not None else "이 양식으로 저장한 신수 기록이 이미 삭제되었습니다.")
        return new_draft_conflict(page, message, current=current, fresh_path=path if reviewed_source else None)
    if review is None:
        return new_draft_conflict(page, expired)
    if not reviewed_source:
        return new_draft_conflict(page, "대상 가족이 삭제되었거나 가족 정보가 변경되었습니다. 제출한 초안을 확인해 주세요.")

    saved = page.attempt(lambda: validated_values(page.fields, source, None))
    if saved is not None:
        return save_reading(page, None, saved, submission=(nonce, digest))
    return render_editor(page, path, source, {**values, **page.fields}, key=page.fields["submission_key"])


def editor(page, reading_id=None):
    if reading_id is None:
        return new_reading(page)
    path = f"/sinsu/{reading_id}"
    if page.fields is None:
        prior = get_reading(page.conn, reading_id)
        return render_editor(page, path, prior, record_values(prior), prior=prior)

    prior = get_reading(page.conn, reading_id, required=False)
    if prior is None:
        page.error = "신수 기록이 삭제되었습니다. 제출한 초안을 확인해 주세요."
        return page.content("신수 기록", draft_comparison(page.fields, None), back="/sinsu", status=409)
    values = {**record_values(prior), **page.fields}
    if page.fields.get("revision") != reading_revision(prior):
        page.error = "신수 기록이 변경되었습니다. 현재 기록과 제출한 초안을 비교해 주세요."
        return render_editor(page, path, prior, values, prior=prior,
                             comparison=draft_comparison(page.fields, prior), status=409)
    saved = page.attempt(lambda: validated_values(page.fields, prior, prior))
    if saved is not None:
        return save_reading(page, prior, saved)
    return render_editor(page, path, prior, values, prior=prior)


def remove(page, reading_id):
    prior = get_reading(page.conn, reading_id)
    if page.fields.get("confirm") != "1":
        raise svc.RuleError("삭제할 신수 자료를 확인해 주세요.")
    if page.fields.get("revision") != reading_revision(prior):
        page.error = "신수 기록이 변경되었습니다. 현재 기록을 확인한 뒤 삭제해 주세요."
        return render_editor(page, f"/sinsu/{reading_id}", prior, record_values(prior), prior=prior, status=409)
    page.conn.execute("DELETE FROM sinsu_reading WHERE id = ?", (reading_id,))
    page.record_write("sinsu_reading", reading_id, "deleted", before={key: prior[key] for key in AUDIT_VALUES},
                      after={}, related=audit_links(prior))
    return page.redirect("/sinsu", "sinsu-deleted")


def print_reading(page, reading_id):
    row = get_reading(page.conn, reading_id)
    result = reading_result(row)
    text = reading_text(result)
    prose = h(text).replace("\n", "<br>") if text.strip() else "저장된 신수 내용이 없습니다."
    title = scope_label(row)
    body = (f'<div class="print-stack"><article class="print-paper receipt-sheet">'
            f'<h2>{h(title)}</h2><p>대상 성명 · {h(row["name"])}</p>'
            f'<h3>신수 내용</h3><p>{prose}</p>{reference_section(saved_reference(row, result))}'
            f'<div class="receipt-sign"><p>{h(page.office["office_name"])} <span class="seal">(직인)</span></p></div>'
            '</article></div>')
    return page.print_document("신수 인쇄 미리보기", body, f"/sinsu/{reading_id}", printable=bool(text.strip()))
