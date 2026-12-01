from contextlib import closing
import json
import re
from urllib.parse import urlencode

from test_web import WebFixture, auth, db, svc
from kumgang import maintenance


class BudgetAndCashFlowTests(WebFixture):
    in_process = True
    year = 2032
    budget = "/accounting/budget"
    flow = "/accounting/cash-flow"

    def connection(self):
        return closing(db.connect(self.db_path))

    def account(self, name):
        with self.connection() as conn:
            return next(row for row in svc.accounts(conn) if row["level"] == "목" and row["name"] == name)

    def budget_path(self, aid):
        return f"{self.budget}/{aid}"

    def budget_line(self, aid):
        with self.connection() as conn:
            return conn.execute("SELECT * FROM annual_budget WHERE year = ? AND account_id = ?",
                                (self.year, aid)).fetchone()

    def test_admin_edit_keeps_account_id_on_rename_and_records_audit(self):
        account = self.account("시주금")
        aid = account["id"]
        path = self.budget_path(aid)
        report = f"{self.budget}?year={self.year}"
        context = urlencode({"kind": "년", "period": self.year})
        self.get(f"/accounting?{context}", f"{self.budget}?year={self.year}")
        self.assertEqual(self.request(report, headers=self.as_user("viewer"))[0], 200)
        self.assertEqual(self.request(path, headers=self.as_user("viewer"))[0], 403)
        self.assertEqual(self.request(path, {"year": self.year, "revision": 0, "amount": 10},
                                      self.as_user("clerk"))[0], 403)
        self.assertEqual(self.request(self.budget_path(account["root_id"]),
                                      {"year": self.year, "revision": 0, "amount": 10})[0], 422)
        self.assertIsNone(self.budget_line(aid))
        self.get(self.submit(path, {"year": self.year, "revision": 0, "amount": 128_000}, "budget-saved"),
                 "128,000원")
        first = self.budget_line(aid)
        self.submit(f"/accounting/accounts/{aid}", {"original_name": "시주금", "name": "가상 수입 계정"}, "account-renamed")
        self.get(report, "가상 수입 계정")
        self.get(self.submit(path, {"year": self.year, "revision": 1, "amount": 152_000}, "budget-saved"),
                 "152,000원")
        self.assertEqual(self.budget_line(aid)["id"], first["id"])
        with self.connection() as conn:
            self.assertIsNone(auth.verify_audit_chain(conn))
            audit = conn.execute("SELECT * FROM audit_log WHERE action = 'budget.edit' ORDER BY id DESC").fetchone()
            self.assertEqual(audit["actor_id"], self.user_ids["admin"])
            self.assertEqual(audit["entity_id"], first["id"])
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail["before"]["amount"], 128_000)
            self.assertEqual(detail["after"]["amount"], 152_000)
            self.assertEqual(detail["related"], {"account_id": aid, "year": self.year})

    def test_retries_cannot_overwrite_a_newer_line_and_removal_can_be_reversed(self):
        aid = self.account("시주금")["id"]
        path = self.budget_path(aid)
        first = {"year": self.year, "revision": 0, "amount": 1000}
        self.assertEqual(self.request(path, {"revision": 0, "amount": 1000})[0], 422)
        self.submit(path, first, "budget-saved")
        self.assertEqual(self.request(path, {**first, "amount": 2000})[0], 422)
        original = self.budget_line(aid)
        self.submit(path + "/remove", {"year": self.year, "revision": 1}, "budget-removed")
        removed = self.budget_line(aid)
        self.assertEqual(removed["amount"], 1000)
        self.assertIsNotNone(removed["removed_at"])
        self.assertEqual(self.request(path + "/remove", {"year": self.year, "revision": 1})[0], 422)
        self.submit(path, {"year": self.year, "revision": 2, "amount": 0}, "budget-saved")
        current = self.budget_line(aid)
        self.assertEqual((current["id"], current["amount"], current["removed_at"]), (original["id"], 0, None))

    def test_budget_and_cash_flow_share_dates_accounts_and_closing_states(self):
        income = self.account("시주금")
        expense = self.account("식재료비")
        date = f"{self.year}-01-12"
        with self.connection() as conn:
            svc.add_ledger(conn, tx_date=date, direction="수입", account_id=income["id"], amount=210_000)
            svc.add_ledger(conn, tx_date=date, direction="지출", account_id=expense["id"], amount=15_000)
            svc.close_day(conn, date, "가상 종무원")
            svc.add_ledger(conn, tx_date=f"{self.year}-02-11", direction="수입", account_id=income["id"], amount=51_000)
            removed = svc.add_ledger(conn, tx_date=f"{self.year}-02-13", direction="수입",
                                     account_id=income["id"], amount=88_000)
            svc.delete_ledger(conn, removed)
        self.submit(self.budget_path(income["id"]), {"year": self.year, "revision": 0, "amount": 200_000},
                    "budget-saved")
        closed = urlencode({"year": self.year, "status": "결산"})
        annual = self.get(f"{self.budget}?{closed}", "결산 거래")
        income_row = next(row for row in re.findall(r"<tr>(.*?)</tr>", annual) if "시주금" in row)
        self.assertIn("210,000원", income_row)
        self.assertIn("10,000원", income_row)
        self.assertNotIn("51,000원", annual)
        all_flow = self.get(f"{self.flow}?year={self.year}", "장부 전체 (미결산·결산)")
        self.assertIn("261,000원", all_flow)
        self.assertIn("246,000원", all_flow)
        self.assertIn("12월", all_flow)
        self.assertNotIn("88,000원", all_flow)
        closed_flow = self.get(f"{self.flow}?{closed}", "결산 거래")
        self.assertIn("195,000원", closed_flow)
        self.assertNotIn("51,000원", closed_flow)
        scoped = f"{closed}&account_id={income['root_id']}"
        printed = self.get(f"{self.flow}?{scoped}&print=1", "월별 자금 흐름 미리보기")
        self.assertIn("210,000원", printed)
        self.assertNotIn("15,000원", printed)
        self.assertIn("거래일 기준", printed)
        self.assertIn(f"account_id={income['root_id']}", printed)

    def test_schema_20_can_upgrade_but_missing_current_budget_table_is_damage(self):
        with self.connection() as conn:
            conn.execute("DROP TABLE annual_budget")
            conn.execute("PRAGMA user_version = 20")
            self.assertEqual(maintenance.validate_snapshot(conn), 20)
            db.init(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertIsNotNone(conn.execute("SELECT COUNT(*) FROM annual_budget").fetchone())
            conn.execute("DROP TABLE annual_budget")
            with self.assertRaisesRegex(ValueError, "annual_budget"):
                maintenance.validate_snapshot(conn)
