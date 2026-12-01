from contextlib import closing
from http import HTTPStatus
import json

from test_memorial_archive import HiddenFields
from test_web import WebFixture, auth, db, svc


class BatchCloseHTTP(WebFixture):
    in_process = True

    def open_postings(self):
        days = ("2024-10-11", "2024-10-12", "2024-10-13")
        with closing(db.connect(self.db_path)) as conn:
            account = conn.execute("SELECT id FROM account WHERE name = '시주금' AND level = '목'").fetchone()[0]
            for day, amount in zip(days, (10000, 20000, 30000)):
                svc.add_ledger(conn, tx_date=day, direction="수입", amount=amount, account_id=account)
        return days

    def preview(self, dates):
        status, _, body = self.request("/ledger/closing", {"stage": "preview", "close_dates": dates})
        self.assertEqual(status, HTTPStatus.OK, body)
        self.assertIn("여러 날 결산 확인", body)
        fields = HiddenFields()
        fields.feed(body)
        return fields.fields, body

    def test_only_reviewed_days_close_together_and_keep_actor(self):
        first, second, third = self.open_postings()
        page = self.get(f"/ledger/closing?from={first}&to={third}", "여러 날 결산 검토")
        for day in (first, second, third):
            self.assertIn(f'{day} 결산 선택', page)
        form, review = self.preview((first, second))
        self.assertIn("20,000원", review)
        self.assertNotIn("30,000원", review)
        clerk = {"Cookie": self.login_as("clerk")}
        self.assertEqual(self.request("/ledger/closing", form | {"checked": "1"}, clerk)[0], HTTPStatus.FORBIDDEN)
        self.assertEqual(self.request("/ledger/closing", form)[0], HTTPStatus.UNPROCESSABLE_ENTITY)
        self.assertEqual(
            self.request("/ledger/closing", form | {"checked": "1"})[0], HTTPStatus.SEE_OTHER,
        )
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_close(conn, first)["worker"], "가상 관리자")
            self.assertEqual(svc.get_close(conn, second)["income"], 20000)
            self.assertIsNone(svc.get_close(conn, third))
            log = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'ledger_closing.batch'").fetchone()
            self.assertEqual(json.loads(log[0])["related"]["closed_dates"], [first, second])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_changed_posting_invalidates_every_day_in_review(self):
        first, second, _ = self.open_postings()
        form, _ = self.preview((first, second))
        with closing(db.connect(self.db_path)) as conn:
            row = svc.ledger_rows(conn, second, second)[0]
            conn.execute("UPDATE ledger SET memo = '가상 변경' WHERE id = ?", (row["id"],))
        response = self.request("/ledger/closing", form | {"checked": "1"})
        self.assertEqual(response[0], HTTPStatus.UNPROCESSABLE_ENTITY)
        self.assertIn("검토한 뒤 결산 내역이 바뀌었습니다", response[2])
        with closing(db.connect(self.db_path)) as conn:
            self.assertIsNone(svc.get_close(conn, first))
            self.assertIsNone(svc.get_close(conn, second))
