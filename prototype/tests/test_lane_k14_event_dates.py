from contextlib import closing
import json
import re

from test_web import WebFixture, auth, db, svc
from kumgang import calendar_entries


class ReviewedEventDates(WebFixture):
    in_process = True
    original = ("2032-03-01", "2032-08-01")
    proposed = ("2032-02-15", "2032-09-18")

    def setUp(self):
        super().setUp()
        with self.connection() as conn:
            self.event = svc.save_event(conn, year=2032, category="일반행사", name="가상 기간 행사",
                                        start_on=self.original[0], end_on=self.original[1], amount=20000)
            self.household = svc.create_household(conn, "가상 기간 확인")
            self.head = svc.get_household(conn, self.household)["head_member_id"]
        self.editor = f"/events/{self.event}"
        self.path = self.editor + "/dates"

    def connection(self):
        return closing(db.connect(self.db_path))

    def register(self, conn, *, start=None, end=None):
        reg = svc.create_registration(conn, self.event, self.household, member_ids=(self.head,))
        conn.execute("UPDATE registration SET term_start = ?, term_end = ? WHERE id = ?", (start, end, reg))
        return reg

    def dates(self):
        with self.connection() as conn:
            event = svc.get_event(conn, self.event)
            return event["start_on"], event["end_on"]

    def draft(self, dates=None):
        start, end = dates or self.proposed
        return {"stage": "preview", "start_on": start, "end_on": end}

    def preview(self, dates=None):
        fields = self.draft(dates)
        status, _, body = self.request(self.path, fields)
        self.assertEqual(status, 200, body)
        token = re.search(r'name="token" value="([0-9a-f]{64})"', body)
        self.assertIsNotNone(token, body)
        return {**fields, "stage": "confirm", "checked": 1, "token": token[1]}, body

    def test_review_changes_inherited_dates_preserving_explicit_bounds_money_and_notes(self):
        with self.connection() as conn:
            inherited = self.register(conn)
            explicit = self.register(conn, start="2032-04-01", end="2032-06-01")
            left = self.register(conn, start="2032-04-01")
            right = self.register(conn, end="2032-07-01")
            paid = svc.add_payment(conn, inherited, 5000, paid_on="2032-03-10")
            svc.close_day(conn, "2032-03-10")
        draft_path = f"/schedule/new?registration={inherited}"
        self.get(draft_path, 'value="2032-08-01"')
        self.submit(draft_path, {"date": "2032-08-01", "category": "행사", "title": "가상 저장된 만료 메모",
                                 "content": "독립 일정"}, "schedule-saved")
        with self.connection() as conn:
            records = conn.execute("SELECT * FROM registration WHERE event_id = ? ORDER BY id", (self.event,)).fetchall()
            payment = conn.execute("SELECT * FROM payment WHERE id = ?", (paid,)).fetchone()
            ledger = svc.get_ledger(conn, payment["ledger_id"])
            note = conn.execute("SELECT * FROM schedule WHERE title = '가상 저장된 만료 메모'").fetchone()
        confirm, body = self.preview()
        self.assertIn("<td>시작일</td><td>2032-03-01</td><td>2032-02-15</td><td>2건</td>", body)
        self.assertIn("<td>만료일</td><td>2032-08-01</td><td>2032-09-18</td><td>2건</td>", body)
        self.assertEqual(self.dates(), self.original)
        self.get(self.submit(self.path, confirm, "event-dates-saved"), "검토한 행사 기간을 저장했습니다.")
        self.assertEqual(self.dates(), self.proposed)
        self.get(draft_path, 'value="2032-09-18"')
        with self.connection() as conn:
            self.assertEqual(records, conn.execute(
                "SELECT * FROM registration WHERE event_id = ? ORDER BY id", (self.event,)).fetchall())
            self.assertEqual(payment, conn.execute("SELECT * FROM payment WHERE id = ?", (paid,)).fetchone())
            self.assertEqual(ledger, svc.get_ledger(conn, payment["ledger_id"]))
            self.assertEqual(note, svc.get_schedule(conn, note["id"]))
            expiries = {row["id"]: row["expiry"] for row in
                        calendar_entries.event_expiries(conn, "2032-06-01", "2032-09-18")
                        if row["event_id"] == self.event}
            self.assertEqual(expiries, {inherited: "2032-09-18", explicit: "2032-06-01",
                                        left: "2032-09-18", right: "2032-07-01"})
            audit = conn.execute("SELECT * FROM audit_log WHERE action = 'event_dates.review'").fetchone()
            self.assertEqual(audit["actor_id"], self.user_ids["admin"])
            self.assertEqual(audit["entity_id"], self.event)
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail["before"], {"start_on": self.original[0], "end_on": self.original[1]})
            self.assertEqual(detail["after"], {"start_on": self.proposed[0], "end_on": self.proposed[1]})
            self.assertEqual(detail["related"]["payments"], 1)
            self.assertNotIn("amount", audit["detail_json"])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_rejects_a_reversed_effective_mixed_term(self):
        with self.connection() as conn:
            mixed = self.register(conn, start="2032-04-01")
            reg_no = svc.get_registration(conn, mixed)["reg_no"]
        status, _, body = self.request(self.path, self.draft(("2032-02-15", "2032-03-31")))
        self.assertEqual(status, 422)
        self.assertIn(f"접수 {reg_no}번의 적용 시작일이 만료일보다 늦습니다.", body)
        self.assertEqual(self.dates(), self.original)

    def test_changes_in_another_view_invalidate_the_review_even_with_the_same_payment_count(self):
        with self.connection() as conn:
            reg = self.register(conn)
            pay = svc.add_payment(conn, reg, 5000, paid_on="2032-03-10")
            ledger = conn.execute("SELECT ledger_id FROM payment WHERE id = ?", (pay,)).fetchone()[0]
        confirm, _ = self.preview()
        with self.connection() as conn:
            svc.save_event(conn, self.event, memo="가상 다른 화면의 편집")
        result, _, body = self.request(self.path, confirm)
        self.assertEqual(result, 409)
        self.assertIn("다시 검토", body)
        confirm, _ = self.preview()
        with self.connection() as conn:
            svc.update_ledger(conn, ledger, amount=5500)
        self.assertEqual(self.request(self.path, confirm)[0], 409)
        confirm, _ = self.preview()
        with self.connection() as conn:
            conn.execute("UPDATE registration SET term_end = ? WHERE id = ?", ("2032-07-31", reg))
        self.assertEqual(self.request(self.path, confirm)[0], 409)
        self.assertEqual(self.dates(), self.original)
        with self.connection() as conn:
            self.assertIsNone(conn.execute("SELECT id FROM audit_log WHERE action = 'event_dates.review'").fetchone())

    def test_review_limits_writes_to_admin_and_preserves_ordinary_editing(self):
        page = self.get(self.editor, "시작일 / 만료일 변경")
        self.assertIn(f'href="{self.path}"', page)
        self.assertEqual(self.request(self.path, headers=self.as_user("clerk"))[0], 403)
        self.assertEqual(self.request(self.path, self.draft(), self.as_user("viewer"))[0], 403)
        self.assertEqual(self.request(self.path, self.draft(("2032-08-05", "2032-08-01")))[0], 422)
        confirm, _ = self.preview()
        self.assertEqual(self.request(self.path, {**confirm, "checked": 0})[0], 422)
        self.assertEqual(self.dates(), self.original)
        with self.connection() as conn:
            reg = self.register(conn)
            event = dict(svc.get_event(conn, self.event))
        self.submit(self.editor, {**event, "end_on": "2032-10-01"}, "event-saved")
        with self.connection() as conn:
            row = svc.get_registration(conn, reg)
            self.assertIsNone(row["term_end"])
            self.assertEqual(row["end_on"], "2032-10-01")
