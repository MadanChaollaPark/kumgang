"""K26 49재 일정: preview, save, print, and cancel an 영가's schedule."""

from datetime import date, timedelta
from hmac import compare_digest
from secrets import token_hex

from .. import auth, db
from .. import services as svc
from ..web import button, buttons, field, form, h, hidden, input_box, link, panel, table, url


RITES = ("초재", "이재", "삼재", "사재", "오재", "육재", "칠칠재(49재)")
RULE = "death-day-one"
RULE_NOTE = "현지 운영 가정 · 양력 별세일을 1일째로 세어 초재는 7일째, 칠칠재는 49일째로 계산합니다."
MAX_DEATH_DATE = (date.max - timedelta(days=48)).isoformat()
CONFLICT = "49재 일정이 바뀌었거나 이미 처리한 양식입니다. 현재 일정을 확인한 뒤 다시 진행해 주세요."


def memorial_dates(death_date):
    day = date.fromisoformat(svc.date_value(death_date, "별세일"))
    if day.isoformat() > MAX_DEATH_DATE:
        raise svc.RuleError("칠칠재까지 계산할 수 있는 별세일을 입력해 주세요.")
    return tuple((day + timedelta(days=7 * seq - 1)).isoformat() for seq in range(1, 8))


def plan_path(household_id, spirit_id):
    return f"/chukwon/{household_id}/spirit/{spirit_id}/49jae"


def schedule_plan_path(conn, plan_id):
    row = conn.execute("""
        SELECT s.household_id, s.id FROM memorial_plan p JOIN spirit s ON s.id = p.spirit_id
        WHERE p.id = ?
    """, (plan_id,)).fetchone()
    if row is None:
        raise svc.NotFound("연결된 49재 일정을 찾을 수 없습니다.")
    return plan_path(row["household_id"], row["id"])


def schedule_title(name, seq):
    return f"{name} 영가 {RITES[seq - 1]}"


def saved_plan(conn, spirit_id):
    rows = conn.execute("""
        SELECT p.*, s.memorial_seq, s.date AS schedule_date
        FROM memorial_plan p LEFT JOIN schedule s ON s.memorial_plan_id = p.id
        WHERE p.spirit_id = ?
    """, (spirit_id,)).fetchall()
    if not rows:
        return None, {}
    return rows[0], {row["memorial_seq"]: row["schedule_date"] for row in rows if row["memorial_seq"] is not None}


def is_complete(dates):
    try:
        return all(svc.date_value(dates.get(seq), "일정") == dates[seq] for seq in range(1, 8))
    except svc.RuleError:
        return False


def date_table(dates):
    return table(("재차", "양력 날짜"), [
        (h(rite), h(dates.get(seq) or "미등록")) for seq, rite in enumerate(RITES, 1)
    ])


def review_token(page, spirit, prior, action, death_date=None):
    return db.signed_review(page.conn, f"jae49.{action}", [
        page.user["id"], spirit["household_id"], spirit["id"], spirit["memorial_revision"],
        prior["id"] if prior is not None else None, death_date,
        spirit["death_date"] if action == "save" else None,
    ])


def matches_review(page, expected):
    submitted = page.fields.get("review_token", "")
    return submitted.isascii() and compare_digest(submitted, expected)


def save_plan(page, path, spirit, prior, prior_dates):
    if page.fields.get("confirm") != "1":
        raise svc.RuleError("미리보기에서 49재 일정을 확인한 후 저장해 주세요.")
    death_date = svc.date_value(page.fields.get("death_date"), "별세일")
    dates = memorial_dates(death_date)
    if not matches_review(page, review_token(page, spirit, prior, "save", death_date)):
        return conflict(page, spirit, prior, prior_dates, draft_date=death_date)
    conn = page.conn
    stamp = db.now().isoformat()
    if prior is None:
        plan_id = conn.execute("""
            INSERT INTO memorial_plan (spirit_id, death_date, rule, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (spirit["id"], death_date, RULE, stamp, stamp)).lastrowid
        before = {}
    else:
        plan_id = prior["id"]
        conn.execute("UPDATE memorial_plan SET death_date = ?, rule = ?, updated_at = ? WHERE id = ?",
                     (death_date, RULE, stamp, plan_id))
        before = {"death_date": prior["death_date"], "rule": prior["rule"], "schedule_count": len(prior_dates)}
    conn.executemany("""
        INSERT INTO schedule (date, category, title, memorial_plan_id, memorial_seq)
        VALUES (?, '49재', ?, ?, ?)
        ON CONFLICT (memorial_plan_id, memorial_seq) DO UPDATE SET
            date = excluded.date, category = excluded.category, title = excluded.title
    """, [(day, schedule_title(spirit["name"], seq), plan_id, seq)
          for seq, day in enumerate(dates, 1)])
    conn.execute("DELETE FROM schedule WHERE memorial_plan_id = ? AND memorial_seq IS NULL", (plan_id,))
    spirit_updated = spirit["death_date"] in (None, "")
    conn.execute("UPDATE spirit SET death_date = ?, memorial_revision = ? WHERE id = ?",
                 (death_date if spirit_updated else spirit["death_date"], token_hex(16), spirit["id"]))
    page.record_write(
        "memorial_plan", plan_id, "death_date", "rule", "schedule_count", "spirit_death_date_filled",
        before=before,
        after={"death_date": death_date, "rule": RULE, "schedule_count": len(dates),
               "spirit_death_date_filled": spirit_updated},
        related={"household": spirit["household_id"], "spirit": spirit["id"]},
    )
    return page.redirect(path, "jae49-saved")


def draft_form(page, path, spirit, prior, requested):
    default_date = prior["death_date"] if prior else spirit["death_date"]
    value = (default_date or "") if requested is None else requested
    preview = requested is not None or prior is None
    dates = None
    if value or requested is not None:
        try:
            value = svc.date_value(value, "별세일")
            calculated = memorial_dates(value)
            if preview:
                dates = calculated
        except svc.RuleError as exc:
            if requested is not None:
                page.error = str(exc)
            else:
                value = ""
    body = form(path, field("별세일 (양력)", input_box, "death_date", value, type="date",
                            required=True, autofocus=True, max=MAX_DEATH_DATE)
                + buttons(button("일정 미리보기", class_="secondary")),
                method="get", class_="form-grid")
    if dates is not None:
        body += panel("저장 전 일정 미리보기", f'<p>미리보기 기준 별세일 {h(value)}</p>'
                      + date_table(dict(enumerate(dates, 1)))
                      + form(path, hidden("death_date", value) + hidden("confirm", "1")
                             + hidden("review_token", review_token(page, spirit, prior, "save", value))
                             + buttons(button("확정 저장", class_="primary")),
                             data_confirm="미리보기의 별세일과 일곱 날짜를 확정 저장하시겠습니까?"))
    return panel("49재 일정 계산", f'<p class="hint">{h(RULE_NOTE)}</p>' + body)


def plan(page, household_id, spirit_id):
    spirit = svc.get_spirit(page.conn, household_id, spirit_id)
    path = plan_path(household_id, spirit_id)
    prior, dates = saved_plan(page.conn, spirit_id)
    if page.fields is not None:
        return save_plan(page, path, spirit, prior, dates)
    return render_plan(page, spirit, prior, dates, draft_date=page.query.get("death_date"))


def render_plan(page, spirit, prior, dates, *, draft_date=None, status=None):
    household_id = spirit["household_id"]
    path = plan_path(household_id, spirit["id"])
    can_write = page.user["role"] in auth.ROLE_POLICY[("jae49.plan", "POST")]
    body = (f'<p class="record-line"><strong>{h(spirit["name"])} 영가</strong>'
            f'<span>영가 기록의 별세일 {h(spirit["death_date"] or "미등록")}</span></p>')
    if prior is None:
        body += '<p class="empty">저장된 49재 일정이 없습니다.</p>'
    else:
        complete = is_complete(dates)
        title = "저장된 확정 일정" if complete else "저장된 일정 · 확인 필요"
        saved = f'<p>일정 기준 별세일 {h(prior["death_date"])}</p>' + date_table(dates)
        if not complete:
            saved += '<p class="hint">일곱 날짜를 확인한 뒤 일정을 다시 저장해 주세요.</p>'
        first = dates.get(1)
        if complete:
            saved += buttons(link("인쇄 미리보기", path + "/print", class_="button secondary"),
                             link("일정관리에서 보기", url("/schedule", month=first[:7]), class_="button quiet"))
        if can_write:
            saved += form(path + "/delete", hidden("confirm", "1")
                          + hidden("review_token", review_token(page, spirit, prior, "cancel"))
                          + button("49재 일정 취소", class_="danger"), class_="footer-actions",
                          data_confirm="49재 일정을 취소하고 일정관리의 연결 일정을 삭제하시겠습니까?")
        body += panel(title, saved)
    if can_write:
        body += draft_form(page, path, spirit, prior, draft_date)
    return page.content("49재 일정", body, back=f"/chukwon/{household_id}#spirits",
                        status=status or page.error_status())


def conflict(page, spirit, prior, dates, *, draft_date=None):
    page.error = CONFLICT
    return render_plan(page, spirit, prior, dates, draft_date=draft_date, status=409)


def remove(page, household_id, spirit_id):
    spirit = svc.get_spirit(page.conn, household_id, spirit_id)
    prior, dates = saved_plan(page.conn, spirit_id)
    if page.fields.get("confirm") != "1":
        raise svc.RuleError("49재 일정 취소를 확인해 주세요.")
    if prior is None or not matches_review(page, review_token(page, spirit, prior, "cancel")):
        return conflict(page, spirit, prior, dates)
    # The schema cascades this deletion to the linked schedule rows.
    page.conn.execute("DELETE FROM memorial_plan WHERE id = ?", (prior["id"],))
    page.conn.execute("UPDATE spirit SET memorial_revision = ? WHERE id = ?", (token_hex(16), spirit_id))
    page.record_write("memorial_plan", prior["id"], "deleted",
                      before={"death_date": prior["death_date"], "rule": prior["rule"],
                              "schedule_count": len(dates)}, after={},
                      related={"household": household_id, "spirit": spirit_id})
    return page.redirect(plan_path(household_id, spirit_id), "jae49-deleted")


def print_plan(page, household_id, spirit_id):
    spirit = svc.get_spirit(page.conn, household_id, spirit_id)
    prior, dates = saved_plan(page.conn, spirit_id)
    back = plan_path(household_id, spirit_id)
    if prior is None:
        return page.print_document("49재 일정표 미리보기", '<p class="empty">저장된 49재 일정이 없습니다.</p>',
                                   back, status=404, printable=False)
    complete = is_complete(dates)
    title = "저장된 확정 일정" if complete else "저장된 일정 · 확인 필요"
    note = RULE_NOTE if prior["rule"] == RULE else "저장된 일정의 계산 기준을 확인해 주세요."
    body = ('<div class="print-stack"><article class="print-paper receipt-sheet">'
            f'<h2>49재 일정표</h2><p><strong>{h(spirit["name"])} 영가</strong></p>'
            f'<p>일정 기준 별세일 (양력) {h(prior["death_date"])}</p>'
            f'<h3>{h(title)}</h3>{date_table(dates)}'
            f'<p class="hint">{h(note)}</p><p class="receipt-sign">(직인)</p></article></div>')
    return page.print_document("49재 일정표 미리보기", body, back, printable=complete)
