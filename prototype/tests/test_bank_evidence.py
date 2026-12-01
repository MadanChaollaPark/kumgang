from contextlib import closing
from hashlib import sha256
import unittest
from unittest.mock import patch

from test_memorial_archive import HiddenFields
from test_web import WebFixture, auth, db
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
