"""메모리 SQLite에서 핵심 업무 규칙과 데이터 일관성을 확인한다."""

from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kumgang import db, seed, services as svc


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        self.addCleanup(self.conn.close)
        db.init(self.conn)
        seed.seed(self.conn, today=date(2026, 11, 20))
        self.day = "2026-10-02"
        self.household_id = svc.create_household(self.conn, "문연우", mobile="010-0000-8080",
                                                zipcode="00808", road_addr="가상시 연꽃로 808")
        self.head_id = svc.get_household(self.conn, self.household_id)["head_member_id"]
        self.event = svc.events(self.conn, 2026, "인등행사")[0]
        self.slots = [row for row in svc.lamp_slots(self.conn, self.event["id"]) if not row["registration_id"]]

    def account(self, name):
        row = self.conn.execute("SELECT id FROM account WHERE level = '목' AND name = ?", (name,)).fetchone()
        return row["id"]

    def ledger(self, direction="수입", amount=120_000, **changes):
        default = {
            "direction": direction, "amount": amount, "tx_date": self.day,
            "account_id": self.account("시주금" if direction == "수입" else "공과금"),
            "household_id": self.household_id,
            "payer_name": "문연우",
        }
        return svc.add_ledger(self.conn, **{**default, **changes})

    def registration(self, slot=None, **changes):
        default = {
            "member_ids": (self.head_id,), "slot_id": self.slots[0]["id"] if slot is None else slot,
            "created_on": self.day, "pledged": 100_000,
        }
        return svc.create_registration(self.conn, self.event["id"], self.household_id, **{**default, **changes})

    def test_seed_totals_and_idempotence(self):
        count = self.conn.execute("SELECT count(*) FROM household").fetchone()[0]
        self.assertEqual(count, 26)
        self.assertFalse(seed.seed(self.conn))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM household").fetchone()[0], count)
        self.assertGreaterEqual(self.conn.execute("SELECT count(*) FROM member").fetchone()[0], 60)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM spirit").fetchone()[0], 15)
        self.assertEqual(len(svc.lamp_slots(self.conn, self.event["id"])), 108)
        self.assertFalse(self.conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_household_search_by_family_spirit_phone_and_address(self):
        svc.save_member(self.conn, self.household_id, name="윤초연", relation="배우자", mobile="010-0000-8111")
        svc.save_member(self.conn, self.household_id, name="문은솔", relation="자녀")
        spirit_id = svc.save_spirit(self.conn, self.household_id, name="문백송", bokwi_member_id=self.head_id)
        self.assertTrue(spirit_id)
        self.assertEqual(len(svc.members(self.conn, self.household_id)), 3)
        for term, field, partial in (
            ("초연", "성명", True), ("백송", "영가명", True),
            ("010-0000-8111", "전화", False), ("연꽃로 808", "주소", True), ("26", "축원번호", False),
        ):
            with self.subTest(field=field):
                self.assertIn(self.household_id, [row["id"] for row in svc.search_households(self.conn, term, field, partial)])
        self.assertFalse(svc.search_households(self.conn, "초연", "성명", False))

    def test_reassign_head_and_cascade_delete_unregistered_household(self):
        second = svc.save_member(self.conn, self.household_id, name="박연우", relation="배우자")
        spirit_id = svc.save_spirit(self.conn, self.household_id, name="문백송", bokwi_member_id=self.head_id)
        with self.assertRaisesRegex(svc.RuleError, "대주를 변경"):
            svc.delete_member(self.conn, self.household_id, self.head_id)
        svc.change_head(self.conn, self.household_id, second)
        with self.assertRaisesRegex(svc.RuleError, "복위를 먼저 변경"):
            svc.delete_member(self.conn, self.household_id, self.head_id)
        svc.save_spirit(self.conn, self.household_id, spirit_id, bokwi_member_id=second)
        svc.delete_member(self.conn, self.household_id, self.head_id)
        self.assertEqual(svc.get_spirit(self.conn, self.household_id, spirit_id)["bokwi_member_id"], second)
        svc.delete_household(self.conn, self.household_id)
        self.assertEqual(svc.members(self.conn, self.household_id), [])
        self.assertEqual(svc.spirits(self.conn, self.household_id), [])
        self.assertFalse(self.conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_delete_blocked_when_active_registration_exists(self):
        self.registration()
        with self.assertRaisesRegex(svc.RuleError, "진행 중인 행사 접수"):
            svc.delete_household(self.conn, self.household_id)

    def test_event_category_validation_rejects_unknown_category(self):
        with self.assertRaisesRegex(svc.RuleError, "행사분류"):
            svc.save_event(self.conn, year=2026, category="기타", name="미등록 분류")

    def test_resize_event_keeps_registered_slot_and_rejects_shrinking(self):
        reg_id = self.registration(self.slots[-1]["id"])
        with self.assertRaisesRegex(svc.RuleError, "이미 배정된 등 위치"):
            svc.save_event(self.conn, self.event["id"], lamp_count=107)
        svc.save_event(self.conn, self.event["id"], lamp_count=110, location_prefix="연화 법당")
        record = svc.get_registration(self.conn, reg_id)
        self.assertEqual(record["slot_id"], self.slots[-1]["id"])
        self.assertIn("연화 법당", record["location_label"])
        self.assertEqual(len(svc.lamp_slots(self.conn, self.event["id"])), 110)

    def test_lamp_assignment_rejects_duplicate_slot(self):
        reg_id = self.registration()
        self.assertEqual(svc.get_registration(self.conn, reg_id)["slot_id"], self.slots[0]["id"])
        with self.assertRaisesRegex(svc.RuleError, "이미 배정된 등 위치"):
            self.registration()
        svc.change_lamp_slot(self.conn, reg_id, self.slots[1]["id"])
        self.assertEqual(svc.get_registration(self.conn, reg_id)["slot_id"], self.slots[1]["id"])
        self.assertTrue(self.registration())

    def test_general_registration_can_include_family_and_spirit(self):
        event = svc.events(self.conn, 2026, "일반행사")[0]
        spirit = svc.save_spirit(self.conn, self.household_id, name="문별송", bokwi_member_id=self.head_id)
        reg = svc.create_registration(
            self.conn, event["id"], self.household_id, member_ids=(self.head_id,),
            spirit_ids=(spirit,), created_on=self.day,
        )
        self.assertEqual([p["kind"] for p in svc.participants(self.conn, reg)], ["가족", "영가"])
        count = svc.events(self.conn, 2026, "일반행사")[0]["member_count"]
        self.assertEqual(count, event["member_count"] + 2)
        with self.assertRaisesRegex(svc.RuleError, "동참 중인 영가"):
            svc.delete_spirit(self.conn, self.household_id, spirit)

    def test_registration_rejects_person_or_slot_from_another_record(self):
        outside = svc.get_household(self.conn, 1)["head_member_id"]
        with self.assertRaisesRegex(svc.NotFound, "이 축원의 가족"):
            self.registration(member_ids=(outside,))
        other_event = svc.events(self.conn, 2026, "연등행사")[0]
        outside_slot = svc.lamp_slots(self.conn, other_event["id"])[0]["id"]
        with self.assertRaisesRegex(svc.RuleError, "선택한 행사"):
            self.registration(outside_slot)

    def test_partial_and_later_payment_synchronize_ledger_and_balance(self):
        reg_id = self.registration(initial_amount=30_000)
        first = svc.get_registration(self.conn, reg_id)
        self.assertEqual((first["outstanding"], first["payment_status"]), (70_000, "미수"))
        with self.assertRaisesRegex(svc.RuleError, "미납금을 초과"):
            svc.add_payment(self.conn, reg_id, 70_001, paid_on=self.day)
        svc.add_payment(self.conn, reg_id, 70_000, paid_on=self.day, method="카드")
        paid = svc.get_registration(self.conn, reg_id)
        self.assertEqual((paid["outstanding"], paid["payment_status"]), (0, "완납"))
        rows = svc.ledger_rows(self.conn, self.day, self.day, direction="수입", household_id=self.household_id)
        self.assertEqual(sorted(row["amount"] for row in rows), [30_000, 70_000])
        self.assertTrue(all(row["linked_registration_id"] == reg_id for row in rows))

    def test_initial_payment_failure_rolls_back_registration_and_slot(self):
        self.ledger()
        svc.close_day(self.conn, self.day)
        with self.assertRaisesRegex(svc.RuleError, "결산된 날짜"):
            self.registration(initial_amount=30_000)
        self.assertFalse(svc.registrations(self.conn, household_id=self.household_id))
        self.assertTrue(self.registration())

    def test_daily_close_uses_integer_totals_and_makes_rows_immutable(self):
        income = self.ledger(amount=120_000)
        expense = self.ledger(direction="지출", amount=40_000)
        deleted = self.ledger(amount=777)
        svc.delete_ledger(self.conn, deleted)
        expected = {"income": 120_000, "expense": 40_000, "net": 80_000, "count": 2}
        self.assertEqual(svc.close_day(self.conn, self.day, "연화 종무원"), expected)
        snapshot = svc.get_close(self.conn, self.day)
        self.assertEqual({key: snapshot[key] for key in expected}, expected)
        self.assertEqual(svc.get_ledger(self.conn, expense)["status"], "결산")
        with self.assertRaisesRegex(svc.RuleError, svc.CLOSED_ERROR):
            svc.update_ledger(self.conn, income, memo="마감 후 수정 시도")
        with self.assertRaisesRegex(svc.RuleError, svc.CLOSED_ERROR):
            svc.delete_ledger(self.conn, expense)
        for action in (lambda: svc.close_day(self.conn, self.day),
                       lambda: self.ledger(), lambda: svc.restore_ledger(self.conn, deleted)):
            with self.assertRaisesRegex(svc.RuleError, "결산된 날짜"):
                action()

    def test_soft_delete_and_restore_unclosed_row(self):
        ledger_id = self.ledger()
        svc.delete_ledger(self.conn, ledger_id)
        self.assertTrue(svc.get_ledger(self.conn, ledger_id)["deleted_at"])
        self.assertEqual(svc.ledger_rows(self.conn, self.day, self.day), [])
        deleted_rows = svc.ledger_rows(self.conn, self.day, self.day, status="삭제")
        self.assertEqual([row["id"] for row in deleted_rows], [ledger_id])
        svc.restore_ledger(self.conn, ledger_id)
        restored = svc.get_ledger(self.conn, ledger_id)
        self.assertEqual(restored["status"], "미결산")
        self.assertIsNone(restored["deleted_at"])

    def test_linked_payment_changes_follow_ledger_and_restore_checks_balance(self):
        reg_id = self.registration(initial_amount=30_000)
        ledger_id = svc.payments(self.conn, reg_id)[0]["ledger_id"]
        svc.update_ledger(self.conn, ledger_id, amount=25_000, method="카드", memo="금액 수정")
        self.assertEqual(svc.payments(self.conn, reg_id)[0]["method"], "카드")
        self.assertEqual(svc.get_registration(self.conn, reg_id)["outstanding"], 75_000)
        svc.delete_ledger(self.conn, ledger_id)
        self.assertEqual(svc.get_registration(self.conn, reg_id)["outstanding"], 100_000)
        svc.add_payment(self.conn, reg_id, 90_000, paid_on=self.day)
        with self.assertRaisesRegex(svc.RuleError, "변경 후 입금액이 동참금을 초과"):
            svc.restore_ledger(self.conn, ledger_id)
        self.assertEqual(svc.get_ledger(self.conn, ledger_id)["status"], "삭제")

    def test_report_bounds_and_account_subtree(self):
        self.assertEqual(svc.period_bounds("월", "2024-02-03"), ("2024-02-01", "2024-02-29"))
        self.assertEqual(svc.period_bounds("년", self.day), ("2026-01-01", "2026-12-31"))
        self.assertEqual(svc.period_bounds("일", self.day), (self.day, self.day))
        self.assertEqual(svc.period_bounds("기간", self.day, "2026-10-03"), (self.day, "2026-10-03"))
        self.ledger()
        self.ledger(direction="지출")
        root = self.conn.execute("SELECT id FROM account WHERE level = '관' AND name = '보시금'").fetchone()[0]
        self.assertEqual([row["account_name"] for row in svc.ledger_rows(
            self.conn, self.day, self.day, account_id=root)], ["시주금"])

    def test_receipt_accepts_unclosed_and_closed_income_only_once(self):
        open_income = self.ledger(tx_date="2026-10-04")
        closed_income = self.ledger()
        svc.close_day(self.conn, self.day)
        receipt_id = svc.issue_receipt(self.conn, self.household_id, 2026, (open_income, closed_income),
                                       issued_on=self.day)
        receipt = self.conn.execute("SELECT * FROM receipt WHERE id = ?", (receipt_id,)).fetchone()
        self.assertEqual((receipt["receipt_no"], receipt["total"], receipt["donor_addr"]),
                         ("2026-0001", 240_000, "가상시 연꽃로 808"))
        with self.assertRaisesRegex(svc.RuleError, "이미 영수증"):
            svc.issue_receipt(self.conn, self.household_id, 2026, (open_income,))
        with self.assertRaisesRegex(svc.RuleError, "사용된 내역"):
            svc.delete_ledger(self.conn, open_income)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM receipt").fetchone()[0], 1)

    def test_receipt_rejects_other_household_year_expense_and_deleted(self):
        invalid_rows = [
            self.ledger(household_id=1),
            self.ledger(tx_date="2025-10-02"),
            self.ledger(direction="지출"),
            self.ledger(),
        ]
        svc.delete_ledger(self.conn, invalid_rows[-1])
        for ledger_id in invalid_rows:
            with self.subTest(ledger_id=ledger_id), self.assertRaisesRegex(svc.RuleError, "유효한 수입"):
                svc.issue_receipt(self.conn, self.household_id, 2026, (ledger_id,))
        self.assertFalse(self.conn.execute("SELECT * FROM receipt").fetchall())


if __name__ == "__main__":
    unittest.main()
