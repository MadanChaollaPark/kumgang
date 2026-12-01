"""Fixed and custom calendar print intervals are inclusive and read-only."""

from contextlib import closing
from datetime import date
from unittest.mock import patch

from test_web import WebFixture, db, svc


class SchedulePrintPresetsHTTP(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(db, "today", return_value=date(2027, 1, 6)))
        with closing(db.connect(self.db_path)) as conn:
            for day, title, category in (
                ("2026-12-26", "가상 전주 일정", "예불"),
                ("2026-12-27", "가상 주 첫날", "예불"),
                ("2027-01-02", "가상 주 마지막 날", "봉사"),
                ("2027-01-03", "가상 다음 주 일정", "예불"),
                ("2027-01-06", "가상 오늘 일정", "예불"),
                ("2027-01-31", "가상 월 마지막 날", "예불"),
                ("2027-02-01", "가상 다음 달 일정", "예불"),
            ):
                svc.save_schedule(conn, date=day, title=title, category=category)

    def test_presets_follow_kst_today_and_calendar_selection(self):
        calendar = self.get("/schedule?month=2027-01&day=2027-01-02", "일정 인쇄")
        self.assertIn('href="/schedule/print?month=2027-01&amp;day=2027-01-02"', calendar)
        path = "/schedule/print?month=2027-01&day=2027-01-02"
        legacy = self.get(path, "전체 일정표 미리보기")
        self.assertIn("가상 주 마지막 날", legacy)
        self.assertNotIn("가상 주 첫날", legacy)
        today = self.get(path + "&preset=today", "오늘 일정표 미리보기")
        self.assertIn("<p>2027-01-06</p>", today)
        self.assertIn("가상 오늘 일정", today)
        self.assertNotIn("가상 주 마지막 날", today)
        weekly = self.get(path + "&preset=week", "주간 일정표 미리보기")
        self.assertIn("<p>2026-12-27 ~ 2027-01-02</p>", weekly)
        self.assertIn("가상 주 첫날", weekly)
        self.assertIn("가상 주 마지막 날", weekly)
        self.assertNotIn("가상 전주 일정", weekly)
        self.assertNotIn("가상 다음 주 일정", weekly)
        monthly = self.get(path + "&preset=month", "월간 일정표 미리보기")
        self.assertIn("<p>2027-01-01 ~ 2027-01-31</p>", monthly)
        self.assertIn("가상 월 마지막 날", monthly)
        self.assertIn("가상 다음 주 일정", monthly)
        self.assertNotIn("가상 주 첫날", monthly)
        self.assertNotIn("가상 다음 달 일정", monthly)

    def test_week_fallback_and_date_boundaries(self):
        current = self.get("/schedule/print?preset=week", "<p>2027-01-03 ~ 2027-01-09</p>")
        self.assertIn("가상 오늘 일정", current)
        self.get("/schedule/print?month=2026-12&preset=week", "<p>2026-11-29 ~ 2026-12-05</p>")
        self.get("/schedule/print?month=0001-01&preset=week", "<p>0001-01-01 ~ 0001-01-06</p>")
        self.get("/schedule/print?month=9999-12&day=9999-12-31&preset=week", "<p>9999-12-26 ~ 9999-12-31</p>")
        self.get("/schedule/print?month=2028-02&preset=month", "<p>2028-02-01 ~ 2028-02-29</p>")

    def test_custom_range_ritual_filter_and_validation(self):
        path = "/schedule/print?month=2027-01&day=2027-01-02&preset=custom"
        selected = path + "&ritual=1&start=2026-12-27&end=2027-01-02"
        before = self.schedule_rows()
        result = self.get(selected, "기간 지정 의식 일정표 미리보기")
        self.assertIn("가상 주 첫날", result)
        self.assertNotIn("가상 주 마지막 날", result)
        self.assertIn('<div class="no-print">', result)
        self.assertIn((path + "&ritual=0&start=2026-12-27&end=2027-01-02").replace("&", "&amp;"), result)
        self.assertIn("가상 주 마지막 날", self.get(selected.replace("ritual=1", "ritual=0"), "기간 지정 일정표"))
        for values in ("&start=2027-01-07&end=2027-01-02", "&start=2027-02-30&end=2027-03-01", "&start=2027-01-02"):
            status, _, body = self.request(path + values)
            self.assertEqual(status, 422)
            self.assertIn('role="alert"', body)
            self.assertIn("기간 지정 미리보기", body)
            self.assertIn("data-print-button autofocus disabled", body)
            self.assertNotIn("가상 오늘 일정", body)
        self.assertEqual(self.schedule_rows(), before)

    def schedule_rows(self):
        with closing(db.connect(self.db_path)) as conn:
            return [tuple(row) for row in conn.execute("SELECT * FROM schedule ORDER BY id")]
