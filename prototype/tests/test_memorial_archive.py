from contextlib import closing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kumgang import auth, db, maintenance, memorial_archive
from kumgang.local_memorial import ENSHRINEMENT_HEADERS
from kumgang.services import RuleError
import run
from test_local_memorial import workbook


PASSWORD = "fictional-workspace-admin"


class MemorialArchiveTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.database = self.root / "local.db"
        self.source = self.root / "테스트 위패 대장.xlsx"
        self.source.write_bytes(workbook([
            (), (), ENSHRINEMENT_HEADERS, ("1", "가상법명", "가상신도", "위패", "메모"),
            ("2",),
        ]))
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": PASSWORD}):
            run.prepare_database(self.database, live=True)

    def ingest(self, *, commit=False, token=""):
        return run.run_import(
            self.database, self.source, username="admin", password=PASSWORD, choices={},
            commit=commit, token=token, memorial=True,
        )

    def test_review_import_replay_and_source_preservation(self):
        raw = self.source.read_bytes()
        preview = self.ingest()
        self.assertEqual((preview["rows"], preview["review_rows"], preview["already_saved"]), (2, 1, False))
        with maintenance.open_readonly(self.database) as conn:
            self.assertEqual(memorial_archive.workbooks(conn), [])
        self.source.write_bytes(workbook([(), (), ENSHRINEMENT_HEADERS, ("9", "", "다른 신도", "접수")]))
        with self.assertRaisesRegex(RuleError, "변경"):
            self.ingest(commit=True, token=preview["review_token"])
        self.source.write_bytes(raw)
        self.assertTrue(self.ingest(commit=True, token=preview["review_token"])["saved"])
        self.assertTrue(self.ingest(commit=True, token=preview["review_token"])["already_saved"])
        with maintenance.open_readonly(self.database) as conn:
            origin, records = memorial_archive.workbook_rows(conn, preview["sha256"])
            self.assertEqual(origin["row_count"], 2)
            self.assertEqual(records[0]["applicant"], "가상신도")
            self.assertIn("index-only", records[1]["issues"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM household").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM spirit").fetchone()[0], 0)
            self.assertEqual(conn.execute("""
                SELECT COUNT(*) FROM audit_log WHERE action = 'memorial_archive.import'
            """).fetchone()[0], 1)
            self.assertIsNone(auth.verify_audit_chain(conn))
        self.assertEqual(self.source.read_bytes(), raw)

    def test_live_database_never_gets_demo_data_and_refuses_reset(self):
        run.prepare_database(self.database)
        with maintenance.open_readonly(self.database) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM household").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], 0)
            self.assertIsNotNone(conn.execute("SELECT id FROM account LIMIT 1").fetchone())
        with self.assertRaisesRegex(ValueError, "초기화할 수 없습니다"):
            run.prepare_database(self.database, reset=True)

    def test_refuses_live_initialization_of_unrelated_sqlite(self):
        other = self.root / "source.db"
        with closing(db.connect(other)) as conn:
            conn.execute("CREATE TABLE original (value TEXT)")
            conn.execute("INSERT INTO original VALUES ('그대로')")
        before = other.read_bytes()
        with self.assertRaisesRegex(ValueError, "새 --db 경로"):
            run.prepare_database(other, live=True)
        self.assertEqual(other.read_bytes(), before)

    def test_closed_live_backup_contains_archive(self):
        preview = self.ingest()
        self.ingest(commit=True, token=preview["review_token"])
        backup = self.root / "backup.db"
        restored = self.root / "restored.db"
        maintenance.backup_database(self.database, backup)
        maintenance.restore_database(restored, backup, "admin", PASSWORD)
        with maintenance.open_readonly(restored) as conn:
            origin, rows = memorial_archive.workbook_rows(conn, preview["sha256"])
            self.assertEqual((origin["row_count"], len(rows)), (2, 2))
            self.assertIsNone(auth.verify_audit_chain(conn))
