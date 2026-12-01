from contextlib import closing

from test_web import WebFixture, db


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
