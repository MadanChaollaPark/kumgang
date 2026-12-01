"""영가의 별세일에서 49재 일정을 계산하고 일정관리와 연결한다."""

from datetime import date, timedelta
from hmac import compare_digest
import re

from .. import auth, db
from .. import services as svc
from ..web import button, buttons, field, form, h, hidden, input_box, link, panel, table, textarea, url


CATEGORY = "49재"
RULE = "solar_death_day_one"
CYCLES = ("초재", "2재", "3재", "4재", "5재", "6재", "칠칠재(49재)")
WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")
REVIEW_MESSAGE = "영가 정보 또는 연결 일정이 바뀌었습니다. 일곱 날짜를 확인하고 다시 저장해 주세요."
DETAIL_LIMIT = 1000


def ceremony_dates(death_date):
    first_day = date.fromisoformat(svc.date_value(death_date, "별세일"))
    try:
        return tuple(first_day + timedelta(days=7 * seq - 1) for seq in range(1, 8))
    except OverflowError as exc:
        raise svc.RuleError("49재까지 계산할 수 있는 별세일을 입력해 주세요.") from exc


def saved_plan(conn, spirit_id):
    return conn.execute("SELECT * FROM memorial_plan WHERE spirit_id = ?", (spirit_id,)).fetchone()


def linked_schedules(conn, plan_id):
    return conn.execute("""
        SELECT * FROM schedule WHERE memorial_plan_id = ? ORDER BY memorial_seq, id
    """, (plan_id,)).fetchall()


def schedule_values(spirit, days):
    return tuple((seq, day.isoformat(), f'{spirit["name"]} 영가 {cycle}', CATEGORY)
                 for seq, (day, cycle) in enumerate(zip(days, CYCLES), start=1))


def saved_days(spirit, saved, schedules):
    if not saved or saved["death_date"] != spirit["death_date"] or saved["rule"] != RULE:
        return ()
    days = ceremony_dates(saved["death_date"])
    values = tuple(tuple(row[key] for key in ("memorial_seq", "date", "title", "category"))
                   for row in schedules)
    return days if values == schedule_values(spirit, days) else ()


def review_token(page, action, spirit, saved, schedules, death_date=None):
    return db.signed_review(page.conn, action, [
        page.user["id"], page.session_token, RULE, death_date, dict(spirit),
        dict(saved) if saved else None, [dict(row) for row in schedules],
    ])


def matches_review(page, expected):
    return compare_digest(page.fields.get("review_token", "").encode(), expected.encode())


def review_conflict(page, path):
    page.error = "검토한 뒤 영가 정보 또는 49재 일정이 바뀌었습니다. 현재 내용을 다시 확인해 주세요."
    action = link("49재 일정 다시 검토", path, class_="button primary")
    return page.content("49재 일정", buttons(action), status=409)


def dates_table(days, schedules=None):
    headings = ("재차", "양력 날짜", "요일")
    rows = [
        (h(cycle), h(day.isoformat()), h(WEEKDAYS[day.weekday()] + "요일"))
        for cycle, day in zip(CYCLES, days)
    ]
    if schedules is not None:
        headings += ("준비물",)
        rows = [(*row, f'<span class="memorial-preparation">{h(schedule["memorial_preparation"] or "—")}</span>')
                for row, schedule in zip(rows, schedules)]
    return table(headings, rows)


def preparation_text(value):
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > DETAIL_LIMIT:
        raise svc.RuleError(f"각 재차의 준비물은 {DETAIL_LIMIT:,}자까지 입력할 수 있습니다.")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text):
        raise svc.RuleError("준비물에서 사용할 수 없는 문자를 지워 주세요.")
    return text if text.strip() else ""


def detail_form(page, path, spirit, saved, schedules, values=None):
    stored = {"chief_mourner": saved["chief_mourner"], **{
        f'preparation_{row["memorial_seq"]}': row["memorial_preparation"] for row in schedules
    }}
    if values is not None:
        stored.update({key: values.get(key, stored[key]) for key in stored})
    token = review_token(page, "jae49.details", spirit, saved, schedules)
    controls = hidden("intent", "details") + hidden("review_token", token)
    controls += field("상주", input_box, "chief_mourner", stored["chief_mourner"], maxlength=60, wide=True)
    for sequence, cycle in enumerate(CYCLES, start=1):
        key = f"preparation_{sequence}"
        # HTML consumes one initial line feed in a textarea.
        controls += field(f"{cycle} 준비물", textarea, key, "\n" + stored[key], rows=2, maxlength=DETAIL_LIMIT)
    controls += buttons(button("상주와 준비물 저장", class_="primary"))
    return form(path, controls, class_="form-grid")


def save_details(page, path, spirit, saved, schedules):
    mourner = svc.clean(page.fields.get("chief_mourner", saved["chief_mourner"]), "상주", limit=60)
    if re.search(r"[\x00-\x1f\x7f]", mourner):
        raise svc.RuleError("상주 이름은 한 줄로 입력해 주세요.")
    entries = [(preparation_text(page.fields.get(f'preparation_{row["memorial_seq"]}', row["memorial_preparation"])),
                row["id"]) for row in schedules]
    page.conn.execute("UPDATE memorial_plan SET chief_mourner = ?, updated_at = ? WHERE id = ?",
                      (mourner, db.now().isoformat(timespec="microseconds"), saved["id"]))
    page.conn.executemany("UPDATE schedule SET memorial_preparation = ? WHERE id = ?", entries)
    page.record_write("memorial_plan", saved["id"], "chief_mourner", "schedule.memorial_preparation",
                      related={"household": spirit["household_id"], "spirit": spirit["id"],
                               "schedule_count": len(schedules)})
    return page.redirect(path, "jae49-details-saved")


def save_plan(page, path, spirit, saved, death_date, days):
    now = db.now().isoformat(timespec="microseconds")
    if saved:
        plan_id = saved["id"]
        page.conn.execute("""
            UPDATE memorial_plan SET death_date = ?, rule = ?, updated_at = ? WHERE id = ?
        """, (death_date, RULE, now, plan_id))
    else:
        plan_id = page.conn.execute("""
            INSERT INTO memorial_plan (spirit_id, death_date, rule, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (spirit["id"], death_date, RULE, now, now)).lastrowid

    page.conn.executemany("""
        INSERT INTO schedule (memorial_plan_id, memorial_seq, date, title, category)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (memorial_plan_id, memorial_seq) DO UPDATE SET
            date = excluded.date, title = excluded.title, category = excluded.category
    """, [(plan_id, *values) for values in schedule_values(spirit, days)])

    fields = ["death_date", "schedule"]
    if death_date != spirit["death_date"]:
        page.conn.execute("UPDATE spirit SET death_date = ? WHERE id = ?", (death_date, spirit["id"]))
        fields.append("spirit.death_date")
    page.record_write("memorial_plan", plan_id, *fields,
                      related={"household": spirit["household_id"], "spirit": spirit["id"], "schedule_count": len(days)})
    return page.redirect(path, "jae49-saved")


def plan(page, household_id, spirit_id):
    spirit = svc.get_spirit(page.conn, household_id, spirit_id)
    saved = saved_plan(page.conn, spirit_id)
    schedules = linked_schedules(page.conn, saved["id"]) if saved else ()
    path = f"/chukwon/{household_id}/spirit/{spirit_id}/49jae"
    stored_days = saved_days(spirit, saved, schedules)
    detail_edit = page.fields is not None and page.fields.get("intent") == "details"
    if detail_edit:
        if not stored_days or not matches_review(page, review_token(page, "jae49.details", spirit, saved, schedules)):
            return review_conflict(page, path)
        result = page.attempt(lambda: save_details(page, path, spirit, saved, schedules))
        if result is not None:
            return result
    elif page.fields is not None:
        if page.fields.get("confirm") != "1":
            raise svc.RuleError("일곱 날짜를 확인한 뒤 49재 일정을 저장해 주세요.")
        reviewed_date = page.fields.get("death_date")
        death_date = svc.date_value(reviewed_date, "별세일")
        days = ceremony_dates(death_date)
        if not matches_review(page, review_token(page, "jae49.plan", spirit, saved, schedules, reviewed_date)):
            return review_conflict(page, path)
        return save_plan(page, path, spirit, saved, death_date, days)

    draft = not detail_edit and "death_date" in page.query
    death_date = page.query.get("death_date", spirit["death_date"] or "")
    days = page.attempt(lambda: ceremony_dates(death_date)) if death_date or draft else ()
    controls = field("별세일", input_box, "death_date", death_date, type="date", required=True, autofocus=True)
    controls += buttons(button("일곱 날짜 미리보기", class_="primary"))
    body = panel(f'{spirit["name"]} 영가',
                 form(path, controls, method="get", class_="filters")
                 + '<p class="hint">양력 별세일을 첫날로 세어 7일째부터 7일마다 재일을 계산합니다.</p>')
    can_write = page.user["role"] in auth.ROLE_POLICY[("jae49.plan", "POST")]

    if saved and not stored_days and not page.error:
        body += f'<p class="alert error" role="alert">{h(REVIEW_MESSAGE)}</p>'
    if stored_days and not draft:
        months = dict.fromkeys(day.isoformat()[:7] for day in stored_days)
        actions = [link("49재 일정표", f"{path}/print", class_="button primary")]
        actions.extend(link(f"{month} 일정관리", url("/schedule", month=month), class_="button") for month in months)
        body += panel("저장된 일정", f'<p>상주 {h(saved["chief_mourner"] or "—")}</p>'
                      + dates_table(stored_days, schedules) + buttons(*actions))
        if can_write:
            body += panel("상주와 준비물", detail_form(page, path, spirit, saved, schedules,
                                                    page.fields if detail_edit else None))
    elif days:
        review = f'<p>기준 별세일 <strong>{h(death_date)}</strong></p>' + dates_table(days)
        if can_write:
            save_label = "정정 저장" if saved else "확정 저장"
            token = review_token(page, "jae49.plan", spirit, saved, schedules, death_date)
            review += form(path, hidden("death_date", death_date) + hidden("confirm", "1")
                           + hidden("review_token", token)
                           + buttons(button(save_label, class_="primary")),
                           data_confirm=f"{death_date}을 별세일로 저장하고 49재 일정 일곱 건을 반영하시겠습니까?")
        body += panel("일곱 날짜 미리보기", review)
    if saved and can_write and not draft:
        token = review_token(page, "jae49.remove", spirit, saved, schedules)
        body += form(f"{path}/delete", hidden("confirm", "1") + hidden("review_token", token)
                     + button("49재 일정 삭제", class_="danger"), class_="footer-actions",
                     data_confirm=f"별세일 {saved['death_date']}의 49재 계획과 연결 일정 {len(schedules)}건을 삭제하시겠습니까?")
    if saved and draft:
        body += buttons(link("저장된 49재 일정으로 돌아가기", path, class_="button"))
    return page.content("49재 일정", body, back=f"/chukwon/{household_id}#spirits", status=page.error_status())


def remove(page, household_id, spirit_id):
    spirit = svc.get_spirit(page.conn, household_id, spirit_id)
    saved = saved_plan(page.conn, spirit_id)
    if page.fields.get("confirm") != "1":
        raise svc.RuleError("연결된 일정의 삭제를 확인해 주세요.")
    path = f"/chukwon/{household_id}/spirit/{spirit_id}/49jae"
    schedules = linked_schedules(page.conn, saved["id"]) if saved else ()
    if not saved or not matches_review(page, review_token(page, "jae49.remove", spirit, saved, schedules)):
        return review_conflict(page, path)
    plan_id = saved["id"]
    # Schema 7 cascades the plan deletion to its linked schedule rows.
    page.conn.execute("DELETE FROM memorial_plan WHERE id = ?", (plan_id,))
    page.record_write("memorial_plan", plan_id, "deleted",
                      related={"household": household_id, "spirit": spirit_id, "schedule_count": len(schedules)})
    return page.redirect(path, "jae49-deleted")


def print_plan(page, household_id, spirit_id):
    spirit = svc.get_spirit(page.conn, household_id, spirit_id)
    saved = saved_plan(page.conn, spirit_id)
    if saved is None:
        raise svc.NotFound("저장된 49재 일정을 찾을 수 없습니다.")
    path = f"/chukwon/{household_id}/spirit/{spirit_id}/49jae"
    schedules = linked_schedules(page.conn, saved["id"])
    days = saved_days(spirit, saved, schedules)
    if not days:
        page.error = REVIEW_MESSAGE
        return page.print_document("49재 일정표", "", path, status=422, printable=False)
    body = (
        '<div class="print-stack"><article class="print-paper chukwon-sheet memorial-plan-sheet">'
        '<h2>49재 일정표</h2><dl class="print-details">'
        f'<div><dt>영가명</dt><dd>{h(spirit["name"])}</dd></div>'
        f'<div><dt>별세일 (양력)</dt><dd>{h(saved["death_date"])}</dd></div>'
        f'<div><dt>상주</dt><dd>{h(saved["chief_mourner"] or "—")}</dd></div></dl>'
        f'{dates_table(days, schedules)}</article></div>'
    )
    return page.print_document("49재 일정표", body, path)
