from contextlib import closing

from test_web import WebFixture, db, svc


class OfficeProfileHTTP(WebFixture):
    in_process = True

    def test_office_name_requires_admin_and_is_escaped_in_views(self):
        visitor = {"Cookie": self.login_as("clerk")}
        change = {"office_name": "가상 사찰 <서울>", "office_address": "가상 주소", "office_phone": "010-0000-0000"}
        self.assertEqual(self.request("/admin/office", change, visitor)[0], 403)
        self.assertIn("연화사 종무실", self.get("/", "업무 현황"))
        self.assertEqual(self.request("/admin/office", change)[0], 303)
        body = self.get("/", "업무 현황")
        self.assertIn("가상 사찰 &lt;서울&gt; 종무실", body)
        self.assertNotIn("가상 사찰 <서울>", body)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM app_meta WHERE key = 'office_name'").fetchone()[0],
                             change["office_name"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'admin_office'").fetchone()[0], 1)

    def test_calendar_print_preserves_selected_scope_and_ritual_filter(self):
        with closing(db.connect(self.db_path)) as conn:
            svc.save_schedule(conn, date="2024-11-10", category="예불", title="가상 예불")
            svc.save_schedule(conn, date="2024-11-10", category="봉사", title="가상 봉사")
            svc.save_schedule(conn, date="2024-11-11", category="법회", title="가상 다른 날")
        path = "/schedule/print?month=2024-11&day=2024-11-10"
        result = self.get(path, "전체 일정표 미리보기")
        self.assertIn("가상 봉사", result)
        ritual = self.get(path + "&ritual=1", "의식 일정표 미리보기")
        self.assertIn("가상 예불", ritual)
        self.assertNotIn("가상 봉사", ritual)
        self.assertNotIn("가상 다른 날", ritual)
