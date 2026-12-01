"""K19 staged donation selection, issue snapshots, and correction checks."""

from contextlib import closing
from datetime import date
from html import unescape
import json
import re
from unittest.mock import patch

from test_web import WebFixture, auth, db, svc


NEW = "/receipts/new"


class ReceiptSelectionHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def person(self, name="가상기부자"):
        with self.connection() as conn:
            return svc.create_household(conn, name, road_addr="가상 연꽃로 1")

    def donation(self, household, amount, on, *, memo="", payer="가상기부자", account="시주금"):
        with self.connection() as conn:
            account_id = conn.execute("SELECT id FROM account WHERE name = ? AND level = '목'", (account,)).fetchone()[0]
            return svc.add_ledger(
                conn, tx_date=on, direction="수입", account_id=account_id, amount=amount,
                household_id=household, memo=memo, payer_name=payer,
            )

    @staticmethod
    def hidden(html, name):
        return unescape(re.search(rf'name="{name}" value="([^"]*)"', html)[1])

    def review(self, household, mode, ids=(), **identity):
        fields = {
            "household": household, "year": 2026, "selection_mode": mode, "selection_stage": "review",
            "ledger_ids": list(ids), "donor_name": "가상기부자", "donor_addr": "가상 연꽃로 1",
            "donor_birth": "******-*******", **identity,
        }
        status, _, html = self.request(NEW, fields)
        self.assertEqual(status, 200, html)
        self.assertIn("내부 검토용", html)
        self.assertNotIn("일련번호", html)
        return {
            **fields, "selection_stage": "issue", "selection_confirmed": "1",
            "selection_token": self.hidden(html, "selection_token"),
        }, html

    def issue(self, fields):
        with patch.object(db, "today", return_value=date(2026, 11, 20)):
            location = self.submit(NEW, fields, "receipt-issued")
        return int(re.search(r"/receipts/([0-9]+)/print", location)[1]), location

    def assert_snapshot(self, receipt_id, expected, mode):
        with self.connection() as conn:
            rows = svc.receipt_items(conn, receipt_id)
            self.assertEqual({row["ledger_id"]: row["amount"] for row in rows}, expected)
            self.assertEqual(svc.get_receipt(conn, receipt_id)["total"], sum(expected.values()))
            audit = conn.execute("""
                SELECT detail_json FROM audit_log WHERE action='receipt_new' AND entity_id=?
            """, (receipt_id,)).fetchone()
            self.assertEqual(json.loads(audit["detail_json"])["related"]["selection_mode"], mode)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_current_office_review_stays_separate_from_issued_receipt_and_statement(self):
        household = self.person()
        donation = self.donation(household, 37000, "2026-04-01")
        _, empty = self.review(household, "per_item", [donation])
        office_panel = '<div class="receipt-office-review no-print">'
        empty_review = empty.split(office_panel, 1)[1].split("</section>", 1)[0]
        self.assertEqual(empty_review.count("미등록"), 2)
        self.assertNotIn("연화사", empty_review)

        status, _, _ = self.request("/admin/office", {
            "office_name": "가상 사찰 <설정>", "office_address": "가상 처음 사찰길",
            "office_phone": "02-000-9911",
        })
        self.assertEqual(status, 303)
        fields, reviewed = self.review(household, "per_item", [donation])
        context = reviewed.split(office_panel, 1)[1].split("</section>", 1)[0]
        self.assertIn("가상 사찰 &lt;설정&gt;", context)
        self.assertIn("가상 처음 사찰길", context)
        self.assertNotIn("02-000-9911", context)
        self.assertEqual(self.request(NEW, fields, headers=self.as_user("viewer"))[0], 403)
        receipt, location = self.issue(fields)
        statement_path = f"/receipts/statement?ids={receipt}"
        before = self.get(location, "연화사 시제품 · 견본").split("<article", 1)[1].split("</article>", 1)[0]
        self.assertNotIn("가상 처음 사찰길", before)
        statement = self.get(statement_path, "가상 처음 사찰길")
        self.assertIn(office_panel, statement)
        self.assertNotIn("가상 처음 사찰길", statement.split("<article", 1)[1])
        self.assertEqual(self.request(statement_path, headers=self.as_user("viewer"))[0], 403)

        status, _, _ = self.request("/admin/office", {"office_address": "가상 수정 사찰길"})
        self.assertEqual(status, 303)
        after = self.get(location, "연화사 시제품 · 견본").split("<article", 1)[1].split("</article>", 1)[0]
        self.assertEqual(before, after)
        amended_statement = self.get(statement_path, "가상 수정 사찰길")
        self.assertEqual(statement.split("<article", 1)[1], amended_statement.split("<article", 1)[1])
        with self.connection() as conn:
            member = svc.get_household(conn, household)["head_member_id"]
        member_form = self.get(f"/chukwon/{household}/member/{member}/receipt?year=2026", "가상 수정 사찰길")
        self.assertIn(office_panel, member_form)
        self.assertNotIn("02-000-9911", member_form)

    def test_per_item_review_is_internal_and_issues_actual_lines(self):
        household = self.person()
        early = self.donation(household, 12000, "2026-04-01", memo="가상 첫 거래")
        later = self.donation(household, 23000, "2026-05-01", memo="가상 둘째 거래")
        screen = self.get(f"{NEW}?household={household}&year=2026", "기부내용 표시 방식")
        for mode in ("개별 내역", "선택 내역 합계", "발급 가능 전체 합계"):
            self.assertIn(mode, screen)
        request, html = self.review(household, "per_item", [early, later])
        self.assertIn("가상 첫 거래", html)
        self.assertIn("가상 둘째 거래", html)
        self.assertNotIn("직인", html)
        self.assertNotIn("data-print-button", html)
        with self.connection() as conn:
            self.assertIsNone(conn.execute("SELECT id FROM receipt WHERE household_id=?", (household,)).fetchone())
        status, _, html = self.request(NEW, {**request, "selection_confirmed": ""})
        self.assertEqual(status, 422)
        self.assertIn("기부자 정보와 포함 내역을 확인해 주세요", html)
        receipt, location = self.issue(request)
        document = self.get(location, "35,000원").split("</article>", 1)[0]
        self.assertIn("12,000원", document)
        self.assertIn("23,000원", document)
        self.assertNotIn(">금전</td>", document)
        self.assert_snapshot(receipt, {early: 12000, later: 23000}, "per_item")

    def test_selected_total_scope_is_signed_and_kept_with_void_and_reissue(self):
        household = self.person()
        first = self.donation(household, 11000, "2026-04-01", memo="가상 선택 하나")
        second = self.donation(household, 24000, "2026-04-05", memo="가상 선택 둘",
                               payer="가상 별도 입금자")
        self.donation(household, 60000, "2026-04-07", memo="가상 선택 밖")
        request, html = self.review(household, "selected_total", [first, second])
        self.assertIn("납부자와 기부자가 다른 내역", html)
        self.assertIn("가상 선택 둘", html)
        self.assertNotIn("가상 선택 밖", html)
        for change in ({"selection_mode": "per_item"}, {"donor_addr": "가상 변경 주소"},
                       {"ledger_ids": [first]}, {"selection_token": "가" * 64}):
            self.assertEqual(self.request(NEW, {**request, **change})[0], 409)
        self.assertEqual(self.request(NEW, request, headers=self.as_user("clerk"))[0], 409)
        receipt, location = self.issue(request)
        html = self.get(location, "선택 내역 합계")
        document = html.split("</article>", 1)[0]
        self.assertIn("2026-04-01 ~ 2026-04-05", document)
        self.assertIn(">금전</td><td>35,000원</td>", document)
        self.assertNotIn("24,000원", document)
        self.assertIn("포함된 기부 내역", html)
        self.assertIn("24,000원", html)
        self.assert_snapshot(receipt, {first: 11000, second: 24000}, "selected_total")

        self.submit(f"/receipts/{receipt}/void", {"reason": "가상 금액 정정"}, "receipt-voided")
        with self.connection() as conn:
            original = svc.get_ledger(conn, second)
            svc.update_ledger(conn, second, **{**dict(original), "amount": 29000})
        request, _ = self.review(household, "selected_total", [first, second])
        second_receipt, location = self.issue(request)
        self.assert_snapshot(second_receipt, {first: 11000, second: 29000}, "selected_total")
        self.assertIn(">금전</td><td>40,000원</td>", self.get(location, "선택 내역 합계"))
        old = self.get(f"/receipts/{receipt}/print", "가상 금액 정정")
        self.assertIn(">금전</td><td>35,000원</td>", old)
        self.assertIn('class="void-watermark">취소', old)
        self.assert_snapshot(receipt, {first: 11000, second: 24000}, "selected_total")

    def test_all_eligible_rechecks_scope_and_excludes_invalid_rows(self):
        household = self.person()
        other = self.person("가상별도축원")
        first = self.donation(household, 13000, "2026-08-01", memo="가상 포함 첫째")
        second = self.donation(household, 25000, "2026-08-02", memo="가상 포함 둘째")
        self.donation(household, 64000, "2026-08-03", memo="가상 제외 회비", account="기도")
        self.donation(other, 65000, "2026-08-03", memo="가상 제외 별도 축원")
        self.donation(household, 66000, "2025-08-03", memo="가상 제외 이전 연도")
        used = self.donation(household, 67000, "2026-08-03", memo="가상 이미 발급")
        with self.connection() as conn:
            old = svc.issue_receipt(conn, household, 2026, [used], donor_name="가상기부자")
        self.get(f"/receipts/{old}/print", "67,000원")

        request, html = self.review(household, "all_eligible", [])
        for excluded in ("가상 제외 회비", "가상 제외 별도 축원", "가상 제외 이전 연도", "가상 이미 발급"):
            self.assertNotIn(excluded, html)
        self.assertIn(">금전</td><td>38,000원</td>", html)
        self.assertNotIn('name="ledger_ids"', html)
        self.assertEqual(self.request(NEW, {**request, "selection_token": ""})[0], 409)
        newcomer = self.donation(household, 14000, "2026-08-04", memo="가상 새로 포함")
        status, _, html = self.request(NEW, request)
        self.assertEqual(status, 409)
        self.assertIn("다시 검토해 주세요", html)
        request, html = self.review(household, "all_eligible", [used])
        self.assertIn("가상 새로 포함", html)
        self.assertNotIn("가상 이미 발급", html)
        receipt, location = self.issue(request)
        self.assertIn(">금전</td><td>52,000원</td>", self.get(location, "발급 가능 전체 합계"))
        self.assert_snapshot(receipt, {first: 13000, second: 25000, newcomer: 14000}, "all_eligible")
