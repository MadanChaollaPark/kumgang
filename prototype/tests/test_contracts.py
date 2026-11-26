"""Round 8 frozen contracts: lane routes, roles, audit, schema 7, discovery and release gate.

Planner-owned. Builders must keep these tests passing and must not edit this file.
"""

from contextlib import closing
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
import unittest

from test_web import PROTOTYPE, WebFixture, auth, db, svc, web
from test_round6 import make_v4_db
from kumgang import domains, maintenance

ROOT = PROTOTYPE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SAMPLE_ARGS = ("1", "2", "3")


def sample_path(pattern):
    values = iter(SAMPLE_ARGS)
    return re.sub(r"\(\[0-9\]\{1,18\}\)", lambda _: next(values), pattern)


class RouteContractTests(WebFixture):
    in_process = True

    def test_domain_routes_have_roles_handlers_and_no_core_overlap(self):
        core = [(pattern, name) for pattern, name, _ in web.ROUTES if "." not in name]
        seen = set()
        for route in domains.ROUTES:
            with self.subTest(route=route.pattern):
                self.assertNotIn(route.pattern, seen)
                seen.add(route.pattern)
                self.assertTrue(callable(domains.handler(route.name)))
                self.assertTrue(route.roles)
                for method, roles in route.roles.items():
                    self.assertIn(method, ("GET", "POST"))
                    self.assertTrue(set(roles) <= set(auth.ROLES))
                    self.assertEqual(auth.ROLE_POLICY[(route.name, method)], roles)
                    if method == "POST":
                        self.assertNotIn(auth.VIEWER, roles)
                        self.assertIn(route.name, auth.DOMAIN_POST)
                path = sample_path(route.pattern)
                self.assertFalse([name for pattern, name in core if pattern.fullmatch(path)])
                self.assertEqual(web.Handler.find_route(None, path)[0], route.name)

    def test_anonymous_domain_requests_redirect_or_401(self):
        for route in domains.ROUTES:
            path = sample_path(route.pattern)
            with self.subTest(path=path):
                if "GET" in route.roles:
                    status, headers, _ = self.request(path, anonymous=True)
                    self.assertEqual(status, 303)
                    self.assertTrue(headers["Location"].startswith("/login"))
                if "POST" in route.roles:
                    status, _, _ = self.request(path, {"x": "1"}, anonymous=True)
                    self.assertEqual(status, 401)

    def test_denied_domain_requests_are_403_and_audited(self):
        denied = [(route, method) for route in domains.ROUTES for method, roles in route.roles.items()
                  if auth.VIEWER not in roles]
        self.assertTrue(denied)
        for route, method in denied:
            path = sample_path(route.pattern)
            with self.subTest(path=path, method=method):
                fields = {"x": "1"} if method == "POST" else None
                with closing(db.connect(self.db_path)) as conn:
                    before = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'access.denied'").fetchone()[0]
                status, _, body = self.request(path, fields, headers=self.as_user("viewer"))
                self.assertEqual(status, 403)
                self.assertIn(auth.DENIED_ERROR, body)
                with closing(db.connect(self.db_path)) as conn:
                    row = conn.execute("SELECT * FROM audit_log WHERE action = 'access.denied' ORDER BY id DESC LIMIT 1"
                                       ).fetchone()
                    count = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'access.denied'").fetchone()[0]
                    self.assertEqual(count, before + 1)
                    self.assertEqual(json.loads(row["detail_json"])["route"], route.name)
                    self.assertIsNone(auth.verify_audit_chain(conn))

    def test_core_pages_render_lane_entry_links_and_menu(self):
        status, _, body = self.request("/chukwon/1")
        self.assertEqual(status, 200)
        with closing(db.connect(self.db_path)) as conn:
            member = svc.members(conn, 1)[0]
            registration = conn.execute("SELECT id FROM registration ORDER BY id LIMIT 1").fetchone()["id"]
        self.assertIn(f'href="/chukwon/1/member/{member["id"]}/receipt"', body)
        self.assertIn(f'aria-label="{member["name"]} 개인 기부금영수증"', body)
        self.assertIn('href="/rites/new?household=1"', body)
        for path, label, key in domains.NAV:
            self.assertIn(f'href="{path}" data-shortcut="{key}"', body)
            self.assertIn(label, body)
        status, _, body = self.request(f"/intake/{registration}")
        self.assertEqual(status, 200)
        self.assertIn(f'href="/intake/{registration}/extend"', body)
        self.assertIn(f'href="/intake/{registration}/adjust"', body)
        shortcuts = [key for _, _, key in web.NAV]
        self.assertEqual(len(shortcuts), len(set(map(str, shortcuts))))

    def test_domain_modules_have_no_network_clients(self):
        pattern = re.compile(r"^\s*(?:import|from)\s+(socket|smtplib|requests|urllib\.request|http\.client|ftplib)\b",
                             re.M)
        for path in sorted((PROTOTYPE / "kumgang" / "domains").glob("*.py")):
            with self.subTest(path=path.name):
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")))


class SchemaContractTests(unittest.TestCase):
    def setUp(self):
        (PROTOTYPE / "data").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=PROTOTYPE / "data")))

    def test_schema7_tables_and_columns_exist_after_upgrade_from_v4(self):
        path = self.root / "v4.db"
        make_v4_db(path)
        with closing(db.connect(path)) as conn:
            db.init(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
            self.assertTrue(db.SCHEMA7_TABLES <= tables)
            for table, columns in db.SCHEMA7_COLUMNS.items():
                self.assertTrue({name for name, _ in columns} <= db.column_names(conn, table), table)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_schema7_table_list_matches_schema_text(self):
        created = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", db.SCHEMA))
        self.assertTrue(db.SCHEMA7_TABLES <= created)

    def test_snapshot_structure_does_not_require_schema7_parts_from_older_files(self):
        required = maintenance.required_columns()
        for version in (4, 5, 6):
            tables, columns = maintenance.snapshot_structure(version, required)
            self.assertFalse(tables & db.SCHEMA7_TABLES)
            for table, added in db.SCHEMA7_COLUMNS.items():
                self.assertFalse({name for name, _ in added} & columns[table], (version, table))
        tables, columns = maintenance.snapshot_structure(db.SCHEMA_VERSION, required)
        self.assertEqual(tables, required.keys())
        self.assertEqual(columns, required)

    def test_schema7_reading_survives_backup_validation_and_upgrade(self):
        path = self.root / "v7.db"
        make_v4_db(path)
        with closing(db.connect(path)) as conn:
            db.init(conn)
            conn.execute("DROP TABLE sinsu_submission")
            conn.execute("ALTER TABLE sinsu_reading DROP COLUMN revision")
            conn.execute("DROP TRIGGER spirit_memorial_revision_insert")
            conn.execute("ALTER TABLE spirit DROP COLUMN memorial_revision")
            conn.execute("DROP TRIGGER member_reading_identity_insert")
            conn.execute("DROP INDEX member_reading_identity")
            conn.execute("ALTER TABLE member DROP COLUMN reading_identity")
            conn.execute("DROP INDEX registration_active_successor")
            conn.execute("DROP INDEX registration_renewal_history")
            conn.execute("CREATE UNIQUE INDEX registration_renewed_from ON registration(renewed_from_id)")
            conn.execute("PRAGMA user_version = 7")
            conn.execute("""
                INSERT INTO sinsu_reading (id, name, calendar, birth_y, reading_year, result_json, created_at, updated_at)
                VALUES (37, '가상 신수', '양', 1990, 2027, '"가상 내용"', 'created', 'updated')
            """)
            original = dict(conn.execute("SELECT * FROM sinsu_reading").fetchone())
            self.assertEqual(maintenance.validate_snapshot(conn), 7)
            self.assertEqual(dict(conn.execute("SELECT * FROM sinsu_reading").fetchone()), original)
            db.init(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertEqual(dict(conn.execute("SELECT * FROM sinsu_reading").fetchone()), {**original, "revision": 1})
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sinsu_submission").fetchone()[0], 0)

    def test_term_columns_backfill_from_event_on_upgrade(self):
        path = self.root / "v4-registration.db"
        make_v4_db(path)
        with closing(db.connect(path)) as conn:
            conn.execute("""INSERT INTO event (year, category, name, start_on, end_on, intake_type, fee_type,
                            amount, lamp_count) VALUES (2026, '인등행사', '가상 인등', '2026-01-01', '2026-12-31',
                            '일반접수', '동참금', 10000, 0)""")
            conn.execute("""INSERT INTO registration (event_id, household_id, reg_no, applicant, pledged, created_on)
                            VALUES (1, 1, 1, '가상', 10000, '2026-01-02')""")
            db.init(conn)
            row = conn.execute("SELECT term_start, term_end, renewed_from_id FROM registration").fetchone()
            self.assertEqual(tuple(row), ("2026-01-01", "2026-12-31", None))


class RestoreContractTests(unittest.TestCase):
    def setUp(self):
        (PROTOTYPE / "data").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=PROTOTYPE / "data")))
        self.password = secrets.token_urlsafe(16)
        self.source = self.root / "source.db"
        with closing(db.connect(self.source)) as conn:
            db.init(conn)
            conn.execute("INSERT INTO app_meta VALUES ('demo_seed', '1')")
            auth.create_user(conn, "admin", "가상 관리자", auth.ADMIN, self.password)
        self.backup = self.root / "backup.db"
        maintenance.backup_database(self.source, self.backup)

    def cli(self, *args, password=None):
        env = {**os.environ, "KUMGANG_ACTOR_PASSWORD": password or self.password,
               "KUMGANG_NEW_PASSWORD": secrets.token_urlsafe(16)}
        env.pop("KUMGANG_ADMIN_PASSWORD", None)
        return subprocess.run([sys.executable, str(PROTOTYPE / "run.py"), *map(str, args)],
                              env=env, capture_output=True, text=True, timeout=30)

    def test_restore_refuses_newer_schema_destination_without_changes(self):
        destination = self.root / "newer.db"
        copyfile(self.source, destination)
        with closing(db.connect(destination)) as conn:
            conn.execute("CREATE TABLE future_x (value TEXT)")
            conn.execute("INSERT INTO future_x VALUES ('가상 미래 자료')")
            conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
        before = sha256(destination.read_bytes()).hexdigest()
        result = self.cli("--db", destination, "--restore", self.backup, "--actor", "admin")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("더 최신 버전", result.stderr)
        self.assertEqual(sha256(destination.read_bytes()).hexdigest(), before)
        self.assertFalse(list(self.root.glob("newer.db.pre-restore-*")))
        with closing(db.connect(destination)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM future_x").fetchone()[0], "가상 미래 자료")

    def test_refused_add_user_leaves_older_schema_files_unchanged(self):
        for version in (4, 5):
            path = self.root / f"v{version}.db"
            password = make_v4_db(path)
            if version == 5:
                with closing(db.connect(path)) as conn:
                    db.init(conn)
                    for table in ("import_match", "import_member_match"):
                        conn.execute(f"ALTER TABLE {table} DROP COLUMN applied_hash")
                    conn.execute("PRAGMA user_version = 5")
            before = sha256(path.read_bytes()).hexdigest()
            for label, args, secret in (("no actor", (), password),
                                        ("wrong password", ("--actor", "admin"), secrets.token_urlsafe(16))):
                with self.subTest(version=version, case=label):
                    result = self.cli("--db", path, "--add-user", "가상신규", "--role", auth.ADMIN, *args,
                                      password=secret)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(sha256(path.read_bytes()).hexdigest(), before)
            result = self.cli("--db", path, "--add-user", "가상신규", "--actor", "admin", password=password)
            self.assertEqual(result.returncode, 0, result.stderr)
            with closing(db.connect(path)) as conn:
                self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
                self.assertEqual(conn.execute("SELECT role FROM app_user WHERE username = '가상신규'").fetchone()[0],
                                 auth.CLERK)


class DiscoveryContractTests(unittest.TestCase):
    def test_lane_scenarios_follow_discovery_contract(self):
        from walkthroughs import run_walkthroughs as runner

        self.assertEqual(runner.SCENARIOS[:len(runner.CORE_SCENARIOS)], runner.CORE_SCENARIOS)
        self.assertEqual(len(runner.CORE_SCENARIOS), 7)
        files = [name for _, _, images in runner.SCENARIOS for name in images]
        self.assertEqual(len(files), len(set(files)))
        for path in sorted(runner.SCENARIO_DIR.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"^(?:import|from)\s+playwright", path.name)

    def test_package_rejects_pass_count_below_scenario_count(self):
        with TemporaryDirectory(dir=PROTOTYPE / "data") as temporary:
            root = Path(temporary)
            for name in ("tools/package.sh", "PARITY_MATRIX.md", "walkthroughs/REPORT.md",
                         "walkthroughs/run_walkthroughs.py"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / name, root / name)
            for folder in ("walkthroughs/screenshots", "walkthroughs/scenarios"):
                (root / folder).mkdir(parents=True, exist_ok=True)
                for path in (ROOT / folder).iterdir():
                    if path.suffix in (".png", ".py"):
                        copyfile(path, root / folder / path.name)
            report = root / "walkthroughs/REPORT.md"
            source = report.read_text(encoding="utf-8")
            summary = re.search(r"^통과 ([0-9]+) · 실패 0 · 건너뜀 0 · 종료 코드 0$", source, re.M)
            self.assertIsNotNone(summary)
            report.write_text(source.replace(summary[0], summary[0].replace(f"통과 {summary[1]}", "통과 1", 1)),
                              encoding="utf-8")
            output = root / "out.zip"
            result = subprocess.run(["bash", "tools/package.sh", "--output", str(output)], cwd=root,
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("시나리오 수", result.stderr)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
