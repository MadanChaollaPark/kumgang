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
            self.assertEqual(f'href="{path}" data-shortcut="{key}"' in body, domains.path_ready(path), path)
        status, _, body = self.request(f"/intake/{registration}")
        self.assertEqual(status, 200)
        for suffix in ("extend", "adjust"):
            path = f"/intake/{registration}/{suffix}"
            self.assertEqual(f'href="{path}"' in body, domains.path_ready(path), path)
        shortcuts = [key for _, _, key in web.NAV]
        self.assertEqual(len(shortcuts), len(set(map(str, shortcuts))))

    def test_domain_modules_have_no_network_clients(self):
        pattern = re.compile(r"^\s*(?:import|from)\s+(socket|smtplib|requests|urllib\.request|http\.client|ftplib)\b",
                             re.M)
        for path in sorted((PROTOTYPE / "kumgang" / "domains").glob("*.py")):
            with self.subTest(path=path.name):
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")))


class CoreGuardContractTests(WebFixture):
    """Round 9 planner fixes for the Round 8 review must-fix items."""

    in_process = True

    def test_unready_lane_handlers_are_hidden_from_menus_and_record_buttons(self):
        from kumgang.domains import term

        def placeholder(page, registration_id):
            return domains.not_ready(page, "기간 연장")

        with closing(db.connect(self.db_path)) as conn:
            registration = conn.execute("SELECT id FROM registration ORDER BY id LIMIT 1").fetchone()["id"]
        original = term.extend
        term.extend = placeholder
        try:
            self.assertFalse(domains.path_ready(f"/intake/{registration}/extend"))
            status, _, body = self.request(f"/intake/{registration}")
            self.assertEqual(status, 200)
            self.assertNotIn(f'href="/intake/{registration}/extend"', body)
            self.assertEqual(self.request(f"/intake/{registration}/extend")[0], 501)
        finally:
            term.extend = original
        self.assertTrue(domains.path_ready("/chukwon/1"))

    def test_lane_menu_shortcuts_are_wired_in_shared_script(self):
        script = (PROTOTYPE / "kumgang" / "static" / "app.js").read_text(encoding="utf-8")
        pattern = re.search(r"/\^\(Digit\[0-9\]\|Key\[([A-Z]+)\]\)\$/", script)
        self.assertIsNotNone(pattern)
        for _, _, key in web.NAV:
            if isinstance(key, str):
                self.assertIn(key, pattern[1], key)

    def test_household_delete_refused_while_living_rite_exists(self):
        with closing(db.connect(self.db_path)) as conn, db.atomic(conn):
            household = svc.create_household(conn, "가상 위패대주")
            head = svc.get_household(conn, household)["head_member_id"]
            conn.execute("""INSERT INTO living_rite (household_id, member_id, kind, patron_name, calendar,
                            rite_y, rite_m, rite_d, created_at, updated_at)
                            VALUES (?, ?, '생전위패', '가상 위패대주', '양', 2041, 2, 1, '2041-01-01', '2041-01-01')""",
                         (household, head))
        before = self.audit_count()
        status, _, body = self.request(f"/chukwon/{household}/delete", {"confirm": "1"})
        self.assertEqual(status, 422, body)
        self.assertIn("생전예수재·위패 기록이 있는 축원은 삭제할 수 없습니다.", body)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM living_rite WHERE household_id = ?",
                                          (household,)).fetchone()[0], 1)
            self.assertIsNotNone(svc.get_household(conn, household))
        self.assertEqual(self.audit_count(), before)

    def test_household_and_spirit_delete_refused_while_49jae_plan_exists(self):
        with closing(db.connect(self.db_path)) as conn, db.atomic(conn):
            household = svc.create_household(conn, "가상 사십구재대주")
            spirit = svc.save_spirit(conn, household, name="가상 영가")
            conn.execute("""INSERT INTO memorial_plan (spirit_id, death_date, rule, created_at, updated_at)
                            VALUES (?, '2041-01-01', '7일 간격', '2041-01-01', '2041-01-01')""", (spirit,))
        for path in (f"/chukwon/{household}/spirit/{spirit}/delete", f"/chukwon/{household}/delete"):
            status, _, body = self.request(path, {"confirm": "1"})
            self.assertEqual(status, 422, f"{path}\n{body}")
            self.assertIn("49재 일정이 있는", body)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM memorial_plan WHERE spirit_id = ?",
                                          (spirit,)).fetchone()[0], 1)

    def test_voided_core_receipt_preview_disables_print(self):
        from test_round2 import RoundTwoHTTP

        ledger_id = RoundTwoHTTP.add_donation(self)
        location = RoundTwoHTTP.issue(self, ledger_id, donor_name="가상 기부자", donor_addr="가상시 연꽃로 88",
                                      donor_confirmed=1)
        path = location.split("?")[0]
        status, _, body = self.request(path)
        self.assertEqual(status, 200)
        self.assertNotRegex(body, r"<button[^>]*data-print-button[^>]*disabled")
        self.submit(path.removesuffix("/print") + "/void", {"reason": "가상 정정"}, "receipt-voided")
        status, _, body = self.request(path)
        self.assertEqual(status, 200)
        self.assertRegex(body, r"<button[^>]*data-print-button[^>]*disabled|<button[^>]*disabled[^>]*data-print-button")
        self.assertIn('class="print-stack no-print"', body)
        self.assertIn("void-watermark", body)

    def connection(self):
        from test_round2 import RoundTwoHTTP

        return RoundTwoHTTP.connection(self)

    def audit_count(self):
        with closing(db.connect(self.db_path)) as conn:
            return conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]


class ListHandoffContractTests(WebFixture):
    """Round 10 contract: core list pages hand their audience to K25 /messages without retyping."""
    in_process = True

    def test_core_lists_link_to_message_sources(self):
        status, _, body = self.request("/birthdays?start=03-01&end=03-31")
        self.assertEqual(status, 200)
        if domains.path_ready("/messages?source=birthday&month=3"):
            self.assertIn("/messages?source=birthday&amp;month=3", body)
        status, _, body = self.request("/events")
        self.assertEqual(status, 200)
        if domains.path_ready("/messages?source=event&event=1"):
            self.assertRegex(body, r"/messages\?source=event&amp;event=[0-9]+")
        status, _, body = self.request("/modum?modum=1")
        self.assertEqual(status, 200)
        self.assertNotIn("<script>", body)
        self.assertEqual(domains.LINKS["modum_group"][0][1], "/messages?source=modum&modum={modum}")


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
        tables, columns = maintenance.snapshot_structure(7, required)
        self.assertFalse(tables & db.SCHEMA8_TABLES)
        self.assertNotIn("revision", columns["sinsu_reading"])
        self.assertNotIn("reading_identity", columns["member"])
        tables, columns = maintenance.snapshot_structure(db.SCHEMA_VERSION, required)
        self.assertEqual(tables, required.keys())
        self.assertEqual(columns, required)

    def test_schema7_reading_survives_backup_validation_and_upgrade(self):
        path = self.root / "v7-reading.db"
        make_v4_db(path)
        with closing(db.connect(path)) as conn:
            db.init(conn)
            conn.execute("DROP TABLE sinsu_submission")
            conn.execute("ALTER TABLE sinsu_reading DROP COLUMN revision")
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
            db.init(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            updated = dict(conn.execute("SELECT * FROM sinsu_reading").fetchone())
            self.assertEqual(updated, {**original, "revision": 1})
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sinsu_submission").fetchone()[0], 0)

    def test_upgraded_registration_term_follows_event_edit_like_new_registration(self):
        """Round 8 review must-fix: schema 7 upgrades must not freeze the event dates."""
        path = self.root / "v4-registration.db"
        make_v4_db(path)
        effective = """SELECT COALESCE(r.term_start, e.start_on), COALESCE(r.term_end, e.end_on)
                       FROM registration r JOIN event e ON e.id = r.event_id WHERE r.id = ?"""
        with closing(db.connect(path)) as conn:
            conn.execute("""INSERT INTO event (year, category, name, start_on, end_on, intake_type, fee_type,
                            amount, lamp_count) VALUES (2041, '인등행사', '가상 인등', '2041-01-01', '2041-02-28',
                            '일반접수', '동참금', 10000, 0)""")
            conn.execute("""INSERT INTO registration (event_id, household_id, reg_no, applicant, pledged, created_on)
                            VALUES (1, 1, 1, '가상', 10000, '2041-01-02')""")
            db.init(conn)
            migrated = conn.execute("SELECT id FROM registration").fetchone()[0]
            row = conn.execute("SELECT term_start, term_end, renewed_from_id FROM registration").fetchone()
            self.assertEqual(tuple(row), (None, None, None))
            conn.execute("""INSERT INTO registration (event_id, household_id, reg_no, applicant, pledged, created_on)
                            VALUES (1, 1, 2, '가상 새 접수', 10000, '2041-01-03')""")
            fresh = conn.execute("SELECT MAX(id) FROM registration").fetchone()[0]
            conn.execute("UPDATE event SET end_on = '2041-03-31' WHERE id = 1")
            for registration in (migrated, fresh):
                self.assertEqual(tuple(conn.execute(effective, (registration,)).fetchone()),
                                 ("2041-01-01", "2041-03-31"), registration)
            march = {row[0] for row in conn.execute(
                "SELECT r.id FROM registration r JOIN event e ON e.id = r.event_id "
                "WHERE COALESCE(r.term_end, e.end_on) BETWEEN '2041-03-01' AND '2041-03-31'")}
            self.assertEqual(march, {migrated, fresh})

    def test_round8_backfilled_terms_are_cleared_but_renewals_keep_dates(self):
        with closing(db.connect(self.root / "v7.db")) as conn:
            db.init(conn)
            household = svc.create_household(conn, '가상 갱신대주')
            conn.execute("""INSERT INTO event (year, category, name, start_on, end_on, intake_type, fee_type,
                            amount, lamp_count) VALUES (2041, '인등행사', '가상 인등', '2041-01-01', '2041-02-28',
                            '일반접수', '동참금', 10000, 0)""")
            conn.execute("""INSERT INTO registration (event_id, household_id, reg_no, applicant, pledged, created_on,
                            term_start, term_end) VALUES (1, ?, 1, '가상', 10000, '2041-01-02',
                            '2041-01-01', '2041-02-28')""", (household,))
            first = conn.execute("SELECT MAX(id) FROM registration").fetchone()[0]
            conn.execute("""INSERT INTO registration (event_id, household_id, reg_no, applicant, pledged, created_on,
                            term_start, term_end, renewed_from_id) VALUES (1, ?, 2, '가상', 10000, '2041-01-02',
                            '2041-01-01', '2041-02-28', ?)""", (household, first))
            # Simulate a Round 8/9 file: the one-time cleanup marker is absent.
            conn.execute("DELETE FROM app_meta WHERE key = 'term_backfill_cleared'")
            db.init(conn)
            rows = conn.execute("SELECT term_start, term_end FROM registration ORDER BY id").fetchall()
            self.assertEqual([tuple(row) for row in rows], [(None, None), ("2041-01-01", "2041-02-28")])

    def test_round8_backfill_cleared_after_prior_event_move_and_later_explicit_terms_kept(self):
        """Round 9 review must-fix: an event moved before the upgrade must not keep its stale copy."""
        effective = """SELECT COALESCE(r.term_start, e.start_on), COALESCE(r.term_end, e.end_on)
                       FROM registration r JOIN event e ON e.id = r.event_id WHERE r.id = ?"""
        with closing(db.connect(self.root / "v7-moved.db")) as conn:
            db.init(conn)
            household = svc.create_household(conn, '가상 이동대주')
            conn.execute("""INSERT INTO event (year, category, name, start_on, end_on, intake_type, fee_type,
                            amount, lamp_count) VALUES (2041, '인등행사', '가상 이동 인등', '2041-03-01',
                            '2041-03-31', '일반접수', '동참금', 10000, 0)""")
            # Round 8 copied the February dates; the event was moved to March before this upgrade.
            conn.execute("""INSERT INTO registration (event_id, household_id, reg_no, applicant, pledged, created_on,
                            term_start, term_end) VALUES (1, ?, 1, '가상', 10000, '2041-01-02',
                            '2041-02-01', '2041-02-28')""", (household,))
            moved = conn.execute("SELECT MAX(id) FROM registration").fetchone()[0]
            conn.execute("DELETE FROM app_meta WHERE key = 'term_backfill_cleared'")
            db.init(conn)
            self.assertEqual(tuple(conn.execute(effective, (moved,)).fetchone()), ("2041-03-01", "2041-03-31"))
            march = {row[0] for row in conn.execute(
                "SELECT r.id FROM registration r JOIN event e ON e.id = r.event_id "
                "WHERE COALESCE(r.term_end, e.end_on) BETWEEN '2041-03-01' AND '2041-03-31'")}
            self.assertEqual(march, {moved})
            # After the one-time cleanup, explicit terms written by a later workflow survive restarts.
            conn.execute("UPDATE registration SET term_start = '2041-04-01', term_end = '2041-12-31' WHERE id = ?",
                         (moved,))
            db.init(conn)
            self.assertEqual(tuple(conn.execute(effective, (moved,)).fetchone()), ("2041-04-01", "2041-12-31"))


class ImportAuditContractTests(unittest.TestCase):
    """Round 9 review must-fix: the full import detail set is bound to its protected audit entry."""

    def test_import_detail_rows_beyond_summary_are_tamper_evident(self):
        with TemporaryDirectory() as folder, closing(db.connect(Path(folder) / "audit.db")) as conn:
            db.init(conn)
            rows = [("household" if i % 2 else "member", i, json.dumps({"name": f"가상{i}"}, ensure_ascii=False))
                    for i in range(1, 601)]
            with conn:
                auth.audit(conn, None, "import.commit", "household", None, {
                    "change_count": len(rows), "changes_sha256": auth.import_change_digest(rows)})
                audit_id = conn.execute("SELECT MAX(id) FROM audit_log").fetchone()[0]
                conn.executemany("INSERT INTO import_change (audit_id, entity, entity_id, fields_json) "
                                 "VALUES (?, ?, ?, ?)", ((audit_id, *row) for row in rows))
            self.assertIsNone(auth.verify_audit_chain(conn))
            conn.execute("DELETE FROM import_change WHERE audit_id = ? AND entity_id = 550", (audit_id,))
            self.assertEqual(auth.verify_audit_chain(conn), audit_id)
            conn.execute("INSERT INTO import_change VALUES (?, ?, ?, ?)", (audit_id, *rows[549]))
            self.assertIsNone(auth.verify_audit_chain(conn))
            conn.execute("UPDATE import_change SET fields_json = '{}' WHERE audit_id = ? AND entity_id = 599",
                         (audit_id,))
            self.assertEqual(auth.verify_audit_chain(conn), audit_id)

    def test_import_audit_rejects_altered_or_malformed_detail_ids(self):
        # Round 11 contract (iter10 Must-fix): 1 -> 1.5 must not normalize back to 1, and a
        # nonnumeric ID must identify the damaged audit entry instead of raising.
        with TemporaryDirectory() as folder, closing(db.connect(Path(folder) / "audit.db")) as conn:
            db.init(conn)
            rows = [("household", 1, "{}"), ("member", 2, "{}")]
            with conn:
                auth.audit(conn, None, "import.commit", "household", None, {
                    "change_count": len(rows), "changes_sha256": auth.import_change_digest(rows)})
                audit_id = conn.execute("SELECT MAX(id) FROM audit_log").fetchone()[0]
                conn.executemany("INSERT INTO import_change (audit_id, entity, entity_id, fields_json) "
                                 "VALUES (?, ?, ?, ?)", ((audit_id, *row) for row in rows))
            self.assertIsNone(auth.verify_audit_chain(conn))
            for damaged in (1.5, "가상"):
                conn.execute("UPDATE import_change SET entity_id = ? WHERE audit_id = ? AND entity = 'household'",
                             (damaged, audit_id))
                self.assertEqual(auth.verify_audit_chain(conn), audit_id, damaged)
            conn.execute("UPDATE import_change SET entity_id = 1 WHERE audit_id = ? AND entity = 'household'",
                         (audit_id,))
            self.assertIsNone(auth.verify_audit_chain(conn))
            with self.assertRaises(ValueError):
                auth.import_change_digest([("household", 1.0, "{}")])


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
        (PROTOTYPE / "data").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=PROTOTYPE / "data") as temporary:
            root = Path(temporary)
            for name in ("tools/package.py", "PARITY_MATRIX.md", "walkthroughs/REPORT.md",
                         "walkthroughs/run_walkthroughs.py"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / name, root / name)
            for folder in ("walkthroughs/screenshots", "walkthroughs/scenarios"):
                (root / folder).mkdir(parents=True, exist_ok=True)
                for path in (ROOT / folder).iterdir():
                    if path.suffix in (".png", ".py"):
                        copyfile(path, root / folder / path.name)
            report = root / "walkthroughs/REPORT.md"
            sync_run_hashes(report, root / "walkthroughs/screenshots")
            source = report.read_text(encoding="utf-8")
            summary = re.search(r"^통과 ([0-9]+) · 실패 0 · 건너뜀 0 · 종료 코드 0$", source, re.M)
            self.assertIsNotNone(summary)
            report.write_text(source.replace(summary[0], summary[0].replace(f"통과 {summary[1]}", "통과 1", 1)),
                              encoding="utf-8")
            output = root / "out.zip"
            result = subprocess.run([sys.executable, "-B", "tools/package.py", "--output", str(output)], cwd=root,
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("시나리오 수", result.stderr)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
