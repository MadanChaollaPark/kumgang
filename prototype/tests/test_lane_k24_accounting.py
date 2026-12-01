"""K24 기간 결산과 인쇄의 HTTP 계약을 검증한다."""

from contextlib import closing
import json
import unittest
from urllib.parse import urlencode

from kumgang import seed
from test_round3 import FormHTML
from test_web import WebFixture, db, svc


class AccountingChartMigration(unittest.TestCase):
    def test_existing_chart_gains_bindings_and_new_chart_seeds_them(self):
        with closing(db.connect(":memory:")) as conn:
            conn.executescript(db.SCHEMA)
            root = conn.execute("INSERT INTO account (level, name, direction) VALUES ('관', '행사수입', '수입')").lastrowid
            parent = conn.execute("""
                INSERT INTO account (parent_id, level, name, direction) VALUES (?, '항', '행사 동참금', '수입')
            """, (root,)).lastrowid
            leaf = conn.execute("""
                INSERT INTO account (parent_id, level, name, direction) VALUES (?, '목', '기도', '수입')
            """, (parent,)).lastrowid
            conn.execute("PRAGMA user_version = 7")
            db.init(conn)
            self.assertEqual(svc.account_for_payment(conn, "일반행사"), leaf)
        with closing(db.connect(":memory:")) as conn:
            db.init(conn)
            leaves = seed.seed_accounts(conn)
            self.assertEqual({category: svc.account_for_payment(conn, category) for category in svc.CATEGORIES},
                             {category: leaves[name] for category, name in svc.PAYMENT_ACCOUNTS.items()})


class AccountingHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def add_entry(self, day, amount, memo="가상 거래", *, account="시주금", direction="수입",
                  payer_name="", household_id=None, deleted=False):
        with self.connection() as conn:
            account_id = next(row["id"] for row in svc.accounts(conn)
                              if row["level"] == "목" and row["name"] == account)
            entry = svc.add_ledger(conn, tx_date=day, amount=amount, memo=memo, account_id=account_id,
                                   direction=direction, payer_name=payer_name, household_id=household_id)
            if deleted:
                svc.delete_ledger(conn, entry)
            return account_id

    def daily_close(self, day):
        self.submit("/ledger/close", {"date": day, "worker": "가상 종무원"}, "closed")

    def save_close(self, period, kind="월"):
        return self.submit("/accounting/close", {"kind": kind, "period": period}, "period-closed")

    def saved_close(self, period):
        with self.connection() as conn:
            return conn.execute("SELECT * FROM period_close WHERE period = ?", (period,)).fetchone()

    def test_account_rename_preserves_existing_and_new_event_postings(self):
        day = "2030-02-08"
        account_id = self.add_entry(day, 4_000, account="기도")
        with self.connection() as conn:
            account = next(row for row in svc.accounts(conn) if row["id"] == account_id)
        root_path = f'/accounting/accounts/{account["root_id"]}'
        leaf_path = f"/accounting/accounts/{account_id}"
        self.assertIn('href="/accounting/accounts"', self.get("/accounting", "계정과목관리"))
        self.assertIn(f'href="{leaf_path}"', self.get("/accounting/accounts", "행사수입 › 행사 동참금 › 기도"))
        self.get(self.submit(root_path, {"original_name": "행사수입", "name": "가상 행사 수입"}, "account-renamed"),
                 "가상 행사 수입")
        self.get(self.submit(leaf_path, {"original_name": "기도", "name": "가상 기도 수입"}, "account-renamed"),
                 "가상 행사 수입 › 행사 동참금 › 가상 기도 수입")
        with self.connection() as conn:
            registration = conn.execute("""
                SELECT r.id FROM registration r JOIN event e ON e.id = r.event_id
                WHERE e.category = '일반행사' AND r.status = '접수' AND r.pledged >= 5000
                  AND NOT EXISTS (SELECT 1 FROM payment p WHERE p.registration_id = r.id) LIMIT 1
            """).fetchone()
            svc.add_payment(conn, registration["id"], 5000, paid_on=day, memo="가상 새 행사 납부")
            ledger = svc.ledger_rows(conn, day, day)
            self.assertEqual({row["account_id"] for row in ledger}, {account_id})
            self.assertEqual(sorted(row["amount"] for row in ledger), [4000, 5000])
            self.assertTrue(all(row["account_path"] == "가상 행사 수입 › 행사 동참금 › 가상 기도 수입" for row in ledger))
            events = conn.execute("""
                SELECT actor_id, entity_id, detail_json FROM audit_log WHERE action = 'accounting.account' ORDER BY id
            """).fetchall()
            self.assertEqual([row["entity_id"] for row in events], [account["root_id"], account_id])
            self.assertTrue(all(row["actor_id"] == self.user_ids["admin"] for row in events))
            self.assertEqual(json.loads(events[-1]["detail_json"])["before"], {"name": "기도"})
            self.assertEqual(json.loads(events[-1]["detail_json"])["after"], {"name": "가상 기도 수입"})

    def test_account_rename_rejects_conflicts_stale_forms_and_non_admin_writes(self):
        with self.connection() as conn:
            account_id = svc.account_for_payment(conn, "일반행사")
        path = f"/accounting/accounts/{account_id}"
        data = {"original_name": "기도", "name": "가상 기도 수입"}
        for role in ("viewer", "clerk"):
            user = self.as_user(role)
            self.assertNotIn('name="original_name"', self.request(path, None, user)[2])
            self.assertEqual(self.request(path, data, user)[0], 403)
        self.assertEqual(self.request(path, {**data, "name": "연등"})[0], 422)
        self.assertEqual(self.request(path, {**data, "name": " "})[0], 422)
        self.assertEqual(self.request(path, {**data, "name": "기도"})[0], 422)
        self.submit(path, data, "account-renamed")
        self.assertEqual(self.request(path, {**data, "name": "오래된 요청"})[0], 422)
        self.assertEqual(self.request("/accounting/accounts/99999")[0], 404)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT name FROM account WHERE id = ?", (account_id,)).fetchone()[0],
                             "가상 기도 수입")
            history = conn.execute("SELECT count(*) FROM audit_log WHERE action = 'accounting.account'").fetchone()[0]
            self.assertEqual(history, 1)

    def test_month_close_requires_daily_closes_and_saves_totals(self):
        self.add_entry("2030-02-06", 50_000, "가상 보시")
        self.add_entry("2030-02-06", 90_000, "가상 삭제 거래", deleted=True)
        self.add_entry("2030-02-07", 12_000, "가상 사무비", account="사무용품비", direction="지출")
        with self.connection() as conn:
            registration = conn.execute("""
                SELECT r.id FROM registration r WHERE r.status = '접수'
                    AND NOT EXISTS (SELECT 1 FROM payment p WHERE p.registration_id = r.id)
                    AND r.pledged >= 5000 LIMIT 1
            """).fetchone()
            svc.add_payment(conn, registration["id"], 5_000, paid_on="2030-02-06", memo="가상 행사 수입")
        fields = {"kind": "월", "period": "2030-02"}
        status, _, body = self.request("/accounting/close", fields)
        self.assertEqual(status, 422)
        self.assertIsNone(self.saved_close("2030-02"))
        self.assertIn('href="/ledger/close?date=2030-02-06"', body)
        self.assertIn('href="/ledger/close?date=2030-02-07"', body)
        self.assertIn("2건", body)
        self.daily_close("2030-02-06")
        self.daily_close("2030-02-07")
        result = self.get(self.save_close("2030-02"), "결산 완료")
        self.assertIn("43,000원", result)
        row = self.saved_close("2030-02")
        self.assertEqual(tuple(row[key] for key in ("income", "expense", "count", "carry_in", "carry_out")),
                         (55_000, 12_000, 3, 0, 43_000))
        self.assertEqual(self.request("/accounting/close", fields)[0], 422)
        with self.connection() as conn:
            events = conn.execute("SELECT actor_id, detail_json FROM audit_log WHERE action = 'accounting.close'").fetchall()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["actor_id"], self.user_ids["admin"])
        self.assertEqual(json.loads(events[0]["detail_json"])["after"]["income"], 55_000)

    def test_year_close_requires_closed_months_and_carries_balance(self):
        self.add_entry("2030-12-31", 60_000)
        self.daily_close("2030-12-31")
        self.save_close("2030-12")
        self.save_close("2030", kind="년")
        self.add_entry("2031-02-01", 40_000)
        self.add_entry("2031-12-31", 10_000, account="사무용품비", direction="지출")
        self.daily_close("2031-02-01")
        self.daily_close("2031-12-31")
        status, _, body = self.request("/accounting/close", {"kind": "년", "period": "2031"})
        self.assertEqual(status, 422)
        self.assertIn("2031-02 월 결산 확인", body)
        self.assertIn("2031-12 월 결산 확인", body)
        self.assertNotIn("2031-01 월 결산 확인", body)
        self.assertIsNone(self.saved_close("2031"))
        self.save_close("2031-02")
        self.save_close("2031-12")
        self.save_close("2031", kind="년")
        monthly, year = self.saved_close("2031-12"), self.saved_close("2031")
        self.assertEqual((monthly["carry_in"], monthly["carry_out"]), (100_000, 90_000))
        self.assertEqual(tuple(year[key] for key in ("income", "expense", "count", "carry_in", "carry_out")),
                         (40_000, 10_000, 2, 60_000, 90_000))
        month_reopen = f'/accounting/close/{monthly["id"]}/reopen'
        self.assertEqual(self.request(month_reopen, {"reason": "가상 연 결산 확인"})[0], 422)

    def test_reopen_requires_reason_admin_and_reclose_updates(self):
        day = "2032-02-01"
        self.add_entry(day, 50_000)
        self.daily_close(day)
        self.save_close("2032-02")
        original = self.saved_close("2032-02")
        reopen = f'/accounting/close/{original["id"]}/reopen'
        self.assertEqual(self.request(reopen, {"reason": " "})[0], 422)
        self.assertEqual(self.request(reopen, {"reason": "가상 권한 확인"}, self.as_user("clerk"))[0], 403)
        self.assertEqual(self.request(reopen, {"reason": "가상 권한 확인"}, self.as_user("viewer"))[0], 403)
        self.assertEqual(self.request("/accounting/close", {"kind": "월", "period": "2032-02"},
                                      self.as_user("clerk"))[0], 403)
        self.assertIsNone(self.saved_close("2032-02")["reopened_at"])
        self.add_entry("2032-02-29", 9_000)
        query = urlencode({"kind": "월", "period": "2032-02"})
        body = self.get(f"/accounting/close?{query}", "재결산 필요")
        self.assertIn("2032-02-29 일일 결산", body)
        reason = "가상 추가 거래 대조 <검토>"
        reopened_path = self.submit(reopen, {"reason": reason}, "period-reopened")
        self.assertIn("가상 추가 거래 대조 &lt;검토&gt;", self.get(reopened_path, "다시 열림"))
        self.assertEqual(self.saved_close("2032-02")["reopen_reason"], reason)
        self.assertEqual(self.request(reopen, {"reason": "가상 중복 요청"})[0], 422)
        self.daily_close("2032-02-29")
        self.save_close("2032-02")
        updated = self.saved_close("2032-02")
        self.assertEqual((updated["id"], updated["income"], updated["carry_out"], updated["count"]),
                         (original["id"], 59_000, 59_000, 2))
        self.assertIsNone(updated["reopened_at"])
        with self.connection() as conn:
            events = conn.execute("""SELECT action, actor_id, entity_id, detail_json FROM audit_log
                WHERE action IN ('accounting.close', 'accounting.reopen') ORDER BY id""").fetchall()
        self.assertEqual([event["action"] for event in events],
                         ["accounting.close", "accounting.reopen", "accounting.close"])
        for event in events:
            self.assertEqual((event["actor_id"], event["entity_id"]), (self.user_ids["admin"], updated["id"]))
            self.assertNotIn(reason, event["detail_json"])
        self.assertIn("reopened_at", json.loads(events[1]["detail_json"])["fields"])
        self.assertEqual(json.loads(events[2]["detail_json"])["before"]["income"], 50_000)

    def test_late_posting_blocks_carry_even_after_daily_close(self):
        self.add_entry("2033-03-04", 60_000)
        self.daily_close("2033-03-04")
        self.save_close("2033-03")
        self.save_close("2033-04")
        original = self.saved_close("2033-03")
        open_original = f'/accounting/close/{original["id"]}/reopen'
        self.assertEqual(self.request(open_original, {"reason": "가상 이후 결산 보호"})[0], 422)
        self.add_entry("2033-03-05", 20_000)
        self.daily_close("2033-03-05")
        status, _, body = self.request("/accounting/close", {"kind": "월", "period": "2033-05"})
        self.assertEqual(status, 422)
        self.assertIn("2033-03 월 결산 확인", body)
        self.assertIsNone(self.saved_close("2033-05"))
        later = self.saved_close("2033-04")
        self.submit(f'/accounting/close/{later["id"]}/reopen', {"reason": "가상 이월 재계산"}, "period-reopened")
        self.submit(open_original, {"reason": "가상 추가 거래 대조"}, "period-reopened")
        self.assertEqual(self.request("/accounting/close", {"kind": "월", "period": "2033-04"})[0], 422)
        self.save_close("2033-03")
        self.save_close("2033-04")
        self.assertEqual(self.saved_close("2033-04")["carry_in"], 80_000)

    def test_account_schedule_totals_match_ledger_by_level(self):
        self.add_entry("2030-02-06", 49_000)
        self.add_entry("2030-02-07", 61_000)
        self.add_entry("2030-02-07", 12_000, account="사무용품비", direction="지출")
        self.add_entry("2030-02-07", 99_000, deleted=True)
        self.add_entry("2030-03-01", 800_000)
        path = "/accounting/schedule?" + urlencode({"kind": "월", "period": "2030-02"})
        html = self.get(path, "계표 미리보기")
        self.assertIn('class="print-stack"', html)
        self.assertIn("<dt>총 세입</dt><dd>110,000원</dd>", html)
        self.assertIn("<dt>총 세출</dt><dd>12,000원</dd>", html)
        for level, account in (("관", "보시금"), ("항", "보시금 › 시주금"), ("목", "보시금 › 시주금 › 시주금")):
            self.assertIn(f"<td>{level}</td><td>{account}</td><td>110,000원</td>", html)
        self.assertNotIn("99,000원", html)
        self.assertNotIn("800,000원", html)
        with self.connection() as conn:
            root = next(row["id"] for row in svc.accounts(conn) if row["name"] == "보시금" and row["level"] == "관")
        scoped = self.get(path + f"&account_id={root}&show_balance=0&include_balance=1", "계표 미리보기")
        self.assertIn("<dt>총 세출</dt><dd>0원</dd>", scoped)
        self.assertNotIn("기간 증감", scoped)
        self.add_entry("2029-12-31", 15_000)
        with_balance = self.get(path + f"&account_id={root}&include_balance=1", "계표 미리보기")
        self.assertIn("<dt>잔고 합계</dt>", with_balance)
        self.assertIn("<dt>총 세입</dt><dd>110,000원</dd>", with_balance)

    def test_resolution_uses_saved_signer_presets(self):
        self.add_entry("2030-02-06", 49_000, "가상 보시")
        self.add_entry("2030-02-06", 11_000, "가상 사무비", account="사무용품비", direction="지출")
        path = "/accounting/resolution?" + urlencode({"kind": "월", "period": "2030-02", "payment_date": "2030-03-04"})
        names = {"report": "결의서", "proposer": "가상 발의", "organizer": "가상 <정리>", "author": "가상 작성"}
        self.assertEqual(self.request("/accounting/signers", names, self.as_user("viewer"))[0], 403)
        self.assertEqual(self.request("/accounting/signers", {**names, "author": "가" * 61})[0], 422)
        self.submit("/accounting/signers", names, "signers-saved")
        html = self.get(path, "수입·지출결의서 미리보기")
        self.assertIn("결제일자 2030-03-04", html)
        self.assertIn("<h2>수입결의서</h2>", html)
        self.assertIn("<h2>지출결의서</h2>", html)
        self.assertEqual(html.count("가상 &lt;정리&gt;"), 2)
        self.assertEqual(html.count("가상 발의"), 2)
        self.assertEqual(html.count("가상 작성"), 2)
        self.submit("/accounting/signers", {**names, "organizer": "가상 정정"}, "signers-saved")
        income_only = self.get(path + "&" + urlencode({"direction": "수입"}), "가상 정정")
        self.assertNotIn("가상 사무비", income_only)
        self.assertNotIn("가상 &lt;정리&gt;", income_only)
        with self.connection() as conn:
            rows = conn.execute("SELECT role_label, name FROM signer_preset ORDER BY ord").fetchall()
            audit = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'accounting.signers' ORDER BY id").fetchall()
        self.assertEqual([tuple(row) for row in rows], [("발의자", "가상 발의"), ("정리자", "가상 정정"), ("작성자", "가상 작성")])
        self.assertEqual(len(audit), 2)
        self.assertEqual(json.loads(audit[-1]["detail_json"])["related"]["changed_roles"], ["정리자"])
        self.assertNotIn("가상 정정", audit[-1]["detail_json"])

    def test_general_ledger_running_balance_excludes_deleted(self):
        self.add_entry("2030-01-31", 50_000)
        self.add_entry("2030-01-31", 920_000, deleted=True)
        account = self.add_entry("2030-02-07", 33_000, "가상 나중 입력")
        self.add_entry("2030-02-06", 3_000, "가상 이른 거래")
        self.add_entry("2030-02-06", 4_000, "가상 같은 날")
        self.add_entry("2030-02-07", 18_000, "가상 삭제 내역", deleted=True)
        self.add_entry("2030-02-06", 9_000, "가상 지출", account="사무용품비", direction="지출")
        path = "/accounting/general-ledger?" + urlencode({"kind": "월", "period": "2030-02"})
        html = self.get(path + f"&account_id={account}", "총계정원장 미리보기")
        self.assertNotIn("가상 삭제 내역", html)
        self.assertNotIn("가상 지출", html)
        # Seeded transactions precede the fictional test period. Compare changes to its actual opening.
        with self.connection() as conn:
            opening = svc.totals(svc.ledger_rows(conn, end="2030-01-31", account_id=account))["net"]
        positions = []
        for memo, amount, net in (("가상 이른 거래", 3_000, 3_000), ("가상 같은 날", 4_000, 7_000),
                                  ("가상 나중 입력", 33_000, 40_000)):
            positions.append(html.index(f"<td>{memo}</td><td>{amount:,}원</td><td>0원</td><td>{opening + net:,}원</td>"))
        self.assertEqual(positions, sorted(positions))
        unscoped = self.get(path, "가상 지출")
        self.assertIn("<td>가상 지출</td><td>0원</td><td>9,000원</td><td>-9,000원</td>", unscoped)

    def test_accounting_search_filters_closed_transaction_name_and_number(self):
        _, household_id, _ = self.household("가상 거래대주")
        with self.connection() as conn:
            number = svc.get_household(conn, household_id)["chukwon_no"]
        self.add_entry("2030-07-08", 60_000, "가상 결산 검색 결과", payer_name="가상 제출자", household_id=household_id)
        self.add_entry("2030-07-09", 50_000, "가상 미결산 검색 결과", payer_name="가상 제출자", household_id=household_id)
        self.daily_close("2030-07-08")
        path = "/accounting?" + urlencode({"kind": "월", "period": "2030-07", "name": "제출자", "chukwon_no": number})
        html = self.get(path, "가상 결산 검색 결과")
        self.assertNotIn("가상 미결산 검색 결과", html)
        self.assertNotIn("가상 결산 검색 결과", self.get(path + "0", "표시할 자료가 없습니다."))

    def test_accounting_period_validates_formats_and_dates(self):
        for kind, period in (("월", "2030-13"), ("년", "0000"), ("월", "2030-2"), ("일", "2030-02-30")):
            with self.subTest(kind=kind, period=period):
                fields = {"kind": kind, "period": period}
                self.assertEqual(self.request("/accounting/schedule?" + urlencode(fields))[0], 422)
                self.assertEqual(self.request("/accounting/close", fields)[0], 422)
        self.assertEqual(self.request("/accounting/close", {})[0], 422)
        self.get("/accounting/schedule?" + urlencode({"kind": "일", "period": "2032-02-29"}), "2032-02-29")
        self.get("/accounting/schedule?" + urlencode({"kind": "년", "period": "9999"}), "9999-12-31")

    def test_k24_walkthrough_labels_exist(self):
        from walkthroughs.scenarios.k24_accounting import LABELS

        self.assertTrue(LABELS)
        self.save_close("2040-12")
        rendered = {}
        for path, name, role in LABELS:
            with self.subTest(path=path, name=name):
                if path not in rendered:
                    status, _, html = self.request(path)
                    self.assertEqual(status, 200)
                    rendered[path] = FormHTML(html)
                page = rendered[path]
                if role:
                    self.assertIn(name, page.elements[role])
                else:
                    self.assertEqual(sum(page.labels[control.get("id")] == [name] for control in page.controls), 1)


if __name__ == "__main__":
    unittest.main()
