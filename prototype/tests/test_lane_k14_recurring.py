from contextlib import closing
from hashlib import sha256
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

from test_web import WebFixture, auth, db, svc
from kumgang import maintenance, seed


class RecurringEventHTTP(WebFixture):
    in_process = True
    year = 2032

    def connection(self):
        return closing(db.connect(self.db_path))

    def test_requires_monthly_fee_and_posts_only_confirmed_payment(self):
        fields = {"year": self.year, "category": "정기행사", "name": "가상 정기 법회",
                  "fee_type": "동참금", "intake_type": "일반접수", "amount": 17500}
        query = urlencode({"year": self.year, "category": "정기행사"})
        initial = self.get("/events/new?" + query, "정기행사의 회비구분은 월회비입니다.")
        self.assertIn('<option value="월회비" selected>월회비</option>', initial)
        status, _, body = self.request("/events/new", fields)
        self.assertEqual(status, 422)
        self.assertIn("정기행사는 회비구분이 월회비만 가능합니다.", body)
        with self.connection() as conn:
            ledger_before = conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0]
            registrations_before = conn.execute("SELECT COUNT(*) FROM registration").fetchone()[0]
        report = self.submit("/events/new", {**fields, "fee_type": "월회비"}, "event-saved")
        self.get(report, "가상 정기 법회")
        with self.connection() as conn:
            event, = svc.events(conn, self.year, "정기행사")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], ledger_before)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM registration").fetchone()[0], registrations_before)
            household = svc.create_household(conn, "가상 회비 대주", road_addr="가상시 연꽃로 80")
            head = svc.get_household(conn, household)["head_member_id"]
            registration = svc.create_registration(conn, event["id"], household, member_ids=(head,), created_on="2032-01-03")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], ledger_before)
            recurring_account = svc.account_for_payment(conn, "정기행사")
            conn.execute("UPDATE account SET name = '가상 정기 회비 이름' WHERE id = ?", (recurring_account,))
            payment = svc.add_payment(conn, registration, 5000, paid_on="2032-01-03")
            row = conn.execute("""
                SELECT a.id, a.payment_code, a.receipt_eligible, l.amount FROM payment p
                JOIN ledger l ON l.id = p.ledger_id JOIN account a ON a.id = l.account_id WHERE p.id = ?
            """, (payment,)).fetchone()
            self.assertEqual(tuple(row), (recurring_account, "정기행사 회비", 0, 5000))

    def test_clone_keeps_monthly_configuration_and_mail_count_uses_households(self):
        with self.connection() as conn:
            event = svc.save_event(conn, year=self.year, category="정기행사", name="가상 정기 등",
                                   intake_type="등접수", lamp_count=4, amount=1000)
            self.assertEqual(svc.get_event(conn, event)["fee_type"], "월회비")
            slots = svc.lamp_slots(conn, event)
            eligible = svc.create_household(conn, "가상 우편 가능", road_addr="가상시 연꽃로 80")
            flagged = svc.create_household(conn, "가상 주소 검토", road_addr="가상시 연꽃로 81")
            conn.execute("UPDATE household SET flags_review = 1 WHERE id = ?", (flagged,))
            for index, household in enumerate((eligible, eligible, flagged)):
                head = svc.get_household(conn, household)["head_member_id"]
                svc.create_registration(conn, event, household, member_ids=(head,), slot_id=slots[index]["id"])
            saved, = svc.events(conn, self.year, "정기행사")
            self.assertEqual((saved["member_count"], saved["mailing_count"]), (2, 1))
        listing = self.get("/events?" + urlencode({"year": self.year, "category": "정기행사"}), "우편물수")
        self.assertIn("<td>1건</td>", listing)
        draft = self.get(f"/events/new?copy_from={event}", "행사 복사 등록")
        self.assertIn('<option value="월회비" selected>월회비</option>', draft)
        self.assertIn('<option value="정기행사" selected>정기행사</option>', draft)
        self.submit("/events/new", {"copy_from": event, "year": self.year + 1, "name": "가상 정기 등",
                                    "category": "정기행사", "fee_type": "월회비", "amount": 1000,
                                    "start_on": "2033-01-01", "end_on": "2033-12-31",
                                    "intake_type": "등접수", "lamp_count": 4, "location_prefix": "대웅전"},
                    "event-saved")
        with self.connection() as conn:
            successor, = svc.events(conn, self.year + 1, "정기행사")
            self.assertEqual((successor["fee_type"], successor["member_count"], successor["mailing_count"]), ("월회비", 0, 0))
            self.assertEqual(len(svc.lamp_slots(conn, successor["id"])), 4)
            self.assertFalse(svc.registrations(conn, event_id=successor["id"]))


class LegacyRecurringMigration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="recurring-event-fixture-")))
        self.original = self.root / "historical.db"
        self.secret = secrets.token_urlsafe(16)
        with closing(db.connect(self.original)) as conn:
            db.init(conn)
            conn.execute("INSERT INTO app_meta VALUES ('live_workspace', '1')")
            auth.create_user(conn, "admin", "가상 관리자", auth.ADMIN, self.secret)
            seed.seed_accounts(conn)
            event = svc.save_event(conn, year=2032, category="인등행사", name="가상 기존 등",
                                   intake_type="등접수", lamp_count=3, amount=18000)
            household = svc.create_household(conn, "가상 기존 가족")
            head = svc.get_household(conn, household)["head_member_id"]
            slot = svc.lamp_slots(conn, event)[1]["id"]
            registration = svc.create_registration(conn, event, household, member_ids=(head,), slot_id=slot)
            svc.add_payment(conn, registration, 4000, paid_on="2032-01-02")
            conn.execute("DELETE FROM account WHERE payment_code = ?", (db.RECURRING_PAYMENT_ACCOUNT,))
            conn.execute("UPDATE account SET name = '가상 이름을 바꾼 행사수입' WHERE name = '행사수입'")
            conn.execute("UPDATE account SET name = '가상 이름을 바꾼 행사비' WHERE name = '행사 동참금'")
            self.reinstate_old_event_schema(conn)
            conn.execute("CREATE INDEX fixture_event_name ON event(name)")
            conn.execute("CREATE VIEW fixture_event_list AS SELECT id, name FROM event")
            self.saved = self.business_rows(conn)

    def reinstate_old_event_schema(self, conn):
        legacy = db.EVENT_SCHEMA.replace(repr(db.EVENT_CATEGORIES), repr(db.EVENT_CATEGORIES[:-1]))
        legacy = legacy.replace(db.RECURRING_FEE_CHECK + ",", "")
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(legacy.replace("IF NOT EXISTS event", "fixture_legacy_event", 1))
        conn.execute("INSERT INTO fixture_legacy_event SELECT * FROM event")
        conn.execute("DROP TABLE event")
        conn.execute("ALTER TABLE fixture_legacy_event RENAME TO event")
        conn.execute("PRAGMA user_version = 22")
        conn.execute("PRAGMA foreign_keys = ON")

    def business_rows(self, conn):
        tables = ("event", "lamp_slot", "registration", "registration_participant", "payment", "ledger")
        rows = {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")] for table in tables}
        rows["accounts"] = [tuple(row) for row in conn.execute("""
            SELECT id, parent_id, name, payment_code FROM account
            WHERE payment_code IS NULL OR payment_code <> ? ORDER BY id
        """, (db.RECURRING_PAYMENT_ACCOUNT,))]
        return rows

    def test_migrates_old_events_through_native_backup_and_keeps_all_links(self):
        before = sha256(self.original.read_bytes()).digest()
        backup = self.root / "historical backup.db"
        restored = self.root / "review copy.db"
        maintenance.backup_database(self.original, backup)
        self.assertEqual(sha256(self.original.read_bytes()).digest(), before)
        maintenance.restore_database(restored, backup, "admin", self.secret)
        with closing(db.connect(restored)) as conn:
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertEqual(self.business_rows(conn), self.saved)
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())
            self.assertTrue(conn.execute("SELECT * FROM fixture_event_list").fetchall())
            self.assertTrue(conn.execute("SELECT 1 FROM sqlite_schema WHERE name = 'fixture_event_name'").fetchone())
            account_id = svc.account_for_payment(conn, "정기행사")
            parent = conn.execute("SELECT parent_id FROM account WHERE id = ?", (account_id,)).fetchone()[0]
            ordinary = svc.account_for_payment(conn, "일반행사")
            self.assertEqual(conn.execute("SELECT parent_id FROM account WHERE id = ?", (ordinary,)).fetchone()[0], parent)
            db.init(conn)
            self.assertEqual(svc.account_for_payment(conn, "정기행사"), account_id)

    def test_failed_reference_validation_rolls_back_table_replacement(self):
        with closing(db.connect(self.original)) as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("INSERT INTO lamp_slot (event_id, slot_no, location_label) VALUES (99999, 1, '가상 손상')")
            conn.execute("PRAGMA foreign_keys = ON")
            before = conn.execute("SELECT sql FROM sqlite_schema WHERE name = 'event'").fetchone()[0]
            with self.assertRaisesRegex(ValueError, "자료 연결을 확인하지 못했습니다"):
                db.init(conn)
            self.assertEqual(conn.execute("SELECT sql FROM sqlite_schema WHERE name = 'event'").fetchone()[0], before)
            self.assertEqual(db.check_schema_version(conn), 22)
            self.assertFalse(conn.execute("SELECT 1 FROM sqlite_schema WHERE name = 'event_recurring_new'").fetchone())
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA legacy_alter_table").fetchone()[0], 0)
