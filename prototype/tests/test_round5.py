"""5차 수정과 자료 이동의 회귀 검사."""

from contextlib import closing
from base64 import urlsafe_b64encode
from io import BytesIO
from zipfile import ZipFile
from datetime import timedelta
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_round3 import donor_review
from test_web import PROTOTYPE, WebFixture, auth, db, svc
from kumgang import maintenance, transfer

import run


class RoundFiveHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def donation(self, payer=""):
        with self.connection() as conn:
            account_id = conn.execute("SELECT id FROM account WHERE name = '시주금' AND level = '목'").fetchone()[0]
            return svc.add_ledger(conn, tx_date="2026-04-01", direction="수입", account_id=account_id,
                                  amount=25_000, household_id=1, payer_name=payer)

    def rename_head(self, conn):
        conn.execute("UPDATE member SET name = '가상변경대주' WHERE id = "
                     "(SELECT head_member_id FROM household WHERE id = 1)")

    def test_memo_edit_keeps_defaulted_payer_after_head_rename(self):
        row_id = self.donation()
        with self.connection() as conn:
            self.rename_head(conn)
            for fields in ({}, {"payer_name": "김하늘"}):
                svc.update_ledger(conn, row_id, memo="가상 정정", **fields)
                row = svc.get_ledger(conn, row_id)
                self.assertEqual((row["payer_name"], row["payer_defaulted"]), ("김하늘", 1))
            svc.update_ledger(conn, row_id, payer_name="가상입금인")
            row = svc.get_ledger(conn, row_id)
            self.assertEqual((row["payer_name"], row["payer_defaulted"]), ("가상입금인", 0))
            svc.update_ledger(conn, row_id, payer_name="")
            row = svc.get_ledger(conn, row_id)
            self.assertEqual((row["payer_name"], row["payer_defaulted"]), ("가상변경대주", 1))

    def test_http_memo_edit_keeps_payer_and_receipt_candidates(self):
        with self.connection() as conn:
            account_id = conn.execute("SELECT id FROM account WHERE name = '시주금' AND level = '목'").fetchone()[0]
        self.submit("/ledger/new", {"tx_date": "2026-04-01", "direction": "수입", "account_id": account_id,
                                   "amount": 25_000, "household_id": 1, "payer_name": "", "worker": "종무실", "method": "현금"}, "ledger-saved")
        with self.connection() as conn:
            row_id = next(row for row in svc.eligible_donations(conn, 1, 2026) if row["tx_date"] == "2026-04-01")["id"]
            self.rename_head(conn)
        path = f"/ledger/{row_id}/edit"
        page = self.get(path, 'name="payer_name" value="김하늘"')
        self.assertIn("입금자 미입력(대주 기본값)", page)
        self.submit(path, {"memo": "가상 정정"}, "ledger-saved")
        self.get("/receipts/new?household=1&year=2026", "입금자 미입력(대주 기본값)")
        with self.connection() as conn:
            candidate = next(row for row in svc.eligible_donations(conn, 1, 2026) if row["tx_date"] == "2026-04-01")
            self.assertEqual((candidate["id"], candidate["payer_name"], candidate["payer_defaulted"],
                              candidate["memo"]), (row_id, "김하늘", 1, "가상 정정"))

    def test_household_search_works_while_other_connection_holds_write_lock(self):
        with self.connection() as conn:
            conn.execute("UPDATE session SET last_seen = ?", ((db.now() - timedelta(minutes=2)).isoformat(),))
            with db.atomic(conn):
                self.get("/chukwon?q=%EA%B9%80", "김하늘")
                self.get("/print/chukwon?household=1", "김하늘")

    def test_expired_and_revoked_sessions_still_rejected_without_write_lock(self):
        clerk = self.as_user("clerk")
        with self.connection() as conn:
            conn.execute("DELETE FROM session WHERE user_id = ?", (self.user_ids["clerk"],))
            conn.execute("UPDATE session SET expires_at = ?", (db.now().isoformat(),))
            with db.atomic(conn):
                self.assertEqual(self.request("/")[0], 303)
                self.assertEqual(self.request("/", headers=clerk)[0], 303)

    def test_unknown_route_returns_korean_404_without_denied_audit(self):
        self.assertEqual(self.request("/missing", anonymous=True)[0], 303)
        self.assertEqual(self.request("/missing", {}, anonymous=True)[0], 401)
        for fields in (None, {}):
            status, _, body = self.request("/missing", fields)
            self.assertEqual(status, 404)
            self.assertIn("요청한 화면을 찾을 수 없습니다.", body)
        with self.connection() as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM audit_log WHERE action = 'access.denied'").fetchone())

    def test_failed_reset_preserves_data_and_users(self):
        before = self.db_path.read_bytes()
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": "x"}):
            with self.assertRaisesRegex(ValueError, "비밀번호는 10자 이상"):
                run.prepare_database(self.db_path, reset=True)
        self.assertEqual(before, self.db_path.read_bytes())
        with self.connection() as conn:
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM schedule").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM app_user").fetchone()[0], 3)
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": secrets.token_urlsafe(16)}):
            with patch.object(run.seed, "seed", side_effect=ValueError("가상 초기화 실패")):
                with self.assertRaisesRegex(ValueError, "가상 초기화 실패"):
                    run.prepare_database(self.db_path, reset=True)
        self.assertEqual(before, self.db_path.read_bytes())
        self.assertEqual(list(self.db_path.parent.glob(".reset-*")), [])

    def test_successful_reset_replaces_atomically_with_0600(self):
        previous_inode = self.db_path.stat().st_ino
        configured = secrets.token_urlsafe(16)
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": configured}):
            run.prepare_database(self.db_path, reset=True)
        self.assertNotEqual(previous_inode, self.db_path.stat().st_ino)
        if os.name != "nt":
            self.assertEqual(self.db_path.stat().st_mode & 0o777, 0o600)
        with self.connection() as conn:
            users = conn.execute("SELECT * FROM app_user").fetchall()
            self.assertEqual([row["username"] for row in users], ["admin"])
            self.assertTrue(auth.verify_password(configured, users[0]["pw_hash"]))

    def receipt_fields(self, payer):
        return {"ledger_ids": [self.donation(payer)], "household": 1, "year": 2026, "donor_name": "김하늘"}

    def review_receipt(self, fields):
        status, _, body = self.request("/receipts/new", fields)
        self.assertEqual(status, 422)
        return donor_review(body)

    def assert_receipt_edit_rejected(self, extra, edit, expected_text):
        fields = self.receipt_fields("가상입금인")
        token = self.review_receipt(fields)
        if edit:
            clerk = self.as_user("clerk")
            self.assertEqual(self.request(f'/ledger/{fields["ledger_ids"][0]}/edit', edit, headers=clerk)[0], 303)
        status, _, body = self.request("/receipts/new", {
            **fields, **extra, "donor_review": token, "donor_confirmed": "1",
        })
        self.assertEqual(status, 422)
        self.assertNotEqual(donor_review(body), token)
        self.assertIn(expected_text, body)
        with self.connection() as conn:
            self.assertEqual(svc.receipts(conn), [])

    def test_receipt_review_rejected_after_same_id_amount_edit(self):
        self.assert_receipt_edit_rejected({}, {"amount": 26_000}, "26,000원")

    def test_receipt_review_rejected_after_payer_edit(self):
        self.assert_receipt_edit_rejected({}, {"payer_name": "가상입금인정정"}, "가상입금인정정")

    def test_receipt_review_rejected_after_address_or_masked_identifier_edit(self):
        self.assert_receipt_edit_rejected({"donor_addr": "가상 주소 변경"}, {}, "가상 주소 변경")
        self.assert_receipt_edit_rejected({"donor_birth": "000000-*******"}, {}, "000000-*******")

    def test_pre_column_ledger_rows_marked_unknown_and_need_review(self):
        fields = self.receipt_fields("김하늘")
        with self.connection() as conn:
            conn.execute("ALTER TABLE ledger DROP COLUMN payer_defaulted")
            conn.execute("PRAGMA user_version = 3")
            db.init(conn)
            row = svc.get_ledger(conn, fields["ledger_ids"][0])
            self.assertEqual(row["payer_defaulted"], 2)
            self.assertEqual(svc.receipt_donor_mismatches([row], "김하늘"), [row])
        self.get("/receipts/new?household=1&year=2026", "입금자 확인 필요(이전 버전 자료)")
        self.review_receipt(fields)

    def test_stale_flag_confirmation_rejected_after_mobile_change(self):
        with self.connection() as conn:
            conn.execute("UPDATE household SET flags_review = 1, sms_ok = 1 WHERE id = 1")
        clerk = self.as_user("clerk")
        first = self.request("/chukwon/1", headers=clerk)[2]
        old = re.search(r'name="review_token" value="([0-9a-f]{64})"', first)[1]
        with self.connection() as conn:
            original = dict(svc.get_household(conn, 1))
        self.submit("/chukwon/1", {**original, "mobile": "010-0000-7241"}, "household-saved")
        status, _, body = self.request("/chukwon/1/flags/confirm", {"review_token": old}, headers=clerk)
        self.assertEqual(status, 409)
        self.assertIn("검토한 뒤 정보가 바뀌었습니다. 다시 확인해 주세요.", body)
        self.assertNotIn("김하늘", self.get("/print/labels?scope=all", "봉투·라벨"))
        self.assertEqual(self.request("/sms", {"household_ids": [1], "body": "가상 문자"})[0], 422)
        with self.connection() as conn:
            self.assertEqual(svc.get_household(conn, 1)["flags_review"], 1)
            self.assertFalse(svc.sms_outbox(conn))

    def test_existing_0644_database_hardened_to_0600_before_credentials(self):
        if os.name != "nt":
            self.db_path.chmod(0o644)
        with self.connection() as conn:
            conn.execute("DELETE FROM session")
            conn.execute("DROP TRIGGER audit_log_no_delete")
            conn.execute("DELETE FROM audit_log")
            conn.execute("DELETE FROM app_user")
        original_init = db.init

        def assert_private(conn):
            if os.name != "nt":
                self.assertEqual(self.db_path.stat().st_mode & 0o777, 0o600)
            original_init(conn)

        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": secrets.token_urlsafe(16)}):
            with patch.object(db, "init", side_effect=assert_private):
                run.prepare_database(self.db_path)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM app_user").fetchone()[0], 1)

    def snapshot(self):
        backup = self.db_path.with_name("backup.db")
        maintenance.backup_database(self.db_path, backup)
        return backup

    def test_restore_refuses_snapshot_missing_table_without_touching_destination(self):
        backup = self.snapshot()
        with closing(db.connect(backup)) as conn:
            conn.execute("DROP TABLE schedule")
        before = self.db_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "백업에 필요한 테이블이 없습니다. schedule"):
            maintenance.restore_database(self.db_path, backup, "admin", self.passwords["admin"])
        self.assertEqual(before, self.db_path.read_bytes())
        self.assertEqual(list(self.db_path.parent.glob("*.pre-restore-*")), [])

    def test_restore_records_actor_and_preserves_later_audit_in_pre_restore_copy(self):
        backup = self.snapshot()
        with self.connection() as conn:
            actor = auth.get_user(conn, self.user_ids["admin"])
            later = auth.create_user(conn, "later", "가상 후속계정", auth.CLERK, secrets.token_urlsafe(16), actor=actor)
            head = conn.execute("SELECT id, hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        maintenance.restore_database(self.db_path, backup, "admin", self.passwords["admin"])
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM audit_log WHERE action = 'maintenance.restore'").fetchone()
            self.assertEqual((row["actor_id"], row["actor_role"]), (actor["id"], auth.ADMIN))
            detail = json.loads(row["detail_json"])
            self.assertEqual(detail["pre_restore_audit_head"], head["hash"])
            self.assertEqual(detail["pre_restore_audit_count"], head["id"])
            self.assertEqual(detail["audit_rows_missing_from_backup"], 1)
            self.assertEqual(detail["backup_sha256"], hashlib.sha256(backup.read_bytes()).hexdigest())
            self.assertFalse(conn.execute("SELECT 1 FROM app_user WHERE username = 'later'").fetchone())
            self.assertIsNone(auth.verify_audit_chain(conn))
        retained, = self.db_path.parent.glob("*.pre-restore-*")
        if os.name != "nt":
            self.assertEqual(retained.stat().st_mode & 0o777, 0o600)
        with maintenance.open_readonly(retained) as conn:
            self.assertEqual(auth.get_user(conn, later)["username"], "later")
            self.assertEqual(conn.execute("SELECT hash FROM audit_log WHERE id = ?", (head["id"],)).fetchone()[0],
                             head["hash"])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_restore_requires_admin_actor(self):
        backup = self.snapshot()
        before = self.db_path.read_bytes()
        command = [sys.executable, str(PROTOTYPE / "run.py"), "--db", str(self.db_path), "--restore", str(backup)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--actor", result.stderr)
        for user, password in (("clerk", self.passwords["clerk"]), ("admin", self.passwords["viewer"])):
            with self.assertRaisesRegex(ValueError, "사용 중인 관리자"):
                maintenance.restore_database(self.db_path, backup, user, password)
        self.assertEqual(before, self.db_path.read_bytes())

    def test_unknown_login_identifier_not_stored_verbatim_and_still_rate_limited(self):
        attempted = "가상 미등록 | 입력"
        for n in range(6):
            variant = f" {attempted} " if n % 2 else attempted
            self.assertEqual(self.request("/login", {"username": variant, "password": self.passwords["viewer"]},
                                          anonymous=True)[0], 401)
        with self.connection() as conn:
            saved = conn.execute("SELECT username FROM login_attempt").fetchall()
            self.assertEqual([row[0] for row in saved], [db.login_attempt_key(conn, attempted)] * 5)
            self.assertNotIn(attempted.encode(), conn.serialize())
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'login.failure' "
                                          "AND detail_json = ?", ('{"username":"(미등록 아이디)"}',)).fetchone()[0], 6)


class ReleaseEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (PROTOTYPE / "data").mkdir(exist_ok=True)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=PROTOTYPE / "data")))
        copytree(PROTOTYPE.parent / "docs", self.root / "docs", ignore=lambda _dir, names: {"evidence"} & set(names))

    def evidence(self):
        script = PROTOTYPE / "tests" / "check_evidence.py"
        return subprocess.run([sys.executable, str(script), "--root", str(self.root)], text=True, capture_output=True)

    def test_evidence_check_release_mode_passes_without_research_tree(self):
        manifest = self.root / "RELEASE_MANIFEST.json"
        manifest.write_text(json.dumps({"files": ["docs/EVIDENCE_INDEX.md"]}))
        result = self.evidence()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("배포 파일", result.stdout)
        self.assertIn("Ran 3 tests", result.stderr)
        manifest.write_text(json.dumps({"files": ["docs/missing.md"]}))
        self.assertNotEqual(self.evidence().returncode, 0)
        manifest.write_text(json.dumps({"files": []}))
        (self.root / "docs" / "vendor.jpg").touch()
        self.assertNotEqual(self.evidence().returncode, 0)

    def test_evidence_check_fails_when_no_evidence_source(self):
        result = self.evidence()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("근거 검사에 필요한", result.stderr)


class TransferTests(WebFixture):
    in_process = True
    ambiguity = "가상중복대주"
    contact = "010-0000-7240"

    def connection(self):
        return closing(db.connect(self.db_path))

    def add_ambiguous(self):
        with self.connection() as conn:
            return [svc.create_household(conn, self.ambiguity, mobile=self.contact) for _ in range(2)]

    def csv(self, *rows, headers=("축원번호", "대주", "휴대전화")):
        return transfer.write_csv([headers, *rows])

    def reviewed_fields(self, data, html, **choices):
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', html)[1]
        return {"stage": "commit", "extension": ".csv", "payload": urlsafe_b64encode(data).decode(),
                "review_token": token, **choices}

    def test_member_export_csv_xlsx_round_trip_matches_db(self):
        with self.connection() as conn:
            expected = [[str(value) for value in row] for row in transfer.member_export_rows(conn, contacts=True)]
            original = transfer.table_counts(conn)
        for extension, reader in (("csv", transfer.read_csv), ("xlsx", transfer.read_xlsx)):
            with self.subTest(extension=extension):
                status, headers, payload = self.request_bytes(f"/export/members.{extension}")
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Disposition"], f'attachment; filename="members.{extension}"')
                self.assertEqual(reader(payload), expected)
                status, _, html = self.upload(f"members.{extension}", payload)
                self.assertEqual(status, 200, html[:2000])
                self.assertIn("자료 가져오기 검토", html)
                self.assertIn("확정", html)
                with self.connection() as conn:
                    review = transfer.dry_run(conn, f"members.{extension}", payload)
                    self.assertEqual(review.counts[transfer.SAME], original["member"])
                    self.assertEqual(review.counts[transfer.ERROR], 0)
                    self.assertEqual(transfer.table_counts(conn), original)
        with self.connection() as conn:
            records = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'export.members'").fetchall()
            self.assertEqual([json.loads(row[0]) for row in records], [{"rows": original["member"]}] * 2)

    def test_export_neutralizes_formula_cells(self):
        strings = ("=1+2", "+123", "-4", "@테스트", "\t가상", "\r가상", " =4", "'=가상", "가상_x000D_")
        rows = (strings,)
        csv = transfer.write_csv(rows)
        self.assertTrue(csv.startswith(b"\xef\xbb\xbf"))
        expected = [[f"'{item}" for item in strings[:-1]] + [strings[-1]]]
        self.assertEqual(transfer.read_csv(csv), expected)
        workbook = transfer.write_xlsx(rows)
        self.assertEqual(transfer.read_xlsx(workbook), expected)
        self.assertEqual([transfer.original_cell(item) for item in expected[0]], list(strings))
        with ZipFile(BytesIO(workbook)) as archive:
            sheet = archive.read("xl/worksheets/sheet1.xml")
            self.assertNotIn(b"<f>", sheet)
            self.assertIn(b"inlineStr", sheet)

    def test_ledger_export_range_and_totals_match_report(self):
        range_query = "from=2026-11-20&to=2026-11-20"
        with self.connection() as conn:
            rows = svc.ledger_rows(conn, "2026-11-20", "2026-11-20")
            expected = svc.totals(rows)
            self.assertGreater(len(rows), 0)
        for extension, reader in (("csv", transfer.read_csv), ("xlsx", transfer.read_xlsx)):
            status, _, payload = self.request_bytes(f"/export/ledger.{extension}?{range_query}")
            self.assertEqual(status, 200)
            header, *data = reader(payload)
            totals = {direction: sum(int(row[header.index("금액")]) for row in data if row[1] == direction)
                      for direction in ("수입", "지출")}
            self.assertTrue(all(row[0] == "2026-11-20" for row in data))
            self.assertEqual(totals, {"수입": expected["income"], "지출": expected["expense"]})
            self.assertEqual(len(data), expected["count"])
        self.get("/ledger/report?date=2026-11-20", "Excel 내보내기")
        self.assertEqual(self.request("/export/ledger.csv?from=2026-11-21&to=2026-11-20")[0], 422)

    def test_import_dry_run_writes_nothing_and_counts(self):
        self.add_ambiguous()
        data = self.csv(("1", "김하늘", "010-0000-0001", "가상시 수정로 1"),
                        ("", "가상신규대주", "010-0000-7242"), ("", self.ambiguity, self.contact),
                        ("", "", self.contact), headers=("축원번호", "대주", "휴대전화", "도로명주소"))
        before = self.db_path.read_bytes()
        status, _, html = self.upload("members.csv", data)
        self.assertEqual(status, 200)
        self.assertIn("대주 이름을(를) 입력해 주세요.", html)
        self.assertNotIn('name="review_token"', html)
        self.assertEqual(before, self.db_path.read_bytes())
        with self.connection() as conn:
            review = transfer.dry_run(conn, "members.csv", data)
            self.assertEqual(review.counts, {transfer.NEW: 1, transfer.UPDATE: 1, transfer.SAME: 0,
                                            transfer.AMBIGUOUS: 1, transfer.ERROR: 1, transfer.SKIP: 0})
        self.assertEqual(before, self.db_path.read_bytes())

    def test_import_ambiguous_rows_require_choice(self):
        candidates = self.add_ambiguous()
        data = self.csv(("", self.ambiguity, self.contact))
        before = self.db_path.read_bytes()
        status, _, page = self.upload("members.csv", data)
        self.assertEqual(status, 200)
        self.assertIn("2행 처리", page)
        self.assertIn("새 세대", page)
        self.assertIn("건너뛰기", page)
        self.assertIn("기존 세대 #", page)
        self.assertNotIn('name="review_token"', page)
        form = {"extension": ".csv", "payload": urlsafe_b64encode(data).decode()}
        self.assertEqual(self.request("/admin/import", {**form, "stage": "commit"})[0], 409)
        selected = {**form, "stage": "review", "choice_2": "new"}
        status, _, page = self.request("/admin/import", selected)
        self.assertEqual(status, 200)
        change = self.reviewed_fields(data, page, choice_2=str(candidates[0]))
        self.assertEqual(self.request("/admin/import", change)[0], 409)
        self.assertEqual(before, self.db_path.read_bytes())
        with self.connection() as conn:
            self.assertTrue(transfer.dry_run(conn, "members.csv", data, {2: str(candidates[1])}).ready)
            skipped = transfer.dry_run(conn, "members.csv", data, {2: "skip"})
            self.assertTrue(skipped.ready)
            self.assertEqual(skipped.counts[transfer.SKIP], 1)

    def test_import_commit_reconciles_counts_and_is_idempotent(self):
        self.add_ambiguous()
        data = self.csv(("", self.ambiguity, self.contact), ("90001", "가상신규대주", "010-0000-7243"),
                        ("90001", "가상신규대주", "010-0000-7243", "가상가족", "배우자", "1990-02-10", "양"),
                        ("1", "김하늘", "010-0000-7244"),
                        headers=("축원번호", "대주", "휴대전화", "성명", "관계", "생년월일", "음양"))
        status, _, page = self.request("/admin/import", {
            "stage": "review", "extension": ".csv", "payload": urlsafe_b64encode(data).decode(), "choice_2": "new",
            "choice_5": "1",
        })
        self.assertEqual(status, 200)
        signed = self.reviewed_fields(data, page, choice_2="new", choice_5="1")
        with self.connection() as conn:
            before = transfer.table_counts(conn)
        status, _, html = self.request("/admin/import", signed)
        self.assertEqual(status, 200)
        self.assertIn("가져오기 대조 결과", html)
        self.assertIn("090001", html)
        self.assertEqual(self.request("/admin/import", signed)[0], 409)
        with self.connection() as conn:
            self.assertEqual(transfer.table_counts(conn),
                             {"household": before["household"] + 2, "member": before["member"] + 3})
            self.assertEqual(svc.get_household(conn, 1)["mobile"], "010-0000-7244")
            audit = conn.execute("SELECT * FROM audit_log WHERE action = 'import.commit'").fetchone()
            self.assertEqual(audit["actor_id"], self.user_ids["admin"])
            detail = json.loads(audit["detail_json"])
            self.assertEqual((detail["household_added"], detail["member_added"]), (2, 3))
            self.assertEqual(detail["sha256"], hashlib.sha256(data).hexdigest())
            self.assertIsNone(auth.verify_audit_chain(conn))
            review = transfer.dry_run(conn, "members.csv", data)
            self.assertEqual(review.counts[transfer.NEW], 0)
            self.assertEqual(review.counts[transfer.SAME], 4)

    def test_import_reuses_exact_family_matches_after_ids_are_reassigned(self):
        data = self.csv(
            ("92345", "가상가족대주", "", "", ""),
            ("92345", "가상가족대주", "가상동명자녀", "자녀", "931"),
            ("92345", "가상가족대주", "가상동명자녀", "자녀", "932"),
            headers=("축원번호", "대주", "성명", "관계", "가족번호"),
        )
        with self.connection() as conn:
            actor = auth.get_user(conn, self.user_ids["admin"])
            review = transfer.dry_run(conn, "members.csv", data)
            self.assertTrue(review.ready)
            token = transfer.review_token(conn, review, {}, actor)
            result = transfer.commit_import(conn, "members.csv", data, {}, actor, token)
            self.assertEqual(result["expected"], result["actual"])
            repeated = transfer.dry_run(conn, "members.csv", data)
            self.assertEqual(repeated.counts[transfer.SAME], 3)
            self.assertEqual(repeated.counts[transfer.NEW], 0)

    def test_import_failure_mid_commit_rolls_back_all_rows(self):
        data = self.csv(("80001", "가상첫대주", self.contact), ("80002", "가상다음대주", self.contact))
        with self.connection() as conn:
            actor = auth.get_user(conn, self.user_ids["admin"])
            review = transfer.dry_run(conn, "members.csv", data)
            token = transfer.review_token(conn, review, {}, actor)
            before = conn.serialize()
            real_save = transfer.save_group

            def fail_after_first(connection, group):
                if group.number == 3:
                    raise RuntimeError("가상 실패")
                return real_save(connection, group)

            with patch.object(transfer, "save_group", side_effect=fail_after_first):
                with self.assertRaisesRegex(RuntimeError, "가상 실패"):
                    transfer.commit_import(conn, "members.csv", data, {}, actor, token)
            self.assertEqual(before, conn.serialize())
            result = transfer.commit_import(conn, "members.csv", data, {}, actor, token)
            self.assertEqual(result["expected"], result["actual"])

    def test_import_rejects_bad_file_and_errors_block_commit(self):
        for filename, data, message in (("test.exe", b"data", "CSV 또는 XLSX"),
                                        ("broken.xlsx", b"\0\xff", "XLSX 파일이 손상"),
                                        ("bad.csv", b"\xff", "UTF-8 CSV")):
            status, _, html = self.upload(filename, data)
            self.assertEqual(status, 422)
            self.assertIn(message, html)
        with self.assertRaisesRegex(svc.RuleError, "5MB"):
            transfer.read_upload("oversized.csv", b"a" * (transfer.MAX_FILE + 1))
        data = self.csv(("", "가상가족", "010ab", "가상가족", "본인", "2026-02-30"),
                        ("", "가상가족", self.contact, "가상구성원", "", ""),
                        ("", "가상가족", self.contact, "가상가족", "본인", "2026-02-30"),
                        headers=("축원번호", "대주", "휴대전화", "성명", "관계", "생년월일"))
        status, _, html = self.upload("members.csv", data)
        self.assertEqual(status, 200)
        for error in ("휴대전화 형식", "관계을(를) 입력", "생년월일을"):
            self.assertIn(error, html)
        self.assertNotIn('name="review_token"', html)
        result, _, _ = self.request("/admin/import", {"stage": "commit", "extension": ".csv",
                                   "payload": urlsafe_b64encode(data).decode(), "review_token": "0" * 64})
        self.assertEqual(result, 409)

    def test_import_and_export_role_gates(self):
        clerk, viewer = self.as_user("clerk"), self.as_user("viewer")
        self.assertEqual(self.request("/admin/import", headers=clerk)[0], 403)
        self.assertEqual(self.upload("members.csv", self.csv(("", "가상", "")), headers=clerk)[0], 403)
        self.assertEqual(self.request("/export/members.xlsx", headers=viewer)[0], 403)
        self.assertEqual(self.request("/export/members.csv?contacts=1", headers=clerk)[0], 403)
        status, _, payload = self.request_bytes("/export/members.csv", headers=clerk)
        self.assertEqual(status, 200)
        headers, *rows = transfer.read_csv(payload)
        self.assertTrue(rows)
        self.assertTrue(transfer.MEMBER_CONTACT_HEADERS.isdisjoint(headers))
        self.assertEqual(self.request_bytes("/export/ledger.xlsx", headers=clerk)[0], 200)

    def test_cli_import_dry_run_and_commit(self):
        file = self.db_path.with_name("fictional.xlsx")
        file.write_bytes(transfer.write_xlsx((("대주", "휴대전화"), ("가상명령행대주", self.contact))))
        cmd = [sys.executable, str(PROTOTYPE / "run.py"), "--db", str(self.db_path),
               "--import", str(file), "--actor", "admin"]
        env = {**os.environ, "KUMGANG_ACTOR_PASSWORD": self.passwords["admin"]}
        before = self.db_path.read_bytes()
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        dry = json.loads(result.stdout)
        self.assertEqual(dry["counts"][transfer.NEW], 1)
        self.assertEqual(before, self.db_path.read_bytes())
        self.assertNotEqual(subprocess.run([*cmd, "--commit"], env=env, capture_output=True).returncode, 0)
        result = subprocess.run([*cmd, "--commit", "--review-token", dry["review_token"]], env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        stored = json.loads(result.stdout)
        self.assertEqual(stored["expected"], stored["actual"])
        self.assertEqual(len(stored["household_numbers"]), 1)

    def test_import_review_escapes_head_and_search_treats_sql_as_text(self):
        from urllib.parse import urlencode

        name = '<img src=x onerror="alert(1)">'
        data = self.csv(("", name, self.contact))
        status, _, page = self.upload("fictional.csv", data)
        self.assertEqual(status, 200)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", page)
        self.assertNotIn(name, page)
        self.assertEqual(self.request("/admin/import", self.reviewed_fields(data, page))[0], 200)
        self.get("/chukwon?" + urlencode({"q": "' OR 1=1 --"}), "찾는 축원이 없습니다.")
        self.assertEqual(self.request("/export/ledger.csv?" + urlencode({"account_id": "1 OR 1=1"}))[0], 422)

    def test_xlsx_reads_a_shared_string_and_rejects_a_formula(self):
        base = transfer.write_xlsx((("대주",), ("가상엑셀대주",)))
        for cell, expected in ((b'<c r="A2" t="s"><v>1</v></c>', True),
                               (b'<c r="A2"><f>1+1</f><v>2</v></c>', False)):
            output = BytesIO()
            sheet_name = "xl/worksheets/sheet1.xml"
            with ZipFile(BytesIO(base)) as original, ZipFile(output, "w") as workbook:
                for part in original.namelist():
                    payload = original.read(part)
                    if part == sheet_name:
                        payload = re.sub(rb'<c r="A2".*?</c>', cell, payload)
                    workbook.writestr(part, payload)
                workbook.writestr("xl/sharedStrings.xml", (
                    f'<sst xmlns="{transfer.MAIN}"><si><t>첫값</t></si>'
                    '<si><r><t>가상</t></r><r><t>공유값</t></r><rPh><t>가나</t></rPh></si></sst>'
                ))
            if expected:
                self.assertEqual(transfer.read_xlsx(output.getvalue()), [["대주"], ["가상공유값"]])
            else:
                with self.assertRaisesRegex(svc.RuleError, "수식이 포함"):
                    transfer.read_xlsx(output.getvalue())


class BenchmarkTests(unittest.TestCase):
    def test_bench_smoke_small_scale(self):
        workspace = PROTOTYPE / "data"
        workspace.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=workspace) as directory:
            filename = Path(directory) / "bench.db"
            cmd = [sys.executable, str(PROTOTYPE / "bench" / "bench.py"), "--members", "300", "--seed", "20261122",
                   "--db", str(filename)]
            # Allow for a host pause without changing the benchmark latency thresholds.
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            measurements = json.loads(result.stdout)
            self.assertEqual(measurements["linked_counts_before_intake"]["member"], 300)
            self.assertGreater(measurements["linked_counts_before_intake"]["spirit"], 15)
            self.assertEqual(measurements["results"]["search"]["samples"], 100)
            self.assertEqual(measurements["results"]["intake"]["samples"], 50)
            self.assertTrue(measurements["within_thresholds"])
