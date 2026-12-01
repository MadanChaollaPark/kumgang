"""Reviewed intake defaults, participants, and atomic payment posting."""

from contextlib import closing
from html import unescape
import json
import re
from urllib.parse import urlsplit

from test_web import WebFixture, db, svc


class IntakeReviewHTTP(WebFixture):
    in_process = True

    @staticmethod
    def counts(conn):
        return {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("registration", "registration_participant", "payment", "ledger")}

    def seed_review(self, *, lamp=False):
        with closing(db.connect(self.db_path)) as conn:
            household = svc.create_household(conn, "가상 접수 대주")
            sponsor = svc.save_member(conn, household, name="가상 연결 복위", relation="가족")
            spirit = svc.save_spirit(conn, household, name="가상 접수 영가", bokwi_member_id=sponsor)
            event = svc.save_event(conn, year=2038, name="가상 검토 행사", start_on="2038-04-01", end_on="2038-04-30",
                                   category="인등행사" if lamp else "일반행사", amount=9000,
                                   intake_type="등접수" if lamp else "일반접수", lamp_count=3, location_prefix="가상 회관")
            slots = [row["id"] for row in svc.lamp_slots(conn, event)]
        return household, sponsor, spirit, event, slots

    def preview(self, fields):
        status, _, body = self.request("/intake", {**fields, "intake_stage": "review"})
        self.assertEqual(status, 200, body)
        self.assertIn("검토한 접수 확정", body)
        confirmed = {"intake_stage": "confirm"}
        for key, value in re.findall(r'<input name="([^"]+)" value="([^"]*)" type="hidden">', body):
            if key in ("member_ids", "spirit_ids"):
                confirmed.setdefault(key, []).append(unescape(value))
            else:
                confirmed[key] = unescape(value)
        self.assertRegex(confirmed["intake_review"], r"^[0-9a-f]{64}$")
        return confirmed, body

    def test_intake_review_confirms_unique_selected_people_and_separate_posting_date_once(self):
        household, sponsor, spirit, event, _ = self.seed_review()
        form = self.get(f"/intake?household={household}&event={event}", "2038-04-01 ~ 2038-04-30")
        self.assertIn("복위 가상 연결 복위", form)
        self.assertRegex(form, r'name="pledged" value="9000"')
        self.assertRegex(form, r'name="initial_amount" value="0"')
        with closing(db.connect(self.db_path)) as conn:
            before = self.counts(conn)
        fields = {"household": household, "event": event, "member_ids": [sponsor, sponsor], "spirit_ids": [spirit],
                  "created_on": "2038-04-02", "initial_amount": 4300, "paid_on": "2038-04-03", "method": "통장1",
                  "memo": "가상 <확인 입금>"}
        confirmation, review = self.preview(fields)
        self.assertIn("가상 &lt;확인 입금&gt;", review)
        self.assertIn("4,700원", review)
        self.assertEqual(confirmation["member_ids"], [str(sponsor)])
        self.assertEqual(confirmation["applicant"], "가상 접수 대주")
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.counts(conn), before)
        status, _, edited = self.request("/intake", {**confirmation, "intake_stage": "edit"})
        self.assertEqual(status, 200)
        self.assertIn("동참 접수", edited)
        self.assertIn('name="paid_on" value="2038-04-03"', edited)

        destination = self.submit("/intake", confirmation, "registered")
        registration = int(urlsplit(destination).path.rsplit("/", 1)[1])
        status, _, replay = self.request("/intake", confirmation)
        self.assertEqual(status, 422)
        self.assertIn("이미 저장했습니다", replay)
        with closing(db.connect(self.db_path)) as conn:
            item = svc.get_registration(conn, registration)
            self.assertEqual((item["created_on"], item["pledged"], item["outstanding"]), ("2038-04-02", 9000, 4700))
            payment, = svc.payments(conn, registration)
            self.assertEqual((payment["paid_on"], payment["method"], payment["amount"], payment["memo"]),
                             ("2038-04-03", "통장1", 4300, "가상 <확인 입금>"))
            ledger = conn.execute("SELECT * FROM ledger WHERE id = ?", (payment["ledger_id"],)).fetchone()
            self.assertEqual((ledger["tx_date"], ledger["amount"]), ("2038-04-03", 4300))
            self.assertEqual(self.counts(conn), {"registration": before["registration"] + 1,
                                                 "registration_participant": before["registration_participant"] + 2,
                                                 "payment": before["payment"] + 1, "ledger": before["ledger"] + 1})
            audit = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'intake' AND entity_id = ?",
                                 (registration,)).fetchone()
            self.assertEqual(json.loads(audit[0])["related"]["intake_nonce"], confirmation["intake_nonce"])

    def test_intake_review_rejects_changed_sponsor_and_tampered_amount(self):
        household, sponsor, spirit, event, _ = self.seed_review()
        fields = {"household": household, "event": event, "spirit_ids": [spirit],
                  "created_on": "2038-04-02", "initial_amount": 1000}
        confirmation, _ = self.preview(fields)
        self.assertEqual(confirmation["paid_on"], "2038-04-02")
        self.assertNotIn("member_ids", confirmation)
        self.assertEqual(self.request("/intake", {**confirmation, "initial_amount": "2000"})[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            svc.save_member(conn, household, sponsor, name="가상 변경한 복위")
            before = self.counts(conn)
        status, _, stale = self.request("/intake", confirmation)
        self.assertEqual(status, 422)
        self.assertIn("다시 검토", stale)
        self.assertEqual(self.request("/intake", {**fields, "intake_stage": "review"}, self.as_user("viewer"))[0], 403)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.counts(conn), before)

    def test_intake_review_keeps_lamp_and_ledger_atomic_after_occupancy_or_close_changes(self):
        household, sponsor, spirit, event, (first, second, _) = self.seed_review(lamp=True)
        fields = {"household": household, "event": event, "person": f"영가:{spirit}", "slot_id": first,
                  "created_on": "2038-04-02", "initial_amount": 2700}
        confirmation, body = self.preview(fields)
        self.assertIn("가상 회관 A열 01", body)
        with closing(db.connect(self.db_path)) as conn:
            other = svc.create_registration(conn, event, household, slot_id=first, member_ids=[sponsor])
            before = self.counts(conn)
        status, _, stale = self.request("/intake", confirmation)
        self.assertEqual(status, 422)
        self.assertIn("이미 배정된 등 위치", stale)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.counts(conn), before)
            self.assertEqual(svc.get_registration(conn, other)["slot_id"], first)

        second_confirmation, _ = self.preview({**fields, "slot_id": second})
        with closing(db.connect(self.db_path)) as conn:
            svc.add_ledger(conn, tx_date="2038-04-02", direction="수입",
                           account_id=svc.account_for_payment(conn, "일반행사"), amount=100, worker="가상 마감 작업자")
            svc.close_day(conn, "2038-04-02", "가상 마감 작업자")
            before = self.counts(conn)
        self.assertEqual(self.request("/intake", second_confirmation)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.counts(conn), before)
            self.assertIsNone(conn.execute("SELECT id FROM registration WHERE slot_id = ?", (second,)).fetchone())

        unpaid, _ = self.preview({**fields, "slot_id": second, "initial_amount": 0})
        saved = self.submit("/intake", unpaid, "registered")
        registration = int(urlsplit(saved).path.rsplit("/", 1)[1])
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_registration(conn, registration)["slot_id"], second)
            self.assertEqual(svc.payments(conn, registration), [])
            self.assertEqual(self.counts(conn)["ledger"], before["ledger"])
