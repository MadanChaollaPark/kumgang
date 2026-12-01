"""HTTP and storage contracts for reusing historical event settings."""

from contextlib import closing
import json

from test_round3 import FormHTML
from test_web import WebFixture, db


class EventCopyHTTP(WebFixture):
    in_process = True

    def paid_lamp_event(self):
        with closing(db.connect(self.db_path)) as conn, conn:
            source = conn.execute("""
                SELECT e.* FROM event e JOIN registration r ON r.event_id = e.id
                JOIN payment p ON p.registration_id = r.id
                WHERE r.slot_id IS NOT NULL AND e.lamp_count > 0 ORDER BY e.id LIMIT 1
            """).fetchone()
            self.assertIsNotNone(source)
            conn.execute("UPDATE event SET memo = '지난 행사 전용 비고' WHERE id = ?", (source["id"],))
            return dict(source)

    def fields_for(self, source, **changes):
        allowed = ("name", "category", "intake_type", "fee_type", "amount", "lamp_count", "location_prefix")
        year = source["year"] + 1
        return {**{key: source[key] for key in allowed}, "copy_from": source["id"],
                "year": year, "start_on": f"{year}-05-01", "end_on": f"{year + 1}-01-31", **changes}

    @staticmethod
    def counts(conn):
        return {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("event", "registration", "payment", "ledger", "registration_participant")}

    def test_duplicate_prefills_only_settings_and_creates_new_empty_event(self):
        source = self.paid_lamp_event()
        event_path = f'/events/{source["id"]}'
        draft_path = f'/events/new?copy_from={source["id"]}'
        with closing(db.connect(self.db_path)) as conn:
            before = self.counts(conn)
            source_slots = conn.execute("SELECT id FROM lamp_slot WHERE event_id = ?", (source["id"],)).fetchall()
        self.assertIn(f'href="{draft_path}"', self.get(event_path, "다른 연도로 복사"))
        draft = self.get(draft_path, "행사 복사 등록")
        self.assertNotIn("지난 행사 전용 비고", draft)
        fields = {control["name"]: control for control in FormHTML(draft).controls if "name" in control}
        for key in ("name", "amount", "lamp_count", "location_prefix"):
            self.assertEqual(fields[key]["value"], str(source[key]))
        for key in ("year", "start_on", "end_on"):
            self.assertEqual(fields[key].get("value", ""), "")
            self.assertIn("required", fields[key])
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.counts(conn), before)

        submitted = self.fields_for(source)
        location = self.submit("/events/new", submitted, "event-saved")
        self.get(location, source["name"])
        self.assertEqual(self.request("/events/new", submitted)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.counts(conn), {**before, "event": before["event"] + 1})
            created = conn.execute("SELECT * FROM event WHERE year = ? AND name = ?",
                                   (submitted["year"], submitted["name"])).fetchone()
            self.assertNotEqual(created["id"], source["id"])
            self.assertEqual((created["start_on"], created["end_on"], created["memo"]),
                             (submitted["start_on"], submitted["end_on"], ""))
            settings = ("name", "category", "intake_type", "fee_type", "amount", "lamp_count", "location_prefix")
            self.assertEqual(tuple(created[key] for key in settings), tuple(source[key] for key in settings))
            new_slots = conn.execute("SELECT id FROM lamp_slot WHERE event_id = ?", (created["id"],)).fetchall()
            self.assertEqual(len(new_slots), len(source_slots))
            self.assertTrue({row[0] for row in source_slots}.isdisjoint(row[0] for row in new_slots))
            audit = conn.execute("""
                SELECT detail_json FROM audit_log WHERE action = 'event_editor' AND entity_id = ?
            """, (created["id"],)).fetchone()
            self.assertEqual(json.loads(audit[0])["related"], {"source_event_id": source["id"]})

    def test_duplicate_requires_explicit_matching_year_and_dates_and_admin(self):
        source = self.paid_lamp_event()
        event_path = f'/events/{source["id"]}'
        fields = self.fields_for(source, name="새로운 가상 행사")
        invalid = ({"year": ""}, {"year": source["year"]}, {"start_on": ""}, {"end_on": ""},
                   {"start_on": f'{source["year"]}-05-01'}, {"end_on": f'{fields["year"]}-04-30'})
        for changes in invalid:
            with self.subTest(changes=changes):
                status, _, body = self.request("/events/new", {**fields, **changes})
                self.assertEqual(status, 422)
                self.assertIn("행사 복사 등록", body)
        for role in ("clerk", "viewer"):
            user = self.as_user(role)
            self.assertNotIn("다른 연도로 복사", self.request(event_path, None, user)[2])
            self.assertEqual(self.request("/events/new", fields, user)[0], 403)
        self.assertEqual(self.request(event_path, fields)[0], 422)
        self.assertEqual(self.request("/events/new?copy_from=99999")[0], 404)
        with closing(db.connect(self.db_path)) as conn:
            self.assertIsNone(conn.execute("SELECT id FROM event WHERE name = ?", (fields["name"],)).fetchone())
