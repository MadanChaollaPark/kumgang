from contextlib import closing
import json
import re
from urllib.parse import urlencode
from unittest.mock import patch

from test_web import WebFixture, auth, db, svc


class SelectedLedgerTests(WebFixture):
    in_process = True
    path = "/ledger/selected"
    day = "2032-05-04"
    destination = "2032-06-07"

    def connection(self):
        return closing(db.connect(self.db_path))

    def entry(self, *, amount=1200, day=None, memo="가상 거래", household_id=None, payer_name=""):
        with self.connection() as conn:
            account = next(row["id"] for row in svc.accounts(conn) if row["name"] == "시주금" and row["level"] == "목")
            return svc.add_ledger(conn, tx_date=day or self.day, direction="수입", account_id=account,
                                  amount=amount, memo=memo, household_id=household_id, payer_name=payer_name)

    def payment(self, registration_id=None, *, amount=6000):
        with self.connection() as conn:
            if registration_id is None:
                event = svc.events(conn, 2026, "일반행사")[0]
                household = svc.create_household(conn, "가상 접수 대주")
                head = svc.get_household(conn, household)["head_member_id"]
                registration_id = svc.create_registration(conn, event["id"], household, member_ids=(head,),
                                                          pledged=10000, created_on=self.day)
            payment_id = svc.add_payment(conn, registration_id, amount, paid_on=self.day, memo="가상 회비")
            payment = conn.execute("SELECT * FROM payment WHERE id = ?", (payment_id,)).fetchone()
            return registration_id, payment["ledger_id"]

    def row(self, ledger_id):
        with self.connection() as conn:
            return dict(svc.get_ledger(conn, ledger_id))

    def preview(self, ids, operation, *, destination="", return_to="", headers=None):
        fields = {"stage": "preview", "operation": operation, "ledger_ids": ids, "destination": destination,
                  "return_to": return_to or f"/ledger/report?date={self.day}"}
        status, _, page = self.request(self.path, fields, headers)
        self.assertEqual(status, 200, page)
        self.assertIn("선택 거래 검토", page)
        token = re.search(r'name="token" value="([0-9a-f]{64})"', page)
        self.assertIsNotNone(token, page)
        return {**fields, "stage": "confirm", "checked": 1, "token": token[1]}

    def test_selected_dates_update_the_linked_payment_and_record_audit(self):
        _, linked = self.payment()
        direct = self.entry()
        report = "/ledger/report?" + urlencode({
            "period": "월", "date": self.day, "direction": "수입", "status": "미결산", "page": 2,
        })
        before = {i: self.row(i) for i in (linked, direct)}
        pending = self.preview([linked, direct], "date", destination=self.destination, return_to=report)
        self.assertEqual({i: self.row(i) for i in before}, before)
        location = self.submit(self.path, pending, "ledger-batch-dated")
        self.assertIn("page=2", location)
        self.assertIn("period=", location)
        self.assertIn("date=" + self.day, location)
        for ledger_id in before:
            self.assertEqual(self.row(ledger_id), {**before[ledger_id], "tx_date": self.destination})
        with self.connection() as conn:
            payment = svc.linked_payment(conn, linked)
            self.assertEqual((payment["paid_on"], payment["amount"], payment["memo"]), (self.destination, 6000, "가상 회비"))
            self.assertIsNone(auth.verify_audit_chain(conn))
            audit = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'ledger_batch.review'").fetchone()
            related = json.loads(audit["detail_json"])["related"]
            self.assertEqual(related["ledger_ids"], sorted([linked, direct]))
            self.assertEqual({row["after"]["tx_date"] for row in related["changes"]}, {self.destination})
            self.assertNotIn("amount", audit["detail_json"])

    def test_closed_rows_and_issued_receipt_rows_prevent_a_batch(self):
        closed = self.entry(day="2032-05-03")
        open_id = self.entry()
        with self.connection() as conn:
            svc.close_day(conn, "2032-05-03")
        details = {"stage": "preview", "operation": "delete", "ledger_ids": [open_id, closed]}
        self.assertEqual(self.request(self.path, details)[0], 422)
        self.assertEqual(self.row(open_id)["status"], "미결산")
        destination = {"stage": "preview", "operation": "date", "ledger_ids": [open_id], "destination": "2032-05-03"}
        self.assertEqual(self.request(self.path, destination)[0], 422)
        self.assertEqual(self.row(open_id)["tx_date"], self.day)
        self.assertEqual(self.request(self.path, details, self.as_user("viewer"))[0], 403)
        with self.connection() as conn:
            household = svc.create_household(conn, "가상 기부자")
        receipt_row = self.entry(household_id=household, payer_name="가상 기부자")
        with self.connection() as conn:
            svc.issue_receipt(conn, household, 2032, [receipt_row], issued_on=self.day)
        status, _, body = self.request(self.path, {**details, "ledger_ids": [open_id, receipt_row]})
        self.assertEqual(status, 422)
        self.assertIn("기부금영수증에 사용된 내역", body)
        self.assertEqual(self.row(open_id)["status"], "미결산")
        report = self.get(f"/ledger/report?date={self.day}", "이 페이지의 처리 가능한 거래 모두 선택")
        self.assertIn(f'aria-label="거래 {open_id} 선택"', report)
        self.assertNotIn(f'aria-label="거래 {receipt_row} 선택"', report)

    def test_restore_preview_rolls_back_if_combined_payments_exceed_the_registration(self):
        registration, first = self.payment()
        with self.connection() as conn:
            svc.delete_ledger(conn, first)
        _, second = self.payment(registration)
        with self.connection() as conn:
            svc.delete_ledger(conn, second)
        draft = {"stage": "preview", "operation": "restore", "ledger_ids": [first, second]}
        status, _, body = self.request(self.path, draft)
        self.assertEqual(status, 422)
        self.assertIn("동참금을 초과", body)
        self.assertEqual([self.row(item)["status"] for item in (first, second)], ["삭제", "삭제"])

    def test_stale_review_cannot_commit_after_an_independent_edit(self):
        first, second = self.entry(), self.entry()
        pending = self.preview([first, second], "delete")
        self.submit(f"/ledger/{second}/edit", {"memo": "다른 화면에서 정정"}, "ledger-saved")
        status, _, page = self.request(self.path, pending)
        self.assertEqual(status, 409)
        self.assertIn("검토한 뒤 선택한 거래", page)
        self.assertEqual([self.row(item)["status"] for item in (first, second)], ["미결산", "미결산"])
        clerk = self.as_user("clerk")
        ready = self.preview([first, second], "delete", headers=clerk)
        self.assertEqual(self.request(self.path, ready)[0], 409)
        self.assertEqual(self.request(self.path, ready, clerk)[0], 303)
        self.assertEqual([self.row(item)["status"] for item in (first, second)], ["삭제", "삭제"])
        removed_scope = "/ledger/report?" + urlencode({"date": self.day, "status": "삭제"})
        restored = self.preview([first, second], "restore", return_to=removed_scope)
        self.submit(self.path, restored, "ledger-batch-restored")
        self.assertEqual([self.row(item)["status"] for item in (first, second)], ["미결산", "미결산"])

    def test_review_is_stale_after_single_delete_and_restore_return_the_same_values(self):
        first, second = self.entry(), self.entry()
        original = self.row(second)
        pending = self.preview([first, second], "delete")
        self.submit(f"/ledger/{second}/delete", {}, "ledger-deleted")
        self.submit(f"/ledger/{second}/restore", {}, "ledger-restored")
        self.assertEqual(self.row(second), original)
        status, _, body = self.request(self.path, pending)
        self.assertEqual(status, 409)
        self.assertIn("검토한 뒤 선택한 거래", body)
        self.assertEqual([self.row(item)["status"] for item in (first, second)], ["미결산", "미결산"])

    def test_bulk_audit_invalidates_nonprimary_rows_and_leaves_unrelated_reviews_current(self):
        first, second, unrelated = self.entry(), self.entry(), self.entry()
        before = self.row(second)
        pending = self.preview([second], "date", destination=self.destination)
        unaffected = self.preview([unrelated], "date", destination=self.destination)
        deleted = self.preview([first, second], "delete")
        self.submit(self.path, deleted, "ledger-batch-deleted")
        restored = self.preview([first, second], "restore")
        self.submit(self.path, restored, "ledger-batch-restored")
        self.assertEqual(self.row(second), before)
        self.assertEqual(self.request(self.path, pending)[0], 409)
        self.submit(self.path, unaffected, "ledger-batch-dated")
        self.assertEqual(self.row(second)["tx_date"], self.day)
        self.assertEqual(self.row(unrelated)["tx_date"], self.destination)
        with self.connection() as conn:
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_review_of_closed_destination_cannot_be_reused_for_a_different_day(self):
        first = self.entry()
        pending = self.preview([first], "date", destination=self.destination)
        self.entry(day=self.destination)
        with self.connection() as conn:
            svc.close_day(conn, self.destination)
        self.assertEqual(self.request(self.path, pending)[0], 409)
        self.assertEqual(self.request(self.path, {**pending, "destination": "2032-06-12"})[0], 409)
        self.assertEqual(self.row(first)["tx_date"], self.day)

    def test_failed_second_confirmation_write_rolls_back_first(self):
        first, second = self.entry(), self.entry()
        pending = self.preview([first, second], "delete")
        delete = svc.delete_ledger

        def reject_second(conn, ledger_id):
            if ledger_id == second:
                raise svc.RuleError("가상 저장 차단")
            delete(conn, ledger_id)

        with patch.object(svc, "delete_ledger", side_effect=reject_second):
            status, _, body = self.request(self.path, pending)
        self.assertEqual(status, 422)
        self.assertIn("가상 저장 차단", body)
        self.assertEqual([self.row(item)["status"] for item in (first, second)], ["미결산", "미결산"])
        with self.connection() as conn:
            self.assertIsNone(conn.execute("SELECT id FROM audit_log WHERE action = 'ledger_batch.review'").fetchone())
