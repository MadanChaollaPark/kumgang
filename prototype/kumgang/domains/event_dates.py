"""Review a single event's dates and its inherited registration boundaries."""

from hmac import compare_digest
from http import HTTPStatus

from .. import db
from .. import services as svc
from ..web import button, buttons, check, field, form, h, hidden, input_box, metrics, panel, table


DATE_KEYS = ("start_on", "end_on")
STALE = "검토한 뒤 행사 또는 연결 내역이 바뀌었습니다. 현재 기간을 다시 검토해 주세요."


def event_links(conn, event_id):
    terms = conn.execute("""
        SELECT id, reg_no, status, term_start, term_end, renewed_from_id
        FROM registration WHERE event_id = ? ORDER BY id
    """, (event_id,)).fetchall()
    payments = conn.execute("""
        SELECT p.id, p.registration_id, p.ledger_id, p.paid_on, p.amount, p.method,
               l.tx_date, l.status
        FROM payment p JOIN registration r ON r.id = p.registration_id
        JOIN ledger l ON l.id = p.ledger_id WHERE r.event_id = ? ORDER BY p.id
    """, (event_id,)).fetchall()
    return terms, payments


def impact(terms, old, new):
    counts = {"registrations": len(terms), "start_changes": 0, "end_changes": 0, "explicit": 0}
    for row in terms:
        start, end = row["term_start"], row["term_end"]
        counts["explicit"] += bool(start or end)
        before = (start or old[0], end or old[1])
        after = (start or new[0], end or new[1])
        if before == after:
            continue
        if after[0] > after[1]:
            raise svc.RuleError(f'접수 {row["reg_no"]}번의 적용 시작일이 만료일보다 늦습니다. 날짜를 확인해 주세요.')
        counts["start_changes"] += before[0] != after[0]
        counts["end_changes"] += before[1] != after[1]
    return counts


def heading(event, old):
    return f'<p class="record-line"><strong>{h(event["name"])}</strong><span>{h(old[0])} ~ {h(old[1])}</span></p>'


def date_editor(page, path, back, event, old, values, *, status=HTTPStatus.OK):
    controls = (
        hidden("stage", "preview")
        + field("새 시작일", input_box, "start_on", values[0], type="date", required=True, autofocus=True)
        + field("새 만료일", input_box, "end_on", values[1], type="date", required=True)
        + buttons(button("기간 변경 검토", class_="primary"))
    )
    return page.content("행사 기간 변경", panel("현재 행사 기간", heading(event, old))
                        + panel("새 행사 기간", form(path, controls, class_="form-grid")),
                        back=back, status=status)


def review(page, event_id):
    event = svc.get_event(page.conn, event_id)
    old = tuple(event[key] for key in DATE_KEYS)
    back = f"/events/{event_id}"
    path = back + "/dates"
    if page.fields is None:
        return date_editor(page, path, back, event, old, old)

    data = page.fields
    stage = svc.choice(data.get("stage"), "처리 단계", ("preview", "confirm"))
    values = (data.get("start_on", ""), data.get("end_on", ""))
    try:
        new = (svc.date_value(values[0], "새 시작일"), svc.date_value(values[1], "새 만료일"))
        if new[0] > new[1]:
            raise svc.RuleError("새 만료일은 새 시작일과 같거나 이후여야 합니다.")
    except svc.RuleError as exc:
        page.error = str(exc)
        return date_editor(page, path, back, event, old, values, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    terms, payments = event_links(page.conn, event_id)
    token = db.signed_review(page.conn, "event.dates", [
        page.user["id"], page.session_token, dict(event), new,
        [tuple(row) for row in terms], [tuple(row) for row in payments],
    ])
    if stage == "confirm" and not compare_digest(data.get("token", "").encode("utf-8"), token.encode("ascii")):
        page.error = STALE
        return date_editor(page, path, back, event, old, new, status=HTTPStatus.CONFLICT)
    try:
        if new == old:
            raise svc.RuleError("시작일 또는 만료일을 변경해 주세요.")
        counts = impact(terms, old, new)
        if stage == "confirm" and not svc.flag(data.get("checked")):
            raise svc.RuleError("변경할 기간과 적용 대상을 확인해 주세요.")
    except svc.RuleError as exc:
        page.error = str(exc)
        return date_editor(page, path, back, event, old, new, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    if stage == "confirm":
        page.conn.execute("UPDATE event SET start_on = ?, end_on = ? WHERE id = ?", (*new, event_id))
        fields = [key for key, before, after in zip(DATE_KEYS, old, new) if before != after]
        page.record_write("event", event_id, *fields, before=dict(zip(DATE_KEYS, old)), after=dict(zip(DATE_KEYS, new)),
                          related={**counts, "payments": len(payments)})
        return page.redirect(back, "event-dates-saved")

    comparison = [
        ("시작일", h(old[0]), h(new[0]), f'{counts["start_changes"]:,}건'),
        ("만료일", h(old[1]), h(new[1]), f'{counts["end_changes"]:,}건'),
    ]
    summary = metrics([
        ("연결 접수", f'{counts["registrations"]:,}건'),
        ("별도 날짜가 있는 접수", f'{counts["explicit"]:,}건'),
        ("연결 입금 이력", f'{len(payments):,}건'),
    ])
    body = heading(event, old) + summary + table(("구분", "이전 날짜", "새 날짜", "날짜가 바뀌는 접수"), comparison)
    body += '<p class="hint">접수에 따로 저장된 날짜, 입금 이력과 저장된 일정은 그대로 사용합니다.</p>'
    controls = (
        hidden("stage", "confirm") + hidden("start_on", new[0]) + hidden("end_on", new[1]) + hidden("token", token)
        + check("checked", "변경할 기간과 적용 대상을 확인했습니다", required=True)
        + buttons(button("행사 기간 확정", class_="primary"))
    )
    return page.content("행사 기간 변경 검토", panel("변경 기간과 접수", body + form(path, controls)), back=back)
