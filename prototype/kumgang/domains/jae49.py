"""영가의 별세일에서 49재 일정을 계산하고 일정관리와 연결한다."""

from datetime import date, timedelta
from hmac import compare_digest

from .. import auth, db
from .. import services as svc
from ..web import button, buttons, field, form, h, hidden, input_box, link, panel, table, url


CATEGORY = "49재"
RULE = "solar_death_day_one"
CYCLES = ("초재", "2재", "3재", "4재", "5재", "6재", "칠칠재(49재)")
WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")
REVIEW_MESSAGE = "영가 정보 또는 연결 일정이 바뀌었습니다. 일곱 날짜를 확인하고 다시 저장해 주세요."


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


def dates_table(days):
    return table(("재차", "양력 날짜", "요일"), [
        (h(cycle), h(day.isoformat()), h(WEEKDAYS[day.weekday()] + "요일"))
        for cycle, day in zip(CYCLES, days)
    ])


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
    if page.fields is not None:
        if page.fields.get("confirm") != "1":
            raise svc.RuleError("일곱 날짜를 확인한 뒤 49재 일정을 저장해 주세요.")
        reviewed_date = page.fields.get("death_date")
        death_date = svc.date_value(reviewed_date, "별세일")
        days = ceremony_dates(death_date)
        if not matches_review(page, review_token(page, "jae49.plan", spirit, saved, schedules, reviewed_date)):
            return review_conflict(page, path)
        return save_plan(page, path, spirit, saved, death_date, days)

    draft = "death_date" in page.query
    death_date = page.query.get("death_date", spirit["death_date"] or "")
    days = page.attempt(lambda: ceremony_dates(death_date)) if death_date or draft else ()
    stored_days = saved_days(spirit, saved, schedules)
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
        body += panel("저장된 일정", dates_table(stored_days) + buttons(*actions))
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
    days = saved_days(spirit, saved, linked_schedules(page.conn, saved["id"]))
    if not days:
        page.error = REVIEW_MESSAGE
        return page.print_document("49재 일정표", "", path, status=422, printable=False)
    body = (
        '<div class="print-stack"><article class="print-paper chukwon-sheet">'
        '<h2>49재 일정표</h2><dl class="print-details">'
        f'<div><dt>영가명</dt><dd>{h(spirit["name"])}</dd></div>'
        f'<div><dt>별세일 (양력)</dt><dd>{h(saved["death_date"])}</dd></div></dl>'
        f'{dates_table(days)}</article></div>'
    )
    return page.print_document("49재 일정표", body, path)
