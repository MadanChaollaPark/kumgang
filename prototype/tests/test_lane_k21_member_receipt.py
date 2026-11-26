"""가족 개인 기부금영수증의 HTTP 발급, 정정, 권한과 화면 계약."""

from contextlib import closing
import json
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

from test_round3 import FormHTML, donor_review
from test_web import WebFixture, db, svc


SCENARIO = Path(__file__).resolve().parents[2] / "walkthroughs/scenarios/k21_member_receipt.py"


class MemberReceiptTests(WebFixture):
    in_process = True
    day = "2026-10-20"
    donor = "가상봄나리"
    address = "가상시 연꽃로 600"

    def setUp(self):
        super().setUp()
        self.family_path, self.household_id, _ = self.household("가상별가람")
        self.submit(f"{self.family_path}/member/new", {"name": self.donor, "relation": "배우자", "calendar": "양"},
                    "member-saved")
        with self.connection() as conn:
            member = next(row for row in svc.members(conn, self.household_id) if row["name"] == self.donor)
        self.member_id = member["id"]
        self.issue_path = f"{self.family_path}/member/{self.member_id}/receipt"
        self.history = f"/receipts?household={self.household_id}"

    def connection(self):
        return closing(db.connect(self.db_path))

    def add_income(self, *, payer=None, account="시주금", amount=50_000, household_id=None, day=None):
        with self.connection() as conn:
            account_id = conn.execute("SELECT id FROM account WHERE level = '목' AND name = ?", (account,)).fetchone()[0]
            return svc.add_ledger(
                conn, tx_date=day or self.day, direction="수입", account_id=account_id, amount=amount,
                household_id=household_id or self.household_id, payer_name=self.donor if payer is None else payer,
                memo="가상 시주",
            )

    def fields(self, *ledger_ids, **overrides):
        return {"year": "2026", "ledger_ids": ledger_ids, **overrides}

    def issue(self, *ledger_ids, **overrides):
        location = self.submit(self.issue_path, self.fields(*ledger_ids, **overrides), "member-receipt-issued")
        receipt_id = int(location.split("/")[2])
        return receipt_id, location.split("?")[0]

    def test_member_receipt_prefills_member_and_household_fields(self):
        ledger_id = self.add_income()
        self.add_income(account="기도")
        self.add_income(day="2025-10-20")
        family = self.get(self.family_path, "가족사항")
        self.assertIn(f'href="{self.issue_path}"', family)
        body = self.get(self.issue_path, "개인 기부금영수증 발급")
        self.assertIn(f'value="{db.today().year}"', body)
        body = self.get(f"{self.issue_path}?year=2026", "가상 시주")
        form = FormHTML(body)
        controls = {row["name"]: row for row in form.controls}
        self.assertEqual(controls["donor_name"]["value"], self.donor)
        self.assertIn("readonly", controls["donor_name"])
        self.assertEqual(controls["donor_addr"]["value"], self.address)
        self.assertEqual(controls["donation_class"]["value"], "종교단체 기부금")
        self.assertEqual([row["value"] for row in form.controls if row["name"] == "ledger_ids"], [str(ledger_id)])
        self.assertNotIn("checked", controls["ledger_ids"])
        status, _, _ = self.request(self.issue_path, self.fields(ledger_id, donation_class=" "))
        self.assertEqual(status, 422)

    def test_member_receipt_issue_links_member_and_ledger_lines(self):
        first, second = self.add_income(), self.add_income(amount=24_500)
        edited_class = "가상 기부 유형"
        receipt_id, _ = self.issue(first, second, donor_name="가상다른사람", donation_class=edited_class)
        with self.connection() as conn:
            row = svc.get_receipt(conn, receipt_id)
            self.assertEqual((row["member_id"], row["household_id"], row["donor_name"], row["donor_addr"],
                              row["donation_class"], row["total"]),
                             (self.member_id, self.household_id, self.donor, self.address, edited_class, 74_500))
            self.assertEqual([r["ledger_id"] for r in svc.receipt_items(conn, receipt_id)], [first, second])
            audit = conn.execute("SELECT * FROM audit_log WHERE action = 'member_receipt.issue'").fetchone()
            self.assertEqual((audit["actor_id"], audit["entity_id"]), (self.user_ids["admin"], receipt_id))
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail["related"], {"household": self.household_id, "member": self.member_id,
                                                "ledger": [first, second]})
            for identifying_value in (self.donor, self.address, edited_class):
                self.assertNotIn(identifying_value, audit["detail_json"])
        status, _, body = self.request(self.issue_path, self.fields(first, second))
        self.assertEqual(status, 422)
        self.assertIn("이미 영수증에 포함된 내역", body)

    def test_member_receipt_payer_mismatch_requires_review(self):
        ledger_id = self.add_income(payer="가상대리납부")
        status, _, body = self.request(self.issue_path, self.fields(ledger_id, donor_confirmed="1"))
        self.assertEqual(status, 422)
        self.assertIn("납부자와 기부자가 다른 내역을 확인해 주세요", body)
        self.assertIn("가상대리납부", body)
        token = donor_review(body)
        # Even a same-name family member requires their own confirmation.
        self.submit(f"{self.family_path}/member/new", {"name": self.donor, "relation": "자녀", "calendar": "양"},
                    "member-saved")
        with self.connection() as conn:
            other_id = max(row["id"] for row in svc.members(conn, self.household_id))
        status, _, _ = self.request(f"{self.family_path}/member/{other_id}/receipt",
                                    self.fields(ledger_id, donor_confirmed="1", donor_review=token))
        self.assertEqual(status, 422)

        status, _, body = self.request(
            self.issue_path, self.fields(ledger_id, donor_confirmed="1", donor_review=token,
                                         donor_addr="가상시 정정길 22", donation_class="가상 기부 유형"))
        self.assertEqual(status, 422)
        self.assertNotEqual(donor_review(body), token)
        with self.connection() as conn:
            self.assertEqual(svc.receipts(conn, self.household_id), [])
        receipt_id, _ = self.issue(ledger_id, donor_confirmed="1", donor_review=donor_review(body),
                                   donor_addr="가상시 정정길 22", donation_class="가상 기부 유형")
        with self.connection() as conn:
            self.assertEqual(svc.get_receipt(conn, receipt_id)["donor_addr"], "가상시 정정길 22")

    def test_member_receipt_print_shows_two_labelled_copies(self):
        _, path = self.issue(self.add_income(), donation_class="<가상유형>")
        body = self.get(path, "개인 기부금영수증 미리보기")
        self.assertEqual(body.count('<article class="print-paper receipt-sheet"'), 2)
        for text in ("기부자용", "보관용"):
            self.assertIn(f'aria-label="{text}"', body)
        for text in (self.donor, self.address, "<strong>50,000원</strong>", "(직인)", "&lt;가상유형&gt;"):
            self.assertEqual(body.count(text), 2)
        self.assertNotIn("<가상유형>", body)
        self.assertIn("data-print-button", body)

    def test_member_receipt_void_and_reissue_through_core_history(self):
        ledger_id = self.add_income()
        first_id, print_path = self.issue(ledger_id)
        with self.connection() as conn:
            old = svc.get_receipt(conn, first_id)
        history = self.get(self.history, old["receipt_no"])
        self.assertIn(f'href="/receipts/{first_id}/print"', history)
        status, _, _ = self.request(f"/receipts/{first_id}/void", {"reason": ""})
        self.assertEqual(status, 422)
        self.submit(f"/receipts/{first_id}/void", {"reason": "가상 발급 정정"}, "receipt-voided")
        canceled = self.get(print_path, "가상 발급 정정")
        self.assertEqual(canceled.count('class="void-watermark">취소'), 2)
        self.assertIn('class="print-stack no-print"', canceled)
        self.assertIn("data-print-button autofocus disabled", canceled)

        second_id, _ = self.issue(ledger_id, donation_class="가상 정정 유형")
        with self.connection() as conn:
            first, second = [svc.get_receipt(conn, i) for i in (first_id, second_id)]
            self.assertIsNotNone(first["voided_at"])
            self.assertIsNone(second["voided_at"])
            self.assertNotEqual(first["receipt_no"], second["receipt_no"])
            self.assertEqual((second["member_id"], second["donation_class"]), (self.member_id, "가상 정정 유형"))
            self.assertEqual(svc.receipt_items(conn, second_id)[0]["ledger_id"], ledger_id)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='receipt_void'").fetchone()[0], 1)
        history = self.get(self.history, first["receipt_no"])
        self.assertIn(second["receipt_no"], history)

    def test_member_receipt_rejects_member_of_other_household(self):
        other_path, household_id, _ = self.household("가상다른세대")
        ledger_id = self.add_income(household_id=household_id)
        crossed_path = f"{other_path}/member/{self.member_id}/receipt"
        for fields in (None, self.fields(ledger_id)):
            with self.subTest(fields=fields):
                self.assertEqual(self.request(crossed_path, fields)[0], 404)
        self.assertEqual(self.request(self.issue_path, self.fields(ledger_id))[0], 422)

    def test_member_receipt_role_denials_and_audit_rollback(self):
        ledger_id = self.add_income()
        viewer = self.as_user("viewer")
        self.assertEqual(self.request(self.issue_path, headers=viewer)[0], 403)
        self.assertEqual(self.request(self.issue_path, self.fields(ledger_id), headers=viewer)[0], 403)
        with patch("kumgang.auth.audit", side_effect=svc.RuleError("가상 감사 오류")):
            self.assertEqual(self.request(self.issue_path, self.fields(ledger_id))[0], 422)
        with self.connection() as conn:
            self.assertEqual(svc.receipts(conn, self.household_id), [])
            self.assertEqual(len(svc.eligible_donations(conn, self.household_id, 2026)), 1)
            denials = conn.execute("SELECT * FROM audit_log WHERE action='access.denied'").fetchall()
            self.assertEqual([row["actor_id"] for row in denials], [self.user_ids["viewer"]] * 2)
        status, headers, _ = self.request(self.issue_path, self.fields(ledger_id), headers=self.as_user("clerk"))
        self.assertEqual(status, 303)
        self.assertIn("/member-receipts/", headers["Location"])
        self.assertEqual(self.request(headers["Location"], headers=viewer)[0], 403)

    def test_k21_walkthrough_labels_exist(self):
        ledger_id = self.add_income(payer="가상대리납부")
        status, _, review = self.request(self.issue_path, self.fields(ledger_id))
        self.assertEqual(status, 422)
        form_path = f"{self.issue_path}?year=2026"
        rendered = {form_path: FormHTML(self.get(form_path, "개인 기부금영수증 발급")),
                    self.issue_path + "#review": FormHTML(review)}
        receipt_id, print_path = self.issue(ledger_id, donor_confirmed="1", donor_review=donor_review(review))
        with self.connection() as conn:
            receipt_no = svc.get_receipt(conn, receipt_id)["receipt_no"]
        fixture = dict(family=self.family_path, issue=self.issue_path, form=form_path, print=print_path,
                       history=self.history, core=f"/receipts/{receipt_id}/print", year=2026,
                       day=self.day, ledger_id=ledger_id, donor=self.donor, receipt_no=receipt_no)
        for path, label, role in run_path(str(SCENARIO))["LABELS"]:
            path, label = path.format(**fixture), label.format(**fixture)
            with self.subTest(path=path, label=label):
                if path not in rendered:
                    rendered[path] = FormHTML(self.get(path, label))
                html = rendered[path]
                if role:
                    self.assertIn(label, html.elements[role])
                else:
                    controls = [control for control in html.controls if html.labels[control.get("id")] == [label]]
                    self.assertEqual(len(controls), 1)
