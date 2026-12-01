from contextlib import closing
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from test_memorial_archive import HiddenFields
from test_web import WebFixture, auth, db, svc
from kumgang import bank_receipt
from kumgang.services import RuleError


RECEIPT_TEXT = """
즉시이체 2024.05.21 출금계좌번호 (가상)
수수료 500원  출금금액 26,000원
입금계좌번호 (가상)  이체금액 26,000원
농협 인터넷뱅킹
"""


class BankLayout(unittest.TestCase):
    def test_keeps_explicit_withdrawal_and_separate_fee(self):
        receipt = bank_receipt.parse_text(RECEIPT_TEXT)
        self.assertEqual(receipt, bank_receipt.TransferProof("2024-05-21", 26000, 500, 26000))
        self.assertFalse(receipt.reconciles)
        with self.assertRaisesRegex(RuleError, "거래 날짜"):
            bank_receipt.parse_text(RECEIPT_TEXT.replace("2024.05.21", "2024.05.21 2024.05.22"))
        with self.assertRaisesRegex(RuleError, "수수료"):
            bank_receipt.parse_text(RECEIPT_TEXT.replace("수수료 500원", ""))


class BankEvidenceHTTP(WebFixture):
    in_process = True

    @staticmethod
    def fields_from(body):
        parsed = HiddenFields()
        parsed.feed(body)
        return parsed.fields

    def posted_draft(self):
        base = "/ledger/bank-evidence"
        proof = bank_receipt.parse_text(RECEIPT_TEXT)
        with patch("kumgang.bank_receipt.parse_pdf", side_effect=lambda raw: (sha256(raw).hexdigest(), proof)):
            status, _, review = self.upload("synthetic.pdf", b"fictional PDF fixture", path=base)
            self.assertEqual(status, 200)
            path = self.submit(base, self.fields_from(review), "bank-evidence-saved").split("?")[0]
        with closing(db.connect(self.db_path)) as conn:
            account = conn.execute("SELECT id FROM account WHERE direction = '지출' AND level = '목'").fetchone()[0]
        detail = self.get(path, "지출 초안")
        self.submit(path, self.fields_from(detail) | {"checked": "1", "account_id": account, "method": "통장1"},
                    "bank-evidence-posted")
        with closing(db.connect(self.db_path)) as conn:
            proof_id, ledger = conn.execute("SELECT id, ledger_id FROM bank_evidence").fetchone()
            unrelated = svc.add_ledger(conn, tx_date=proof.date, direction="지출", account_id=account, amount=2000)
        return path, proof_id, ledger, unrelated

    def review_move(self, destination, *ledger_ids):
        status, _, body = self.request("/ledger/selected", {"stage": "preview", "operation": "date",
                                                           "destination": destination, "ledger_ids": ledger_ids})
        self.assertEqual(status, 200, body)
        return self.fields_from(body) | {"checked": "1"}, body

    def test_batch_date_move_reconciles_proof_and_current_ledger_dates(self):
        path, proof_id, ledger, unrelated = self.posted_draft()
        proof_day, moved_day = "2024-05-21", "2024-05-22"
        mismatch = "증빙 거래일과 장부 거래일이 다릅니다."
        initial = self.get(path, "현재 장부 거래일")
        self.assertNotIn(mismatch, initial)
        fields, review = self.review_move(moved_day, ledger, unrelated)
        for label in ("증빙 거래일", "현재 장부 거래일", "변경할 장부 거래일", "이체 증빙 날짜 비교"):
            self.assertIn(label, review)
        self.assertIn(f"<td>{proof_day}</td><td>{proof_day}</td><td>{moved_day}</td>", review)
        self.assertIn('name="proof_checked"', review)
        status, _, repeated = self.request("/ledger/selected", fields)
        self.assertEqual(status, 422)
        self.assertIn("증빙 거래일과 변경할 장부 거래일의 차이를 확인해 주세요", repeated)
        self.assertIn('name="proof_checked"', repeated)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual([svc.get_ledger(conn, key)["tx_date"] for key in (ledger, unrelated)],
                             [proof_day, proof_day])
            self.assertIsNone(conn.execute("SELECT id FROM audit_log WHERE action = 'ledger_batch.review'").fetchone())
        self.submit("/ledger/selected", fields | {"proof_checked": "1"}, "ledger-batch-dated")
        for endpoint in (path, "/ledger/bank-evidence"):
            result = self.get(endpoint, mismatch)
            self.assertIn("현재 장부 거래일", result)
            self.assertIn(proof_day, result)
            self.assertIn(moved_day, result)

        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(bank_receipt.draft(conn, proof_id)["tx_date"], proof_day)
            self.assertEqual([svc.get_ledger(conn, key)["tx_date"] for key in (ledger, unrelated)],
                             [moved_day, moved_day])
            audit = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'ledger_batch.review'").fetchone()[0]
            self.assertEqual(json.loads(audit)["related"]["different_bank_evidence_dates_confirmed"], [proof_id])
            self.assertIsNone(auth.verify_audit_chain(conn))

        align, review = self.review_move(proof_day, ledger)
        self.assertNotIn('name="proof_checked"', review)
        self.submit("/ledger/selected", align, "ledger-batch-dated")
        self.assertNotIn(mismatch, self.get(path, "현재 장부 거래일"))

    def test_batch_date_confirmation_rejects_proof_link_changed_after_review(self):
        _, proof_id, ledger, unrelated = self.posted_draft()
        fields, _ = self.review_move("2024-05-22", ledger, unrelated)
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("UPDATE bank_evidence SET ledger_id = ? WHERE id = ?", (unrelated, proof_id))
        status, _, body = self.request("/ledger/selected", fields | {"proof_checked": "1"})
        self.assertEqual(status, 409)
        self.assertIn("연결 정보가 바뀌었습니다", body)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual([svc.get_ledger(conn, key)["tx_date"] for key in (ledger, unrelated)],
                             ["2024-05-21", "2024-05-21"])
            self.assertIsNone(conn.execute("SELECT id FROM audit_log WHERE action = 'ledger_batch.review'").fetchone())

    def test_stage_deduplicate_and_record_explicit_withdrawal_after_review(self):
        base = "/ledger/bank-evidence"
        proof = bank_receipt.parse_text(RECEIPT_TEXT)
        sample = b"fictional PDF fixture"
        with patch("kumgang.bank_receipt.parse_pdf", side_effect=lambda raw: (sha256(raw).hexdigest(), proof)):
            viewer = {"Cookie": self.login_as("viewer")}
            self.assertEqual(self.upload("sample.pdf", sample, viewer, path=base)[0], 403)
            status, _, body = self.upload("sample.pdf", sample, path=base)
            self.assertEqual(status, 200, body)
            self.assertIn("증빙 초안 저장", body)
            stage = self.fields_from(body)
            self.assertEqual(self.request(base, stage | {"token": "변경"})[0], 422)
            status, headers, _ = self.request(base, stage)
            self.assertEqual(status, 303)
            path = headers["Location"].split("?")[0]
            self.assertEqual(self.request(base, stage)[0], 303)

        with closing(db.connect(self.db_path)) as conn:
            result = conn.execute("SELECT ledger_id FROM bank_evidence").fetchall()
            self.assertEqual([row[0] for row in result], [None])
            account = conn.execute("SELECT id FROM account WHERE direction = '지출' AND level = '목'").fetchone()[0]
        page = self.get(path, "이체 증빙 초안")
        fields = self.fields_from(page) | {"checked": "1", "account_id": account, "method": "통장1"}
        self.assertEqual(self.request(path, fields)[0], 303)
        self.assertEqual(self.request(path, fields)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            linked = conn.execute("""
                SELECT l.amount, l.direction, b.fee, l.tx_date
                FROM ledger l JOIN bank_evidence b ON l.id = b.ledger_id
            """).fetchone()
            self.assertEqual(tuple(linked), (26000, "지출", 500, "2024-05-21"))
            self.assertIsNone(auth.verify_audit_chain(conn))
