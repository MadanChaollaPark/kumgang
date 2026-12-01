from contextlib import closing
from datetime import date
from unittest.mock import patch

from test_web import WebFixture, db, svc
from kumgang import calendar_entries


class CalendarTests(WebFixture):
    in_process = True

    def test_month_navigation_and_selected_day_at_calendar_boundaries(self):
        with patch.object(db, "today", return_value=date(2026, 11, 20)):
            body = self.get("/schedule?month=2026-11", "2026년 11월 달력")
            for month, label in (("2016-11", "10년 전"), ("2025-11", "이전 해"), ("2026-10", "이전 달"),
                                 ("2026-12", "다음 달"), ("2027-11", "다음 해"), ("2036-11", "10년 후")):
                self.assertIn(f'href="/schedule?month={month}" class="button">{label}</a>', body)
            self.assertIn('href="/schedule?month=2026-11&amp;day=2026-11-20" class="button">오늘', body)
            selected = self.get("/schedule?month=2026-11&day=2026-11-20", "2026-11-20 전체일정")
            self.assertIn("새벽 예불", selected)
            self.assertNotIn("연꽃마당 정리", selected)
            first = self.get("/schedule?month=0001-01", "1년 1월 달력")
            self.assertNotIn(">이전 달</a>", first)
            last = self.get("/schedule?month=9999-12", "9999년 12월 달력")
            self.assertNotIn(">다음 달</a>", last)

    def test_dated_birthdays_preserve_calendar_and_fall_back_without_lunar_data(self):
        with closing(db.connect(self.db_path)) as conn:
            household = svc.create_household(conn, head_name="가상 달력 대주")
            solar = svc.save_member(conn, household, name="가상 양력 생일", relation="가족",
                                    calendar="양", birth_y=2000, birth_m=2, birth_d=17)
            lunar = svc.save_member(conn, household, name="가상 음력 생일", relation="가족",
                                    calendar="음", birth_y=2000, birth_m=1, birth_d=1)
            if calendar_entries.KoreanLunarCalendar is not None:
                people = {row["id"]: row for row in calendar_entries.dated_birthdays(conn, "2026-02-17", "2026-02-17")}
                self.assertEqual(people[lunar]["date"], "2026-02-17")
                self.assertEqual(people[lunar]["household_id"], household)
                self.assertEqual(people[lunar]["calendar"], "음")
                self.assertIn("가상 음력 생일", self.get("/schedule?month=2026-02&day=2026-02-17", "음력 1.1"))
            # Change dependency availability without affecting cached results in other checks.
            calendar_entries.lunar_day.cache_clear()
            try:
                with patch.object(calendar_entries, "KoreanLunarCalendar", None):
                    people = {row["id"]: row for row in calendar_entries.dated_birthdays(conn, "2026-02-17", "2026-02-17")}
                    self.assertEqual(people[solar]["date"], "2026-02-17")
                    self.assertNotIn(lunar, people)
                    page = self.get("/schedule?month=2026-02&day=2026-02-17", "음력과 일진은")
                    self.assertIn("가상 양력 생일", page)
                    self.assertIn("source=birthday&amp;start_on=2026-02-17&amp;end_on=2026-02-17", page)
            finally:
                calendar_entries.lunar_day.cache_clear()

    def test_expiry_scope_and_prefilled_schedule_note_save_edit_delete(self):
        with closing(db.connect(self.db_path)) as conn:
            household = svc.create_household(conn, head_name="가상 만료 대주")
            event = svc.save_event(conn, year=2027, category="일반행사", name="가상 만료 행사",
                                   start_on="2027-03-01", end_on="2027-03-31", amount=100)
            head = svc.get_household(conn, household)["head_member_id"]
            record = svc.create_registration(conn, event, household, member_ids=(head,))
            conn.execute("UPDATE registration SET term_end = '2027-04-02' WHERE id = ?", (record,))
            numbered = svc.get_registration(conn, record)["reg_no"]
        self.assertNotIn("가상 만료 행사", self.get("/schedule?month=2027-03", "행사 기간 만료"))
        listed = self.get("/schedule?month=2027-04&day=2027-04-02", "가상 만료 행사")
        self.assertIn(f'href="/schedule/new?registration={record}"', listed)
        self.assertIn("source=expiry&amp;start_on=2027-04-02&amp;end_on=2027-04-02", listed)
        filtered = self.get("/schedule?month=2027-03&expiry_start=2027-03-31&expiry_end=2027-04-03", "가상 만료 행사")
        self.assertIn("source=expiry&amp;start_on=2027-03-31&amp;end_on=2027-04-03", filtered)
        path = f"/schedule/new?registration={record}"
        draft = self.get(path, "가상 만료 행사 기간 만료")
        self.assertIn('value="2027-04-02"', draft)
        memo = f"접수 {numbered}번 · 가상 만료 대주"
        self.assertIn(memo, draft)
        fields = {"date": "2027-04-02", "start_time": "09:00", "category": "행사",
                  "title": "가상 만료 행사 기간 만료", "content": memo}
        saved = self.submit(path, fields, "schedule-saved")
        self.get(saved, "가상 만료 행사 기간 만료")
        with closing(db.connect(self.db_path)) as conn:
            note = conn.execute("SELECT * FROM schedule WHERE title = ?", (fields["title"],)).fetchone()
            self.assertIsNone(note["memorial_plan_id"])
            self.assertEqual(note["content"], memo)
        edit = self.submit(f'/schedule/{note["id"]}', {**fields, "content": "가상 변경"}, "schedule-saved")
        self.get(edit, "가상 변경")
        self.submit(f'/schedule/{note["id"]}/delete', {}, "schedule-deleted")
        self.assertEqual(self.request(f'/schedule/{note["id"]}')[0], 404)
        with closing(db.connect(self.db_path)) as conn:
            replacement = svc.create_registration(conn, event, household, member_ids=(head,))
            conn.execute("""
                UPDATE registration SET term_end = '2027-05-02', renewed_from_id = ? WHERE id = ?
            """, (record, replacement))
            self.assertEqual(calendar_entries.event_expiries(conn, "2027-04-01", "2027-04-30"), [])
            self.assertEqual(calendar_entries.event_expiries(conn, "2027-05-01", "2027-05-31")[0]["id"], replacement)
