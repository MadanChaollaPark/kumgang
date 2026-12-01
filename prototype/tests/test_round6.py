"""복구, 자료 이관, 배포 및 기부금발급내역 회귀 검사."""

from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import urlencode
import unittest

from test_web import BufferedHTTPConnection, PROTOTYPE, WebFixture, auth, db, svc
from kumgang import maintenance, transfer


def make_v4_db(path):
    password = secrets.token_urlsafe(16)
    schema = Path(__file__).with_name("fixtures") / "schema_v4.sql"
    with closing(db.connect(path)) as conn:
        conn.executescript(schema.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO app_meta VALUES ('demo_seed', '1')")
        admin_id = auth.create_user(conn, "admin", "가상 관리자", auth.ADMIN, password)
        households = []
        for serial, name in enumerate(("가상하나", "가상두리"), 1):
            household_id = conn.execute("""
                INSERT INTO household (chukwon_no, kind, created_on) VALUES (?, '신도', ?)
            """, (f"{serial:06d}", db.today().isoformat())).lastrowid
            head = conn.execute("""
                INSERT INTO member (household_id, name, relation, calendar, ord)
                VALUES (?, ?, '본인', '양', 1)
            """, (household_id, name)).lastrowid
            conn.execute("UPDATE household SET head_member_id = ? WHERE id = ?", (head, household_id))
            households.append(household_id)
        conn.execute("INSERT INTO member (household_id, name, relation, calendar, ord) "
                     "VALUES (?, '가상가족', '외손녀', '양', 2)", (households[0],))
        auth.audit(conn, auth.get_user(conn, admin_id), "fixture.created", "database", None, {})
    return password



def sync_run_hashes(report, screenshots):
    """Rewrite RUN-block hash rows from the copied PNGs so a lane's regenerated or added captures
    (applied before the driver's walkthrough run refreshes REPORT.md) do not mask the rule under test.
    Rows for absent files are left unchanged."""
    def replace(match):
        path = screenshots / match[1].removeprefix("screenshots/")
        if not path.is_file():
            return match[0]
        data = path.read_bytes()
        return f"| `{match[1]}` | `{sha256(data).hexdigest()}` | {len(data)} |"
    text = report.read_text(encoding="utf-8")
    report.write_text(re.sub(r"^\| `(screenshots/[^\s`]+\.png)` \| `[0-9a-f]{64}` \| [0-9]+ \|$",
                             replace, text, flags=re.M), encoding="utf-8")

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        parent = PROTOTYPE / "data"
        parent.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=parent)))
        self.source = self.root / "source.db"
        self.backup = self.root / "backup.db"
        self.destination = self.root / "destination.db"
        self.password = make_v4_db(self.source)

    def cli(self, path, action, backup, *, password=None):
        command = [sys.executable, str(PROTOTYPE / "run.py"), "--db", str(path), action, str(backup)]
        env = os.environ.copy()
        if password is not None:
            command.extend(("--actor", "admin"))
            env["KUMGANG_ACTOR_PASSWORD"] = password
        return subprocess.run(command, capture_output=True, text=True, env=env, timeout=10)

    def assert_signs_in(self, path, password):
        server = SimpleNamespace(server_port=8765, db_path=path)
        with closing(BufferedHTTPConnection(server)) as client:
            client.request("POST", "/login", f"username=admin&password={password}",
                           {"Content-Type": "application/x-www-form-urlencoded"})
            response = client.getresponse()
            self.assertEqual(response.status, 303, response.read())
            self.assertIn("Set-Cookie", response.headers)

    def assert_restored(self, path, *, recovery=None):
        with closing(db.connect(path)) as conn:
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM household").fetchone()[0], 2)
            self.assertIsNone(auth.verify_audit_chain(conn))
            audit = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(audit["action"], "maintenance.restore")
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail.get("recovery"), recovery)
            self.assertEqual(detail["backup_sha256"], sha256(self.backup.read_bytes()).hexdigest())
            self.assertEqual(detail["actor_username"], "admin")
        self.assert_signs_in(path, self.password)

    def test_backup_of_schema4_database_with_current_launcher(self):
        before = sha256(self.source.read_bytes()).digest()
        result = self.cli(self.source, "--backup", self.backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(db.connect(self.backup)) as conn:
            self.assertEqual(db.check_schema_version(conn), 4)
            self.assertIsNone(auth.verify_audit_chain(conn))
        self.assertEqual(sha256(self.source.read_bytes()).digest(), before)

    def test_restore_schema4_backup_onto_schema4_and_schema5_destinations(self):
        result = self.cli(self.source, "--backup", self.backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        backup_hash = sha256(self.backup.read_bytes()).digest()
        for version in sorted({4, 5, db.SCHEMA_VERSION}):
            with self.subTest(version=version):
                path = self.root / f"destination-{version}.db"
                destination_password = make_v4_db(path)
                if version != 4:
                    with closing(db.connect(path)) as conn:
                        db.init(conn)
                        if version == 5 and db.SCHEMA_VERSION != 5:
                            for table in ("import_match", "import_member_match"):
                                conn.execute(f"ALTER TABLE {table} DROP COLUMN applied_hash")
                        conn.execute(f"PRAGMA user_version = {version}")
                restored = self.cli(path, "--restore", self.backup, password=destination_password)
                self.assertEqual(restored.returncode, 0, restored.stderr)
                self.assert_restored(path)
        self.assertEqual(sha256(self.backup.read_bytes()).digest(), backup_hash)

    def test_restore_into_missing_destination_with_backup_admin(self):
        result = self.cli(self.source, "--backup", self.backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        restored = self.cli(self.destination, "--restore", self.backup, password=self.password)
        self.assertEqual(restored.returncode, 0, restored.stderr)
        if os.name != "nt":
            self.assertEqual(self.destination.stat().st_mode & 0o777, 0o600)
        self.assert_restored(self.destination, recovery="missing_destination")

    def test_restore_into_missing_destination_rejects_wrong_password(self):
        result = self.cli(self.source, "--backup", self.backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        restored = self.cli(self.destination, "--restore", self.backup, password=secrets.token_urlsafe(16))
        self.assertEqual(restored.returncode, 1)
        self.assertIn("사용 중인 관리자 계정과 비밀번호", restored.stderr)
        self.assertFalse(self.destination.exists())

    def damage_title(self, path):
        with closing(db.connect(path)) as conn:
            db.init(conn)
            conn.execute("ALTER TABLE schedule DROP COLUMN title")

    def test_restore_refuses_snapshot_missing_column_without_touching_destination(self):
        result = self.cli(self.source, "--backup", self.backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.damage_title(self.backup)
        before = sha256(self.source.read_bytes()).digest()
        restored = self.cli(self.source, "--restore", self.backup, password=self.password)
        self.assertEqual(restored.returncode, 1)
        self.assertIn("백업에 필요한 열이 없습니다. schedule.title", restored.stderr)
        self.assertEqual(sha256(self.source.read_bytes()).digest(), before)
        self.assertFalse(list(self.root.glob("*.pre-restore-*")))

    def test_backup_refuses_source_missing_column(self):
        self.damage_title(self.source)
        result = self.cli(self.source, "--backup", self.backup)
        self.assertEqual(result.returncode, 1)
        self.assertIn("백업에 필요한 열이 없습니다. schedule.title", result.stderr)
        self.assertFalse(self.backup.exists())

    def test_restore_clears_backup_sessions_during_missing_file_recovery(self):
        with closing(db.connect(self.source)) as conn:
            db.init(conn)
            token = auth.sign_in(conn, "admin", self.password)
        self.assertTrue(token)
        maintenance.backup_database(self.source, self.backup)
        maintenance.restore_database(self.destination, self.backup, "admin", self.password)
        with closing(db.connect(self.destination)) as conn:
            self.assertIsNone(auth.session_user(conn, token))
            self.assertIsNone(auth.verify_audit_chain(conn))
        with closing(db.connect(self.backup)) as conn:
            self.assertIsNotNone(auth.session_user(conn, token, refresh=False))

    def test_restore_refuses_broken_foreign_keys_and_audit_chain(self):
        for defect, message in (("foreign_key", "무결성 검사"), ("audit", "감사 기록 연결 검사")):
            with self.subTest(defect=defect):
                backup = self.root / f"{defect}.db"
                maintenance.backup_database(self.source, backup)
                with closing(db.connect(backup)) as conn:
                    if defect == "foreign_key":
                        conn.execute("PRAGMA foreign_keys = OFF")
                        conn.execute("UPDATE member SET household_id = 9999 WHERE id = 1")
                    else:
                        conn.execute("DROP TRIGGER audit_log_no_update")
                        conn.execute("UPDATE audit_log SET hash = '가상 손상' WHERE action = 'fixture.created'")
                before = self.source.read_bytes()
                with self.assertRaisesRegex(ValueError, message):
                    maintenance.restore_database(self.source, backup, "admin", self.password)
                self.assertEqual(self.source.read_bytes(), before)
                self.assertFalse(list(self.root.glob("*.pre-restore-*")))

    def test_backup_reports_a_korean_error_when_validation_migration_fails(self):
        with closing(db.connect(self.source)) as conn:
            conn.execute("ALTER TABLE app_user RENAME COLUMN username TO missing_username")
        before = self.source.read_bytes()
        with self.assertRaisesRegex(ValueError, "백업 구조를 확인할 수 없습니다."):
            maintenance.backup_database(self.source, self.backup)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.source.read_bytes(), before)


class ImportTests(WebFixture):
    in_process = True

    def form(self, extension, data, stage, **choices):
        return {"extension": "." + extension, "payload": urlsafe_b64encode(data).decode(),
                "stage": stage, **choices}

    def confirm(self, extension, data, page, **choices):
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', page)
        self.assertIsNotNone(token, page)
        status, _, html = self.request("/admin/import", {
            **self.form(extension, data, "commit", **choices), "review_token": token[1],
        })
        self.assertEqual(status, 200, html)
        self.assertIn("가져오기 대조 결과", html)
        return html

    def test_reimport_same_file_keeps_later_correction(self):
        headers = ("축원번호", "대주", "휴대전화")
        data = transfer.write_csv([headers, ("91000", "가상다시봄", "010-0000-1111")])
        status, _, page = self.upload("members.csv", data)
        self.assertEqual(status, 200, page)
        self.confirm("csv", data, page)
        with closing(db.connect(self.db_path)) as conn:
            household, = svc.search_households(conn, "091000", "축원번호")
            household_id = household["id"]
            for table in ("import_match", "import_member_match"):
                self.assertRegex(conn.execute(f"SELECT applied_hash FROM {table}").fetchone()[0], r"^[0-9a-f]{64}$")
        self.submit(f"/chukwon/{household_id}", {"kind": "신도", "mobile": "010-0000-2222"}, "household-saved")
        status, _, page = self.upload("members.csv", data)
        self.assertEqual(status, 200, page)
        self.assertIn("이전에 반영된 행(이후 수정 유지)", page)
        before = self.db_path.read_bytes()
        with closing(db.connect(self.db_path)) as conn:
            counts = transfer.dry_run(conn, "members.csv", data).counts
            self.assertEqual((counts[transfer.UPDATE], counts[transfer.SAME]), (0, 1))
            edited = transfer.write_csv([headers, ("91000", "가상다시봄", "010-0000-3333")])
            self.assertEqual(transfer.dry_run(conn, "members.csv", edited).counts[transfer.AMBIGUOUS], 1)
        self.confirm("csv", data, page)
        self.assertEqual(self.db_path.read_bytes(), before)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_household(conn, household_id)["mobile"], "010-0000-2222")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'import.commit'").fetchone()[0],
                             1)
        self.submit(f"/chukwon/{household_id}/delete", {}, "household-deleted")
        status, _, page = self.upload("members.csv", data)
        self.assertEqual(status, 200, page)
        self.assertIn("이전에 반영된 행(이후 수정 유지)", page)
        self.confirm("csv", data, page)
        with closing(db.connect(self.db_path)) as conn:
            self.assertFalse(svc.search_households(conn, "091000", "축원번호"))

    def exercise_number_collision(self, extension, writer):
        with closing(db.connect(self.db_path)) as conn:
            existing = svc.get_household(conn, 1)
            svc.save_member(conn, 1, existing["head_member_id"], name="가상하나")
            ledger_ids = [row["id"] for row in svc.ledger_rows(conn, household_id=1)]
            self.assertTrue(ledger_ids)
        data = writer([("축원번호", "대주", "휴대전화"), ("000001", "가상두리", "010-0000-9632")])
        status, _, page = self.upload("members." + extension, data)
        self.assertEqual(status, 200, page)
        for label in ("검토 필요", "축원번호가 같은 다른 세대일 수 있습니다.", "현재 값", "가져올 값",
                      "가상하나", "가상두리", "기존 세대 #000001 갱신", "새 세대로 추가", "건너뛰기"):
            self.assertIn(label, page)
        self.assertNotIn('name="review_token"', page)
        before = self.db_path.read_bytes()
        status, _, rejected = self.request("/admin/import", self.form(extension, data, "commit"))
        self.assertEqual(status, 409, rejected)
        self.assertIn("다시 검토해 주세요.", rejected)
        self.assertEqual(self.db_path.read_bytes(), before)
        choices = {"choice_2": "new"}
        status, _, reviewed = self.request("/admin/import", self.form(extension, data, "review", **choices))
        self.assertEqual(status, 200, reviewed)
        self.confirm(extension, data, reviewed, **choices)
        with closing(db.connect(self.db_path)) as conn:
            added, = svc.search_households(conn, "가상두리")
            self.assertNotEqual(added["chukwon_no"], "000001")
            self.assertEqual(svc.get_household(conn, 1)["head_name"], "가상하나")
            self.assertEqual(svc.get_household(conn, 1)["mobile"], existing["mobile"])
            for ledger_id in ledger_ids:
                self.assertEqual(svc.get_ledger(conn, ledger_id)["household_id"], 1)

    def test_import_number_collision_requires_choice_and_shows_current_head(self):
        self.exercise_number_collision("csv", transfer.write_csv)

    def test_import_number_collision_xlsx(self):
        self.exercise_number_collision("xlsx", transfer.write_xlsx)

    def test_import_commit_audit_lists_changed_record_ids_and_fields(self):
        data = transfer.write_csv([("축원번호", "대주", "도로명주소", "성명", "관계"),
                                   ("1", "김하늘", "<span>가상 주소</span>", "가상가족", "외손녀")])
        status, _, page = self.upload("members.csv", data)
        self.assertEqual(status, 200, page)
        self.assertIn("&lt;span&gt;가상 주소&lt;/span&gt;", page)
        self.assertNotIn("<span>가상 주소</span>", page)
        choice = {"choice_2": "1"}
        status, _, review = self.request("/admin/import", self.form("csv", data, "review", **choice))
        self.assertEqual(status, 200, review)
        self.confirm("csv", data, review, **choice)
        with closing(db.connect(self.db_path)) as conn:
            detail = json.loads(conn.execute("SELECT detail_json FROM audit_log WHERE action = 'import.commit'")
                                .fetchone()[0])
            family_id, = [item["id"] for item in svc.members(conn, 1) if item["name"] == "가상가족"]
            self.assertEqual(detail["households"], [
                {"id": 1, "chukwon_no": "000001", "action": transfer.UPDATE, "fields": ["road_addr"]},
            ])
            member, = detail["members"]
            self.assertEqual((member["id"], member["action"]), (family_id, transfer.NEW))
            self.assertIn("relation", member["fields"])
            self.assertNotIn("외손녀", json.dumps(detail, ensure_ascii=False))
            self.assertEqual(detail["truncated"], 0)

    def test_export_reimport_round_trip_with_free_text_relationship(self):
        relationships = ("외손녀", "사촌형")
        for relation in relationships:
            fields = {"name": f"가상{relation}", "relation": relation, "calendar": "양"}
            self.submit("/chukwon/1/member/new", fields, "member-saved")
        exports = {}
        for extension in ("csv", "xlsx"):
            status, _, exports[extension] = self.request_bytes(f"/export/members.{extension}")
            self.assertEqual(status, 200)
        for extension, data in exports.items():
            with self.subTest(extension=extension):
                fresh = self.db_path.with_name(f"fresh-{extension}.db")
                with closing(db.connect(fresh)) as conn:
                    db.init(conn)
                    auth.create_user(conn, "admin", "가상 관리자", auth.ADMIN, self.passwords["admin"])
                    review = transfer.dry_run(conn, f"members.{extension}", data)
                    self.assertEqual(review.counts[transfer.ERROR], 0)
                self.server.db_path = fresh
                self.cookies["admin"] = self.login_as("admin")
                status, _, page = self.upload("members." + extension, data)
                self.assertEqual(status, 200, page)
                self.confirm(extension, data, page)
                with closing(db.connect(fresh)) as conn:
                    self.assertEqual({member["relation"] for member in svc.members(conn, 1)
                                      if member["name"] in {"가상외손녀", "가상사촌형"}}, set(relationships))


class PackagingTests(unittest.TestCase):
    def setUp(self):
        parent = PROTOTYPE / "data"
        parent.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=parent)))

    def test_package_requires_all_linked_screenshots(self):
        source = PROTOTYPE.parent
        for directory in ("tools", "walkthroughs"):
            copytree(source / directory, self.root / directory,
                     ignore=lambda _path, files: {"g_reconciled.png", "__pycache__"}.intersection(files))
        for name in ("PARITY_MATRIX.md", "README.md"):
            (self.root / name).write_bytes((source / name).read_bytes())
        with (self.root / "PARITY_MATRIX.md").open("a") as matrix:
            matrix.write("\n[추가 화면](walkthroughs/screenshots/fictional_missing.png)\n")
        sync_run_hashes(self.root / "walkthroughs/REPORT.md", self.root / "walkthroughs/screenshots")
        result = subprocess.run([sys.executable, "-B", str(self.root / "tools/package.py")], cwd=self.root,
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("화면 캡처가 없습니다.", result.stderr)
        for name in ("g_reconciled.png", "fictional_missing.png"):
            self.assertIn(f"walkthroughs/screenshots/{name}", result.stderr)

    def test_report_run_block_lists_png_hashes(self):
        from walkthroughs.run_walkthroughs import report_run

        report = self.root / "report.md"
        report.write_text("앞\n<!-- RUN:BEGIN -->\n이전\n<!-- RUN:END -->\n뒤\n")
        images = {"가.png": b"fictional-first", "나.png": b"fictional-second"}
        for name, image in images.items():
            (self.root / name).write_bytes(image)
        started = datetime(2026, 11, 23, 9, 10, 11, tzinfo=db.KST)
        finished = datetime(2026, 11, 23, 9, 12, 13, tzinfo=db.KST)
        report_run(report, self.root, images, started, finished, 7)
        generated = report.read_text()
        self.assertTrue(generated.startswith("앞\n<!-- RUN:BEGIN -->\n"))
        self.assertTrue(generated.endswith("<!-- RUN:END -->\n뒤\n"))
        self.assertNotIn("이전", generated)
        self.assertIn("실행 시작 2026-11-23 09:10:11 KST · 종료 2026-11-23 09:12:13 KST", generated)
        self.assertIn("통과 7 · 실패 0 · 건너뜀 0 · 종료 코드 0", generated)
        for name, image in images.items():
            self.assertIn(f"| `screenshots/{name}` | `{sha256(image).hexdigest()}` | {len(image)} |", generated)


class DonorStatementTests(WebFixture):
    in_process = True

    def issue(self, conn, donor, amount, *dates):
        account_id = conn.execute("SELECT id FROM account WHERE name = '시주금' AND level = '목'").fetchone()[0]
        ledger_ids = [svc.add_ledger(conn, tx_date=day, direction="수입", account_id=account_id,
                                     household_id=1, payer_name=donor, amount=amount) for day in dates]
        return svc.issue_receipt(conn, 1, int(dates[0][:4]), ledger_ids, donor_name=donor)

    def statement(self, **fields):
        return "/receipts/statement?" + urlencode(fields, doseq=True)

    def test_donor_statement_totals_exclude_voided_and_match_receipts(self):
        with closing(db.connect(self.db_path)) as conn:
            first = self.issue(conn, "가상기부자", 25_000, "2026-02-01", "2026-03-01")
            second = self.issue(conn, "가상기부자", 30_000, "2026-04-01")
            cancelled = self.issue(conn, "가상기부자", 40_000, "2026-05-01")
            svc.void_receipt(conn, cancelled, "가상 정정")
            issued = [svc.get_receipt(conn, item) for item in (first, second)]
            voided = svc.get_receipt(conn, cancelled)
            self.assertEqual(sum(row["total"] for row in issued), 80_000)
        path = self.statement(household=1, year=2026, donor="가상기부자")
        status, _, page = self.request(path, headers=self.as_user("clerk"))
        self.assertEqual(status, 200, page)
        self.assertEqual(self.request(path, headers=self.as_user("viewer"))[0], 403)
        active, cancelled_section = page.split("취소된 발급", 1)
        for row in issued:
            self.assertIn(row["receipt_no"], active)
        self.assertIn("2026-02-01 ~ 2026-03-01", active)
        self.assertIn("80,000원</strong> <span>금 팔만원정", active)
        self.assertNotIn(voided["receipt_no"], active)
        self.assertIn(voided["receipt_no"], cancelled_section)
        self.assertIn("(직인)", page)
        subset = self.get(self.statement(ids=(second, cancelled)), "금 삼만원정")
        self.assertNotIn(issued[0]["receipt_no"], subset)
        self.get(self.statement(ids=str(cancelled)), "금 영원정")

    def test_donor_statement_rejects_mixed_donors(self):
        with closing(db.connect(self.db_path)) as conn:
            first = self.issue(conn, "가상기부하나", 20_000, "2026-02-01")
            different_donor = self.issue(conn, "가상기부둘", 30_000, "2026-03-01")
            different_year = self.issue(conn, "가상기부하나", 30_000, "2025-04-01")
        for second in (different_donor, different_year):
            status, _, page = self.request(self.statement(ids=f"{first},{second}"))
            self.assertEqual(status, 422, page)
            self.assertIn("같은 축원, 기부자 및 기부 연도", page)
        self.assertEqual(self.request("/receipts/statement")[0], 422)
        self.assertEqual(self.request(self.statement(ids=(first, 9999)))[0], 422)

    def test_receipt_history_sort_whitelist(self):
        with closing(db.connect(self.db_path)) as conn:
            higher = self.issue(conn, "가상기부자", 82_000, "2026-02-01")
            lower = self.issue(conn, "가상기부자", 23_000, "2026-03-01")
            conn.execute("UPDATE receipt SET issued_on = '2026-01-01' WHERE id = ?", (lower,))
        first, second = f"/receipts/{higher}/print", f"/receipts/{lower}/print"
        for mode in ("date", "no", "amount"):
            page = self.get(f"/receipts?sort={mode}", "기부금영수증 발급내역")
            expected = (second, first) if mode == "no" else (first, second)
            self.assertLess(page.index(expected[0]), page.index(expected[1]))
        default = self.get("/receipts", "발급일순")
        self.assertLess(default.index(first), default.index(second))
        invalid = "/receipts?" + urlencode({"sort": "total DESC; DROP TABLE receipt"})
        status, _, page = self.request(invalid)
        self.assertEqual(status, 422, page)
        self.assertIn("발급내역 정렬을(를) 목록에서 골라 주세요.", page)
        self.get("/receipts", "가상기부자")

    def test_donor_statement_escapes_donor_name(self):
        donor = '<img src=x onerror="alert(1)">'
        with closing(db.connect(self.db_path)) as conn:
            self.issue(conn, donor, 55_000, "2026-02-01")
        page = self.get(self.statement(household=1, year=2026, donor=donor), "&lt;img src=x onerror=")
        self.assertNotIn(donor, page)
        self.assertIn("55,000원", page)
