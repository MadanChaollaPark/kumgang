from contextlib import closing
from html.parser import HTMLParser
from http import HTTPStatus
import os
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from kumgang import auth, bank_receipt, db, maintenance, memorial_archive, services as svc
from kumgang.local_memorial import ENSHRINEMENT_HEADERS, LEGACY_MEMORIAL_HEADERS, MEMORIAL_HEADERS
from kumgang.services import RuleError
import run
from test_local_memorial import workbook
from test_web import WebFixture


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

    def test_legacy_revision_keeps_original_values_without_inventing_payment_confirmation(self):
        raw = workbook([(), (), LEGACY_MEMORIAL_HEADERS,
                        ("가상 명단", "가상 법명", "2", "가상 영가 원문"), ("가상 별도", "가상원")])
        self.source.write_bytes(raw)
        preview = self.ingest()
        self.assertEqual((preview["format"], preview["rows"], preview["review_rows"], preview["memorial_values"]),
                         ("memorial-2015-legacy", 2, 2, 1))
        self.ingest(commit=True, token=preview["review_token"])
        with maintenance.open_readonly(self.database) as conn:
            archived = memorial_archive.source_row(conn, preview["sha256"], 4)
            self.assertEqual(archived["workbook_format"], "memorial-2015-legacy")
            self.assertEqual(archived["row"]["entries"][0]["value"], "가상 영가 원문")
            self.assertEqual(archived["row"]["payment_confirmation"], "")
            self.assertEqual(archived["row"]["issues"], ["prior-memorial-revision"])
            self.assertEqual(conn.execute("SELECT count(*) FROM ledger").fetchone()[0], 0)
        self.assertEqual(self.source.read_bytes(), raw)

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

    def test_exit_backup_uses_distinct_verified_files(self):
        directory = self.root / "backups"
        first = run.save_exit_backup(self.database, directory)
        second = run.save_exit_backup(self.database, directory)
        self.assertNotEqual(first, second)
        self.assertEqual({first, second}, set(directory.iterdir()))
        for path in (first, second):
            with maintenance.open_readonly(path) as conn:
                self.assertEqual(maintenance.validate_snapshot(conn), db.SCHEMA_VERSION)

    def test_launcher_opens_prepared_local_workspace_and_backs_up_on_interrupt(self):
        directory = self.root / "backups"
        server = Mock(server_port=8776)
        server.serve_forever.side_effect = KeyboardInterrupt
        args = ["run.py", "--live", "--db", str(self.database), "--port", "0",
                "--open-browser", "--backup-on-exit", str(directory)]
        with patch.object(sys, "argv", args), patch.object(run.web, "make_server") as create_server, \
                patch.object(run.webbrowser, "open_new_tab") as open_browser, patch("builtins.print"):
            create_server.return_value.__enter__.return_value = server
            run.main()
        open_browser.assert_called_once_with("http://127.0.0.1:8776")
        server.serve_forever.assert_called_once_with()
        backup, = directory.glob("*.db")
        with maintenance.open_readonly(backup) as conn:
            self.assertEqual(maintenance.validate_snapshot(conn), db.SCHEMA_VERSION)

    def test_manual_memorial_link_keeps_full_source_and_rejects_stale_target(self):
        self.source.write_bytes(workbook([(), (), MEMORIAL_HEADERS,
                                         ("가상 명단", "", "", "가상 기록 두 사람")]))
        preview = self.ingest()
        self.ingest(commit=True, token=preview["review_token"])
        digest = preview["sha256"]
        with closing(db.connect(self.database)) as conn:
            actor = maintenance.authenticated_admin(conn, "admin", PASSWORD)
            household_id = svc.create_household(conn, "가상 대주")
            spirit_id = svc.save_spirit(conn, household_id, name="가상 영가")
            code = svc.get_spirit(conn, household_id, spirit_id)["public_code"]
            _, _, stale = memorial_archive.link_preview(conn, digest, 4, "D", code, actor)
            svc.save_spirit(conn, household_id, spirit_id, name="가상 영가 정정")
            with self.assertRaisesRegex(RuleError, "검토 이후"):
                memorial_archive.confirm_link(conn, digest, 4, "D", code, actor, stale)
            self.assertEqual(memorial_archive.links_for_row(conn, digest, 4), [])
            source, _, token = memorial_archive.link_preview(conn, digest, 4, "D", code, actor)
            self.assertEqual(source["value"], "가상 기록 두 사람")
            for _ in range(2):
                memorial_archive.confirm_link(conn, digest, 4, "D", code, actor, token)
            link, = memorial_archive.links_for_row(conn, digest, 4)
            self.assertEqual(link["spirit_name"], "가상 영가 정정")
            memorial_archive.remove_link(conn, digest, 4, link["id"], actor)
            self.assertEqual(memorial_archive.links_for_row(conn, digest, 4), [])
            self.assertEqual(memorial_archive.source_row(conn, digest, 4)["row"]["entries"][0], source)
            self.assertIsNone(auth.verify_audit_chain(conn))

class HiddenFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "input" and fields.get("type") == "hidden":
            self.fields[fields["name"]] = fields["value"]


class MemorialArchiveWebTests(WebFixture):
    in_process = True

    def test_admin_archive_review_and_confirm(self):
        database = self.db_path.parent / "temple.db"
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": self.passwords["admin"]}):
            run.prepare_database(database, live=True)
        with closing(db.connect(database)) as conn:
            auth.create_user(conn, "viewer", "가상 조회", auth.VIEWER, self.passwords["viewer"])
        self.server.db_path = database
        self.cookies["admin"] = self.login_as("admin")
        viewer = {"Cookie": self.login_as("viewer")}
        path = "/admin/temple-archive/import"
        raw = workbook([(), (), ENSHRINEMENT_HEADERS, ("1", "", "가상 신청자", "위패")])
        self.assertEqual(self.upload("sample.xlsx", raw, viewer, path=path)[0], HTTPStatus.FORBIDDEN)
        status, _, page = self.upload("sample.xlsx", raw, path=path)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("위패 대장 이관 검토", page)
        with maintenance.open_readonly(database) as conn:
            self.assertEqual(memorial_archive.workbooks(conn), [])

        parsed = HiddenFields()
        parsed.feed(page)
        status, response, _ = self.request(path, parsed.fields)
        self.assertEqual(status, HTTPStatus.SEE_OTHER)
        self.assertIn("가상 신청자", self.get(response["Location"], "위패 대장 확인"))
        self.assertEqual(self.request(response["Location"], headers=viewer)[0], HTTPStatus.FORBIDDEN)
        self.assertIn("이미 이관한 위패 대장", self.upload("sample.xlsx", raw, path=path)[2])
        with closing(db.connect(database)) as conn:
            bank_receipt.store_draft(conn, "f" * 64, "가상 증빙.pdf",
                                     bank_receipt.TransferProof("2026-11-20", 4000, 0, 4000))
        dashboard = self.get("/", "위패·등 접수 대장 1행")
        self.assertIn("이체 증빙 검토 대기 1건", dashboard)
        _, _, read_only = self.request("/", headers=viewer)
        self.assertNotIn("이관 자료", read_only)

    def test_lantern_archive_can_prepare_one_reviewed_household_with_original_context(self):
        digest = "d" * 64
        row = {
            "applicant": "가상 연등 신청", "dharma_name": "가상 청련", "source_sheet": "가상 초파일",
            "source_line": 5, "source_cells": [{"column": "B", "label": "신도명", "value": "가상 연등 신청"}],
        }
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("INSERT INTO memorial_archive VALUES (?, ?, ?, ?, ?, ?)",
                         (digest, "가상 대장.xlt", "lantern-register", "가상 초파일", "2024-01-01", 1))
            conn.execute("INSERT INTO memorial_archive_row VALUES (?, ?, ?)",
                         (digest, 5, json.dumps(row, ensure_ascii=False)))
            initial_ledger_count = conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0]
        path = f"/admin/temple-archive/{digest}/5/household"
        self.assertEqual(self.request(path, headers={"Cookie": self.login_as("clerk")})[0], 403)
        page = self.get(path, "등 접수 대장 축원 초안")
        self.assertIn("가상 청련", page)
        parsed = HiddenFields()
        parsed.feed(page)
        fields = parsed.fields | {"head_name": "가상 연등 신청 확인", "head_dharma_name": "가상 청련", "kind": "신도"}
        self.assertEqual(self.request(path, fields | {"archive_review": "변경"})[0], 422)
        self.assertEqual(self.request(path, fields)[0], 303)
        self.assertEqual(self.request(path, fields)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            saved = conn.execute("SELECT dharma_name FROM member WHERE name = '가상 연등 신청 확인'").fetchall()
            self.assertEqual([item[0] for item in saved], ["가상 청련"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], initial_ledger_count)
            self.assertEqual(memorial_archive.source_row(conn, digest, 5)["row"], row)

    def test_legacy_memorial_draft_rechecks_newly_matching_household_before_saving(self):
        database = self.db_path.parent / "legacy-temple.db"
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": self.passwords["admin"]}):
            run.prepare_database(database, live=True)
        self.server.db_path = database
        self.cookies["admin"] = self.login_as("admin")
        raw = workbook([(), (), LEGACY_MEMORIAL_HEADERS, ("가상 신청자", "가상 불명", "", "가상 영가 기록")])
        imported = HiddenFields()
        imported.feed(self.upload("legacy.xlsx", raw, path="/admin/temple-archive/import")[2])
        status, headers, _ = self.request("/admin/temple-archive/import", imported.fields)
        self.assertEqual(status, 303)
        original = headers["Location"] + "/4"
        draft = original + "/household"
        self.assertIn(draft, self.get(original, "가상 영가 기록"))
        stale = HiddenFields()
        stale.feed(self.get(draft, "이전 판본"))
        entered = {"head_name": "가상 별도 세대", "head_dharma_name": "가상 불명", "kind": "신도"}
        with closing(db.connect(database)) as conn:
            svc.create_household(conn, "가상 신청자")
        self.assertEqual(self.request(draft, stale.fields | entered)[0], 422)

        fresh = HiddenFields()
        fresh.feed(self.get(draft, "기존 축원과 다른 세대임을 확인했습니다"))
        self.assertEqual(self.request(draft, fresh.fields | entered)[0], 422)
        self.assertEqual(self.request(draft, fresh.fields | entered | {"different_household": "1"})[0], 303)
        with maintenance.open_readonly(database) as conn:
            heads = conn.execute("""
                SELECT m.name, h.sms_ok FROM household h JOIN member m ON m.id = h.head_member_id ORDER BY h.id
            """)
            self.assertEqual([tuple(row) for row in heads], [("가상 신청자", 0), ("가상 별도 세대", 0)])
            for table in ("spirit", "registration", "payment", "ledger"):
                self.assertEqual(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_edited_head_name_requires_fresh_candidate_review_and_acknowledgement(self):
        digest = "b" * 64
        row = {"applicant": "가상 원본 신청자", "dharma_name": "가상 원본 법명"}
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("INSERT INTO memorial_archive VALUES (?, ?, ?, ?, ?, ?)",
                         (digest, "가상 대장.xlsx", "enshrinement-2020", "가상 시트", "2026-01-01", 1))
            conn.execute("INSERT INTO memorial_archive_row VALUES (?, 4, ?)", (digest, json.dumps(row)))
            existing = svc.create_household(conn, "가상 이미 있는 대주", phone="02-000-7730")
            existing_head = svc.get_household(conn, existing)["head_member_id"]
            svc.save_member(conn, existing, existing_head, dharma_name="가상 기존 법명")
            counts_before = self.record_counts(conn)
        path = f"/admin/temple-archive/{digest}/4/household"
        page = self.get(path, "가상 원본 신청자")
        self.assertNotIn("동일한 이름의 기존 축원", page)
        original = HiddenFields()
        original.feed(page)
        edited = {"head_name": "  가상 이미 있는 대주  ", "head_dharma_name": "가상 수정 법명", "kind": "비신도",
                  "mobile": "010-0000-7731", "memo": "가상 입력 <메모>", "different_household": "1"}
        status, _, new_review = self.request(path, original.fields | edited)
        self.assertEqual(status, 422)
        self.assertIn(f'href="/chukwon/{existing}"', new_review)
        self.assertIn("입력한 대주", new_review)
        self.assertIn("가상 기존 법명", new_review)
        self.assertIn('name="head_name" value="  가상 이미 있는 대주  "', new_review)
        self.assertIn('name="mobile" value="010-0000-7731"', new_review)
        self.assertIn("가상 입력 &lt;메모&gt;", new_review)
        self.assertNotIn('name="different_household" value="1" type="checkbox" checked', new_review)
        reviewed = HiddenFields()
        reviewed.feed(new_review)
        self.assertNotEqual(reviewed.fields["archive_review"], original.fields["archive_review"])
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.record_counts(conn), counts_before)

        other_session = {"Cookie": self.login_as("admin")}
        self.assertEqual(self.request(path, reviewed.fields | edited, other_session)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            svc.save_member(conn, existing, existing_head, family_note="가상 대주 수정")
        status, _, changed_revision = self.request(path, reviewed.fields | edited)
        self.assertEqual(status, 422)
        self.assertIn(f'href="/chukwon/{existing}"', changed_revision)
        reviewed.feed(changed_revision)
        with closing(db.connect(self.db_path)) as conn:
            source_match = svc.create_household(conn, row["applicant"])
            counts_after_existing_changes = self.record_counts(conn)
        status, _, changed = self.request(path, reviewed.fields | edited)
        self.assertEqual(status, 422)
        self.assertIn(f'href="/chukwon/{source_match}"', changed)
        self.assertIn("원본 신청자", changed)
        self.assertIn("입력한 대주", changed)
        self.assertNotIn('name="different_household" value="1" type="checkbox" checked', changed)
        reviewed.feed(changed)
        unacknowledged = {**edited, "different_household": ""}
        self.assertEqual(self.request(path, reviewed.fields | unacknowledged)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.record_counts(conn), counts_after_existing_changes)

        location = self.submit(path, reviewed.fields | edited, "household-saved")
        self.assertEqual(self.request(path, reviewed.fields | edited)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            household_id = int(location.split("?", 1)[0].rsplit("/", 1)[1])
            self.assertNotEqual(household_id, existing)
            saved = svc.get_household(conn, household_id)
            self.assertEqual((saved["head_name"], saved["kind"], saved["mobile"], saved["memo"]),
                             ("가상 이미 있는 대주", "비신도", "010-0000-7731", "가상 입력 <메모>"))
            counts = self.record_counts(conn)
            self.assertEqual(counts, {**counts_after_existing_changes,
                                      "household": counts_after_existing_changes["household"] + 1,
                                      "member": counts_after_existing_changes["member"] + 1})
            self.assertEqual(memorial_archive.source_row(conn, digest, 4)["row"], row)

    @staticmethod
    def record_counts(conn):
        return {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("household", "member", "spirit", "registration", "payment", "ledger",
                              "memorial_archive_row", "memorial_archive_link")}
