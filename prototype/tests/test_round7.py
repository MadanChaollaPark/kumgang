"""복원, 명세서, 배포 및 이관 검토 회귀 검사."""

from contextlib import closing
from base64 import urlsafe_b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import urlencode
import unittest
from unittest.mock import patch

from test_web import BufferedHTTPConnection, PROTOTYPE, WebFixture, auth, db, svc
from kumgang import maintenance, transfer


class DamagedDestinationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=PROTOTYPE)))
        self.source = self.root / "source.db"
        self.backup = self.root / "backup.db"
        self.destination = self.root / "current.db"
        self.password = secrets.token_urlsafe(16)
        with closing(db.connect(self.source)) as conn:
            db.init(conn)
            conn.execute("INSERT INTO app_meta VALUES ('demo_seed', '1')")
            auth.create_user(conn, "admin", "가상 관리자", auth.ADMIN, self.password)
        maintenance.backup_database(self.source, self.backup)
        copyfile(self.source, self.destination)

    def restore(self, destination=None, backup=None):
        return subprocess.run([
            sys.executable, str(PROTOTYPE / "run.py"), "--db", str(destination or self.destination),
            "--restore", str(backup or self.backup), "--actor", "admin",
        ], text=True, capture_output=True, timeout=10,
            env={**os.environ, "KUMGANG_ACTOR_PASSWORD": self.password})

    def assert_restored(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.restored_detail()

    def restored_detail(self):
        with closing(db.connect(self.destination)) as conn:
            self.assertIn("title", db.column_names(conn, "schedule"))
            self.assertIsNone(auth.verify_audit_chain(conn))
            row = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(row["action"], "maintenance.restore")
            return json.loads(row["detail_json"])

    def test_restore_healthy_backup_over_destination_missing_column(self):
        with closing(db.connect(self.destination)) as conn:
            conn.execute("ALTER TABLE schedule DROP COLUMN title")
        damaged_hash = sha256(self.destination.read_bytes()).digest()
        detail = self.assert_restored(self.restore())
        self.assertIn("schedule.title", " ".join(detail["destination_damaged"]))
        retained, = self.root.glob("current.db.pre-restore-*")
        self.assertEqual(sha256(retained.read_bytes()).digest(), damaged_hash)
        if os.name != "nt":
            self.assertEqual(retained.stat().st_mode & 0o777, 0o600)
        server = SimpleNamespace(server_port=8765, db_path=self.destination)
        with closing(BufferedHTTPConnection(server)) as client:
            client.request("POST", "/login", urlencode({"username": "admin", "password": self.password}),
                           {"Content-Type": "application/x-www-form-urlencoded"})
            logged_in = client.getresponse()
            self.assertEqual(logged_in.status, 303, logged_in.read())
            cookie = logged_in.headers["Set-Cookie"].split(";")[0]
        with closing(BufferedHTTPConnection(server)) as client:
            client.request("GET", "/schedule", headers={"Cookie": cookie})
            page = client.getresponse()
            self.assertEqual(page.status, 200)
            self.assertIn("전체일정", page.read().decode())

    def test_restore_over_destination_with_broken_audit_chain(self):
        with closing(db.connect(self.destination)) as conn:
            conn.execute("DROP TRIGGER audit_log_no_update")
            conn.execute("UPDATE audit_log SET hash = '가상 손상' WHERE id = 1")
        detail = self.assert_restored(self.restore())
        self.assertEqual(detail["pre_restore_audit_count"], 1)
        self.assertIn("현재 자료 파일의 감사 기록 연결 검사", " ".join(detail["destination_damaged"]))

    def test_restore_over_destination_with_unreadable_audit(self):
        with closing(db.connect(self.destination)) as conn:
            conn.execute("DROP TABLE audit_log")
        maintenance.restore_database(self.destination, self.backup, "admin", self.password)
        detail = self.restored_detail()
        self.assertIsNone(detail["pre_restore_audit_count"])
        self.assertIn("audit_log", " ".join(detail["destination_damaged"]))

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_windows_restore_refuses_an_open_destination(self):
        before = self.destination.read_bytes()
        with closing(db.connect(self.destination)) as other:
            self.assertEqual(other.execute("SELECT COUNT(*) FROM app_user").fetchone()[0], 1)
            with self.assertRaisesRegex(ValueError, "사용하는 작업이 끝난 뒤"):
                maintenance.restore_database(self.destination, self.backup, "admin", self.password)
        self.assertEqual(self.destination.read_bytes(), before)
        self.assertEqual(list(self.root.glob("current.db.pre-restore-*")), [])

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_windows_restore_keeps_a_change_before_the_replacement_guard(self):
        from kumgang import windows_restore

        install_snapshot = windows_restore.install_snapshot

        def write_before_install(database, snapshot, previous, target):
            with closing(db.connect(database)) as conn:
                conn.execute("INSERT INTO setting VALUES ('concurrent-write', 'retained')")
            return install_snapshot(database, snapshot, previous, target)

        with patch.object(windows_restore, "install_snapshot", side_effect=write_before_install):
            with self.assertRaisesRegex(ValueError, "확인 중 자료가 변경"):
                maintenance.restore_database(self.destination, self.backup, "admin", self.password)
        with closing(db.connect(self.destination)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM setting WHERE key = 'concurrent-write'").fetchone()[0],
                             "retained")
        self.assertEqual(list(self.root.glob("current.db.pre-restore-*")), [])

    def test_restore_refuses_when_destination_admin_unreadable(self):
        with closing(db.connect(self.destination)) as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("DROP TABLE app_user")
        before = sha256(self.destination.read_bytes()).digest()
        result = self.restore()
        self.assertEqual(result.returncode, 1)
        self.assertIn(maintenance.DESTINATION_ADMIN_ERROR, result.stderr)
        with self.assertRaisesRegex(ValueError, maintenance.DESTINATION_ADMIN_ERROR):
            maintenance.restore_database(self.destination, self.backup, "admin", self.password)
        self.assertEqual(sha256(self.destination.read_bytes()).digest(), before)

    def test_restore_describes_schema4_destination_damage(self):
        from test_round6 import make_v4_db

        current = self.root / "legacy.db"
        legacy_password = make_v4_db(current)
        with closing(db.connect(current)) as conn:
            conn.execute("ALTER TABLE schedule DROP COLUMN title")
        self.destination = current
        maintenance.restore_database(current, self.backup, "admin", legacy_password)
        reasons = self.restored_detail()["destination_damaged"]
        self.assertEqual(reasons, ["현재 자료 파일에 필요한 열이 없습니다. schedule.title"])

    def test_restore_error_messages_name_the_failing_file(self):
        broken = self.root / "broken.db"
        copyfile(self.backup, broken)
        with closing(db.connect(broken)) as conn:
            conn.execute("ALTER TABLE schedule DROP COLUMN title")
        result = self.restore(backup=broken)
        self.assertEqual(result.returncode, 1)
        self.assertIn("백업 파일의", result.stderr)
        self.assertNotIn("현재 자료 파일", result.stderr)
        with closing(db.connect(self.destination)) as conn:
            conn.execute("DROP TRIGGER audit_log_no_update")
            conn.execute("UPDATE audit_log SET hash = '가상 손상'")
        result = self.restore()
        detail = self.assert_restored(result)
        self.assertNotIn("백업", result.stderr + " ".join(detail["destination_damaged"]))

    def test_wal_origin_backup_restores_twice(self):
        with closing(db.connect(self.source)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode = WAL").fetchone()[0], "wal")
            conn.execute("INSERT INTO setting VALUES ('가상', '가상 기입')")
            backup = self.root / "wal-backed.db"
            maintenance.backup_database(self.source, backup)
        original = sha256(backup.read_bytes()).digest()
        for name in ("first.db", "second.db"):
            result = self.restore(destination=self.root / name, backup=backup)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(list(self.root.glob("wal-backed.db-*")))
            self.assertEqual(sha256(backup.read_bytes()).digest(), original)
            with closing(db.connect(self.root / name)) as conn:
                self.assertEqual(conn.execute("SELECT value FROM setting WHERE key = '가상'").fetchone()[0], "가상 기입")
                self.assertIsNone(auth.verify_audit_chain(conn))


class ReceiptIdentityTests(WebFixture):
    in_process = True
    donor = "가상동명"
    first_identifier = "800101-*******"
    second_identifier = "900202-*******"

    def issue(self, conn, amount, date, identifier):
        account = conn.execute("SELECT id FROM account WHERE level = '목' AND name = '시주금'").fetchone()[0]
        line = svc.add_ledger(conn, tx_date=date, direction="수입", account_id=account, amount=amount,
                              household_id=1, payer_name=self.donor)
        receipt = svc.issue_receipt(conn, 1, 2026, [line], donor_name=self.donor, donor_birth=identifier)
        return receipt, line

    def pair(self, other_identifier):
        with closing(db.connect(self.db_path)) as conn:
            first, _ = self.issue(conn, 20_000, "2026-02-01", self.first_identifier)
            second, _ = self.issue(conn, 30_000, "2026-03-01", other_identifier)
        return first, second

    def statement(self, **fields):
        return self.request("/receipts/statement?" + urlencode(fields, doseq=True), headers=self.as_user("clerk"))

    def test_donor_statement_rejects_conflicting_identifiers_by_ids(self):
        first, second = self.pair(self.second_identifier)
        status, _, html = self.statement(ids=f"{first},{second}")
        self.assertEqual(status, 422, html)
        self.assertIn(svc.DONOR_ID_MISMATCH, html)
        self.assertNotIn("50,000", html)

    def test_donor_statement_household_path_requires_identifier_choice(self):
        first, _ = self.pair(self.second_identifier)
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("UPDATE receipt SET donor_birth = ? WHERE id = ?", (f" {self.first_identifier} ", first))
        filters = {"household": 1, "year": 2026, "donor": self.donor}
        status, _, html = self.statement(**filters)
        self.assertEqual(status, 422, html)
        self.assertNotIn("50,000", html)
        for identifier in (self.first_identifier, self.second_identifier):
            self.assertIn(f'birth={identifier.replace("*", "%2A")}', html)
            self.assertIn(identifier, html)
        status, _, html = self.statement(**filters, birth=self.first_identifier)
        self.assertEqual(status, 200, html)
        self.assertIn("20,000원</strong>", html)
        self.assertIn(self.first_identifier, html)
        self.assertNotIn("30,000원", html)

    def test_donor_statement_mixed_known_and_unknown_identifier_rejected(self):
        first, second = self.pair(None)
        for missing in ("   ", svc.MASKED_DONOR_ID):
            with closing(db.connect(self.db_path)) as conn:
                conn.execute("UPDATE receipt SET donor_birth = ? WHERE id = ?", (missing, second))
            status, _, html = self.statement(ids=(first, second))
            self.assertEqual(status, 422, html)
            self.assertIn(svc.DONOR_ID_UNKNOWN, html)
            self.assertNotIn("50,000", html)
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("UPDATE receipt SET donor_birth = '' WHERE id = ?", (first,))
        status, _, html = self.statement(ids=(first, second))
        self.assertEqual(status, 200, html)
        self.assertIn("기부자 식별번호 미기재", html)
        self.assertIn("50,000원</strong>", html)

    def test_donor_statement_void_and_reissue_total(self):
        with closing(db.connect(self.db_path)) as conn:
            first, ledger_id = self.issue(conn, 40_000, "2026-02-01", self.first_identifier)
            first_no = svc.get_receipt(conn, first)["receipt_no"]
            svc.void_receipt(conn, first, "가상 시주금 정정")
            conn.execute("UPDATE ledger SET amount = 45000 WHERE id = ?", (ledger_id,))
            second = svc.issue_receipt(conn, 1, 2026, [ledger_id], donor_name=self.donor,
                                       donor_birth=self.first_identifier)
        status, _, html = self.statement(ids=(first, second))
        self.assertEqual(status, 200, html)
        issued, cancelled = html.split("취소된 발급", 1)
        self.assertIn("45,000원</strong> <span>금 사만오천원정", issued)
        self.assertNotIn(first_no, issued)
        self.assertIn(first_no, cancelled)
        self.assertIn("40,000원", cancelled)


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=PROTOTYPE)))
        source = PROTOTYPE.parent
        (self.root / "tools").mkdir()
        (self.root / "walkthroughs/screenshots").mkdir(parents=True)
        for name in ("tools/package.py", "tools/check_release.py", "PARITY_MATRIX.md",
                     "walkthroughs/REPORT.md", "walkthroughs/screenshots/a_household.png"):
            copyfile(source / name, self.root / name)
        self.report = self.root / "walkthroughs/REPORT.md"
        self.output = self.root / "output.zip"

    def reject(self, message):
        result = subprocess.run([sys.executable, "-B", "tools/package.py", "--output", str(self.output)], cwd=self.root,
                                text=True, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.output.exists())

    def test_package_rejects_missing_run_block(self):
        before, _, run = self.report.read_text().partition("<!-- RUN:BEGIN -->")
        _, _, after = run.partition("<!-- RUN:END -->")
        self.report.write_text(before + after)
        self.reject("브라우저 실행 기록 블록")

    def test_package_rejects_empty_run_block(self):
        before, _, run = self.report.read_text().partition("<!-- RUN:BEGIN -->")
        _, _, after = run.partition("<!-- RUN:END -->")
        self.report.write_text(before + "<!-- RUN:BEGIN -->\n통과 7 · 실패 0 · 건너뜀 0 · 종료 코드 0\n"
                                      + "<!-- RUN:END -->" + after)
        self.reject("화면 해시 목록")

    def test_package_rejects_run_block_with_failures(self):
        source = self.report.read_text()
        match = re.search(r"^통과 ([0-9]+) · 실패 0 · 건너뜀 0 · 종료 코드 0$", source, re.M)
        self.assertIsNotNone(match, "passing run summary not found")
        self.assertGreaterEqual(int(match.group(1)), 7)
        summary = match.group(0)
        for bad in (summary.replace("실패 0", "실패 1"), summary.replace("건너뜀 0", "건너뜀 1"),
                    summary.replace("종료 코드 0", "종료 코드 77")):
            with self.subTest(summary=bad):
                self.report.write_text(source.replace(summary, bad))
                self.reject("유효하지 않은 종료 요약")

    def test_package_rejects_hash_mismatch(self):
        source = self.report.read_text()
        damaged, count = re.subn(r"(\| `screenshots/a_household\.png` \| `)[0-9a-f]{64}",
                                 lambda match: match[1] + "0" * 64, source)
        self.assertEqual(count, 1)
        self.report.write_text(damaged)
        self.reject("화면 캡처가 일치하지 않습니다. walkthroughs/screenshots/a_household.png")

    def test_release_wrapper_keeps_previous_zip_on_failed_check(self):
        from zipfile import ZipFile

        candidate = self.root / ".release-candidate.zip"
        with ZipFile(candidate, "w") as archive:
            archive.writestr("RELEASE_MANIFEST.json", '{"files": ["missing"], "sha256": {}}')
        with ZipFile(self.output, "w") as archive:
            archive.writestr("README.md", "가상 이전 배포 파일")
        before = sha256(self.output.read_bytes()).digest()
        result = subprocess.run([sys.executable, "-B", "tools/check_release.py", str(candidate), str(self.output)],
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("배포 목록과 압축을 푼 파일 목록이 일치하지 않습니다", result.stderr)
        self.assertEqual(sha256(self.output.read_bytes()).digest(), before)
        self.assertFalse(candidate.exists())
        self.assertFalse(list(self.root.glob(".release-check.*")))


class ImportIdentityTests(WebFixture):
    in_process = True

    def fields(self, extension, data, stage, **choices):
        return {"stage": stage, "extension": "." + extension,
                "payload": urlsafe_b64encode(data).decode(), **choices}

    def expect_family_review(self, extension, writer):
        with closing(db.connect(self.db_path)) as conn:
            previous = svc.get_member(conn, 1, 2)
            spirit = svc.save_spirit(conn, 1, None, name="가상 연꽃 영가", bokwi_member_id=2)
            event = svc.events(conn, 2026, "일반행사")[0]
            registration = svc.create_registration(conn, event["id"], 1, member_ids=(2,))
        data = writer([
            ("축원번호", "대주", "성명", "관계", "가족번호"),
            ("1", "김하늘", "가상다른사람", "자", "2"),
        ])
        filename = "members." + extension
        status, _, html = self.upload(filename, data)
        self.assertEqual(status, 200, html)
        self.assertIn("가족번호가 같은 다른 사람일 수 있습니다.", html)
        self.assertIn(f"<td>기존 가족 성명</td><td>{previous['name']}</td><td>가상다른사람</td>", html)
        self.assertIn(f"<td>기존 가족 관계</td><td>{previous['relation']}</td><td>자</td>", html)
        for label in ("연결된 영가 (복위)", "연결된 행사 참가"):
            self.assertIn(f"<td>{label}</td><td>1</td>", html)
        for label in ("기존 가족 #2 갱신", "새 가족으로 추가", "건너뛰기"):
            self.assertIn(label, html)
        self.assertIn('<option value="" selected>선택하세요</option>', html)
        self.assertNotIn('name="review_token"', html)
        with closing(db.connect(self.db_path)) as conn:
            before = transfer.table_counts(conn)
            review = transfer.dry_run(conn, filename, data)
            self.assertFalse(review.ready)
            self.assertEqual(review.counts[transfer.AMBIGUOUS], 1)
        self.assertEqual(self.request("/admin/import", self.fields(extension, data, "commit"))[0], 409)
        choice = {"choice_family_2": "new"}
        status, _, html = self.request("/admin/import", self.fields(extension, data, "review", **choice))
        self.assertEqual(status, 200, html)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', html)[1]
        changed_choice = self.fields(extension, data, "commit", choice_family_2="2", review_token=token)
        self.assertEqual(self.request("/admin/import", changed_choice)[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(transfer.table_counts(conn), before)
            actor = auth.get_user(conn, self.user_ids["admin"])
            saved = transfer.save_group

            def fail_after_write(connection, group):
                saved(connection, group)
                raise RuntimeError("가상 롤백 확인")

            with patch.object(transfer, "save_group", side_effect=fail_after_write):
                with self.assertRaisesRegex(RuntimeError, "가상 롤백 확인"):
                    transfer.commit_import(conn, filename, data, {"family_2": "new"}, actor, token)
            self.assertEqual(transfer.table_counts(conn), before)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM import_match").fetchone()[0], 0)
        status, _, html = self.request("/admin/import", self.fields(extension, data, "commit", review_token=token, **choice))
        self.assertEqual(status, 200, html)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(transfer.table_counts(conn), {**before, "member": before["member"] + 1})
            self.assertEqual(dict(svc.get_member(conn, 1, 2)), dict(previous))
            self.assertEqual(svc.get_spirit(conn, 1, spirit)["bokwi_member_id"], 2)
            self.assertEqual([p["member_id"] for p in svc.participants(conn, registration)], [2])
            self.assertEqual(svc.get_member(conn, 1, 2)["name"], previous["name"])
            new, = [row for row in svc.members(conn, 1) if row["name"] == "가상다른사람"]
            self.assertNotEqual(new["id"], 2)
            self.assertEqual(new["relation"], "자")
            self.assertEqual(transfer.dry_run(conn, filename, data).counts[transfer.SAME], 1)

    def test_import_family_number_collision_requires_choice_and_keeps_links(self):
        self.expect_family_review("csv", transfer.write_csv)

    def test_import_family_number_collision_requires_choice_and_keeps_links_xlsx(self):
        self.expect_family_review("xlsx", transfer.write_xlsx)

    def expect_address_review(self, extension, writer):
        with closing(db.connect(self.db_path)) as conn:
            current = svc.get_household(conn, 1)
        data = writer([
            ("축원번호", "대주", "도로명주소"),
            (current["chukwon_no"], current["head_name"], "가상시 이관로 7"),
        ])
        filename = "members." + extension
        status, _, html = self.upload(filename, data)
        self.assertEqual(status, 200, html)
        self.assertIn("연락처로 같은 세대인지 확인할 수 없습니다.", html)
        self.assertIn("기존 세대 #000001 갱신", html)
        self.assertIn("가상시 이관로 7", html)
        self.assertNotIn('name="review_token"', html)
        status, _, html = self.request("/admin/import", self.fields(extension, data, "commit"))
        self.assertEqual(status, 409, html)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_household(conn, 1)["road_addr"], current["road_addr"])
        choice = {"choice_2": "1"}
        status, _, html = self.request("/admin/import", self.fields(extension, data, "review", **choice))
        self.assertEqual(status, 200, html)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', html)[1]
        status, _, html = self.request("/admin/import", self.fields(extension, data, "commit", review_token=token, **choice))
        self.assertEqual(status, 200, html)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_household(conn, 1)["road_addr"], "가상시 이관로 7")

    def test_import_address_change_without_contact_requires_choice(self):
        self.expect_address_review("csv", transfer.write_csv)

    def test_import_address_change_without_contact_requires_choice_xlsx(self):
        self.expect_address_review("xlsx", transfer.write_xlsx)


class CliAccountTests(WebFixture):
    in_process = True
    new_username = "가상신규직원"

    def add_user(self, actor=None, password=None):
        env = {**os.environ, "KUMGANG_NEW_PASSWORD": secrets.token_urlsafe(16)}
        if password is not None:
            env["KUMGANG_ACTOR_PASSWORD"] = password
        command = [sys.executable, str(PROTOTYPE / "run.py"), "--db", str(self.db_path),
                   "--add-user", self.new_username, "--role", auth.ADMIN]
        if actor:
            command.extend(("--actor", actor))
        return subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        with closing(db.connect(self.db_path)) as conn:
            self.assertIsNone(conn.execute("SELECT id FROM app_user WHERE username = ?", (self.new_username,)).fetchone())
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'user.create'").fetchone()[0], 3)

    def test_cli_add_user_requires_admin_actor(self):
        self.assert_refused(self.add_user(), "--actor 관리자아이디")

    def test_cli_add_user_rejects_clerk_actor_and_wrong_password(self):
        for actor, password in (("clerk", self.passwords["clerk"]), ("admin", secrets.token_urlsafe(16))):
            with self.subTest(actor=actor):
                self.assert_refused(self.add_user(actor, password), "사용 중인 관리자 계정과 비밀번호")

    def test_cli_add_user_audit_records_actor_and_role(self):
        result = self.add_user("admin", self.passwords["admin"])
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(db.connect(self.db_path)) as conn:
            row = conn.execute("SELECT * FROM app_user WHERE username = ?", (self.new_username,)).fetchone()
            self.assertEqual(row["role"], auth.ADMIN)
            audit = conn.execute("SELECT * FROM audit_log WHERE action = 'user.create' AND entity_id = ?",
                                 (row["id"],)).fetchone()
            self.assertEqual(audit["actor_id"], self.user_ids["admin"])
            detail = json.loads(audit["detail_json"])
            self.assertEqual((detail["actor_username"], detail["username"], detail["role"]),
                             ("admin", self.new_username, auth.ADMIN))
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_cli_add_user_bootstrap_is_labeled(self):
        self.db_path = self.db_path.with_name("empty.db")
        with patch.dict(os.environ, {"KUMGANG_ADMIN_PASSWORD": secrets.token_urlsafe(16)}):
            result = self.add_user()
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(db.connect(self.db_path)) as conn:
            audits = list(conn.execute("SELECT * FROM audit_log WHERE action = 'user.create' ORDER BY id"))
            self.assertEqual(len(audits), 2)
            self.assertEqual([json.loads(row["detail_json"])["actor"] for row in audits], ["bootstrap", "bootstrap"])
