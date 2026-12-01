"""K17 기간 연장과 미수 정정의 HTTP 회귀 검증."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import re
from runpy import run_path
import sqlite3
from threading import Barrier
import unittest
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import PROTOTYPE, WebFixture, auth, db, svc


SCENARIO = PROTOTYPE.parent / "walkthroughs" / "scenarios" / "k17_term.py"
REVIEW_CONTROL = re.compile(r'name="review" value="([0-9a-f]{64})"')


class TermHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def register(self, *, start="2027-01-01", end="2027-12-31", lamp=False,
                 fee_type="동참금", paid=0, event_id=None, name="가상 기간 연장 행사"):
        with self.connection() as conn:
            if event_id is None:
                event_id = svc.save_event(
                    conn, year=2027, category="인등행사" if lamp else "일반행사",
                    name=name, start_on=start, end_on=end, fee_type=fee_type,
                    amount=100_000, intake_type="등접수" if lamp else "일반접수", lamp_count=2,
                )
            household = svc.create_household(conn, head_name="가상연화")
            head = svc.get_household(conn, household)["head_member_id"]
            members, spirits = [head], []
            if not lamp:
                members.append(svc.save_member(conn, household, name="가상가족", relation="자녀"))
                spirits.append(svc.save_spirit(conn, household, name="가상영가", bokwi_member_id=head))
            slot = next((row["id"] for row in svc.lamp_slots(conn, event_id)
                         if row["registration_id"] is None), None)
            return svc.create_registration(
                conn, event_id, household, member_ids=members, spirit_ids=spirits, slot_id=slot,
                applicant="가상신청자", pledged=90_000, initial_amount=paid, paid_on="2027-01-01",
            )

    def reviewed(self, path, fields, headers=None):
        status, _, body = self.request(path, headers=headers)
        self.assertEqual(status, 200, body)
        return {**fields, "review": self.review_from(body)}

    def review_from(self, body):
        match = REVIEW_CONTROL.search(body)
        self.assertIsNotNone(match, body)
        return match[1]

    def renew(self, registration_id, headers=None):
        path = f"/intake/{registration_id}/extend"
        status, response, body = self.request(path, self.reviewed(path, {"confirm": 1}, headers), headers=headers)
        self.assertEqual(status, 303, body)
        location = response["Location"]
        self.assertRegex(location, r"^/intake/[0-9]+/adjust\?notice=term-extended$")
        return int(location.split("/")[2]), location

    def cancel_renewal(self, registration_id):
        path = f"/intake/{registration_id}/adjust"
        fields = self.reviewed(path, {"kind": "취소", "reason": "가상 연장 취소"})
        status, _, body = self.request(path, fields)
        self.assertEqual(status, 303, body)

    def ledger_hashes(self, conn):
        return [
            sha256(json.dumps(dict(row), sort_keys=True).encode()).hexdigest()
            for row in conn.execute("SELECT * FROM ledger ORDER BY id")
        ]

    def post_together(self, *posts):
        gate = Barrier(len(posts), timeout=5)

        def post(values):
            gate.wait()
            return self.request(*values)

        with ThreadPoolExecutor(max_workers=len(posts)) as executor:
            return list(executor.map(post, posts))

    def test_extend_term_from_prior_expiry_creates_new_dues(self):
        registration_id = self.register(paid=30_000)
        with self.connection() as conn:
            prior = svc.get_registration(conn, registration_id)
            people = svc.participants(conn, registration_id)
            self.assertIsNone(prior["term_end"])
            svc.save_event(conn, prior["event_id"], amount=110_000)
            hashes = self.ledger_hashes(conn)
            self.assertEqual(len(people), 3)
        preview = self.get(f"/intake/{registration_id}/extend", "연장 미리보기")
        self.assertIn("2028-01-01", preview)
        self.assertIn("2028-12-31", preview)
        self.assertIn("110,000원", preview)
        saved_id, location = self.renew(registration_id, self.as_user("clerk"))
        self.assertIn("이전 접수 1번 보기", self.get(location, "접수 정보"))
        self.assertIn("2028-01-01 ~ 2028-12-31", self.get(f"/intake/{saved_id}", "행사접수 상세"))
        with self.connection() as conn:
            saved = svc.get_registration(conn, saved_id)
            self.assertEqual(saved["renewed_from_id"], registration_id)
            self.assertEqual(saved["reg_no"], prior["reg_no"] + 1)
            for key in ("event_id", "household_id", "applicant", "status"):
                self.assertEqual(saved[key], prior[key])
            self.assertEqual(svc.participants(conn, saved_id), people)
            self.assertEqual((saved["term_start"], saved["term_end"]), ("2028-01-01", "2028-12-31"))
            self.assertEqual((saved["pledged"], saved["paid"], saved["outstanding"]), (110_000, 0, 110_000))
            self.assertEqual(svc.payments(conn, saved_id), [])
            self.assertEqual(svc.get_registration(conn, registration_id), prior)
            self.assertEqual(self.ledger_hashes(conn), hashes)

    def test_extend_term_month_end_and_leap_year_boundaries(self):
        registration_id = self.register()
        cases = (
            ("2027-01-01", "2027-12-31", "2028-01-01", "2028-12-31"),
            ("2028-02-01", "2028-02-29", "2028-03-01", "2028-03-31"),
            ("2028-01-01", "2028-01-31", "2028-02-01", "2028-02-29"),
            ("2027-11-01", "2028-02-29", "2028-03-01", "2028-06-30"),
            ("2028-02-20", "2028-02-29", "2028-03-01", "2028-03-10"),
            ("2027-07-10", "2027-07-10", "2027-07-11", "2027-07-11"),
        )
        for start, end, next_start, next_end in cases:
            with self.subTest(start=start, end=end):
                with self.connection() as conn:
                    conn.execute("UPDATE registration SET term_start = ?, term_end = ? WHERE id = ?",
                                 (start, end, registration_id))
                registration_id, _ = self.renew(registration_id)
                with self.connection() as conn:
                    row = svc.get_registration(conn, registration_id)
                    self.assertEqual((row["term_start"], row["term_end"]), (next_start, next_end))

    def test_extend_requires_confirmation_moves_slot_and_is_audited(self):
        registration_id = self.register(lamp=True)
        path = f"/intake/{registration_id}/extend"
        clerk = self.as_user("clerk")
        with self.connection() as conn:
            prior = svc.get_registration(conn, registration_id)
        self.assertIn("1번 등 위치", self.request(path, headers=clerk)[2])
        for fields in ({}, {"confirm": "on"}):
            status, _, body = self.request(path, fields, headers=clerk)
            self.assertEqual(status, 422)
            self.assertIn("새 기간과 동참금을 확인해 주세요.", body)
        for fields in ({"confirm": 1}, {"confirm": 1, "review": "가상"}, {"confirm": 1, "review": "a" * 64}):
            status, _, body = self.request(path, fields, headers=clerk)
            self.assertEqual(status, 409)
            self.assertIn("새 미리보기를 확인해 주세요.", body)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id)["slot_id"], prior["slot_id"])
            self.assertEqual(len(svc.registrations(conn, event_id=prior["event_id"])), 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.extend'").fetchone()[0], 0)
        saved_id, _ = self.renew(registration_id, clerk)
        with self.connection() as conn:
            self.assertIsNone(svc.get_registration(conn, registration_id)["slot_id"])
            self.assertEqual(svc.get_registration(conn, saved_id)["slot_id"], prior["slot_id"])
            self.assertEqual(svc.lamp_slots(conn, prior["event_id"])[0]["registration_id"], saved_id)
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'term.extend'")
            self.assertEqual((audit["actor_id"], audit["entity"], audit["entity_id"]),
                             (self.user_ids["clerk"], "registration", saved_id))
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail["related"]["registration"], registration_id)
            self.assertEqual(detail["after"]["slot_id"], prior["slot_id"])
            self.assertNotIn(prior["applicant"], audit["detail_json"])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_extend_twice_is_rejected_409(self):
        registration_id = self.register()
        saved_id, _ = self.renew(registration_id)
        for fields in (None, {"confirm": 1}):
            status, _, body = self.request(f"/intake/{registration_id}/extend", fields)
            self.assertEqual(status, 409)
            self.assertIn(f'href="/intake/{saved_id}/adjust"', body)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.extend'").fetchone()[0], 1)

    def test_paid_descendant_blocks_cancel_and_legacy_replacement(self):
        clerk = self.as_user("clerk")
        prior = self.register(lamp=True)
        extend = f"/intake/{prior}/extend"
        middle, _ = self.renew(prior, clerk)
        adjust = f"/intake/{middle}/adjust"
        draft = "가상 중간 접수 취소 초안"
        stale_cancel = self.reviewed(adjust, {"kind": "취소", "reason": draft}, clerk)
        paid, _ = self.renew(middle, clerk)
        status, _, body = self.request(f"/intake/{paid}/pay", {
            "amount": 25_000, "paid_on": "2027-01-02", "worker": "가상 종무원", "method": "현금",
        }, headers=clerk)
        self.assertEqual(status, 303, body)

        def snapshot(conn):
            return {table: conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                    for table in ("registration", "payment", "ledger", "arrears_adjustment", "audit_log")}

        with self.connection() as conn:
            before = snapshot(conn)
            paid_record = svc.get_registration(conn, paid)
            self.assertEqual((paid_record["term_start"], paid_record["pledged"], paid_record["paid"]),
                             ("2029-01-01", 100_000, 25_000))
        fresh_cancel = self.reviewed(adjust, {"kind": "취소", "reason": draft}, clerk)
        for fields in (fresh_cancel, stale_cancel):
            status, _, body = self.request(adjust, fields, headers=clerk)
            self.assertEqual(status, 409, body)
            self.assertIn("취소할 수 없습니다", body)
            self.assertIn(draft, body)
            self.assertIn(f'href="/intake/{paid}/adjust"', body)
        with self.connection() as conn:
            self.assertEqual(snapshot(conn), before)
            free_slot = next(slot["id"] for slot in svc.lamp_slots(conn, paid_record["event_id"])
                             if slot["registration_id"] is None)
            # Build the legacy cancellation with its correction and audit rows.
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (paid,))
        self.cancel_renewal(middle)
        stale_replacement = self.reviewed(extend, {"confirm": 1, "slot_id": free_slot}, clerk)
        with self.connection() as conn:
            conn.execute("UPDATE registration SET status = '접수' WHERE id = ?", (paid,))
            legacy = snapshot(conn)
        for fields in (None, stale_replacement, stale_replacement):
            status, _, body = self.request(extend, fields, headers=clerk)
            self.assertEqual(status, 409, body)
            self.assertIn(f'href="/intake/{paid}/adjust"', body)
            self.assertNotIn("대체 접수 저장", body)
        status, _, canceled = self.request(adjust, headers=clerk)
        self.assertEqual(status, 200, canceled)
        self.assertIn("진행 중인 연장 접수", canceled)
        self.assertIn("가상 연장 취소", canceled)
        self.assertIn(f'href="/intake/{paid}/adjust"', canceled)
        self.assertNotIn("대체 접수 확인", canceled)
        with self.connection() as conn:
            self.assertEqual(snapshot(conn), legacy)
            self.assertEqual(svc.get_registration(conn, paid), paid_record)
            self.assertEqual([slot["registration_id"] for slot in svc.lamp_slots(conn, paid_record["event_id"])],
                             [paid, None])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_legacy_branches_show_all_active_descendants_through_canceled_terms(self):
        prior = self.register()
        middle, _ = self.renew(prior)
        second_middle, _ = self.renew(middle)
        first_active, _ = self.renew(second_middle)
        with self.connection() as conn:
            conn.execute("UPDATE registration SET status = '취소', pledged = 0 WHERE id IN (?, ?)",
                         (middle, second_middle))
            other_middle = conn.execute("""
                INSERT INTO registration (event_id, household_id, applicant, created_on, reg_no, pledged,
                                          status, renewed_from_id, term_start, term_end)
                SELECT event_id, household_id, applicant, created_on, 5, 0, '취소', ?, term_start, term_end
                FROM registration WHERE id = ?
            """, (prior, middle)).lastrowid
            other_active = conn.execute("""
                INSERT INTO registration (event_id, household_id, applicant, created_on, reg_no, pledged,
                                          renewed_from_id, term_start, term_end)
                SELECT event_id, household_id, applicant, created_on, 6, pledged, ?, term_start, term_end
                FROM registration WHERE id = ?
            """, (other_middle, first_active)).lastrowid
        status, _, body = self.request(f"/intake/{prior}/extend")
        self.assertEqual(status, 409, body)
        for active in (first_active, other_active):
            self.assertIn(f'href="/intake/{active}/adjust"', body)
        for canceled in (middle, second_middle, other_middle):
            self.assertIn(f'href="/intake/{canceled}/adjust"', body)
        status, _, body = self.request(f"/intake/{prior}/adjust", self.reviewed(
            f"/intake/{prior}/adjust", {"kind": "취소", "reason": "가상 취소"}))
        self.assertEqual(status, 409, body)
        for active in (first_active, other_active):
            self.assertIn(f'href="/intake/{active}/adjust"', body)
        status, _, body = self.request(f"/intake/{first_active}/extend")
        self.assertEqual(status, 409, body)
        self.assertIn(f'href="/intake/{other_active}/adjust"', body)

    def test_malformed_renewal_links_block_writes(self):
        for malformed in ("cycle", "foreign household", "missing parent"):
            with self.subTest(malformed=malformed):
                prior = self.register(name=f"가상 연결 점검 {malformed}")
                extend = f"/intake/{prior}/extend"
                adjust = f"/intake/{prior}/adjust"
                cancel = self.reviewed(adjust, {"kind": "취소", "reason": "가상 취소 초안"})
                renew = self.reviewed(extend, {"confirm": 1})
                with self.connection() as conn:
                    parent = prior
                    if malformed == "foreign household":
                        parent = self.register(event_id=svc.get_registration(conn, prior)["event_id"])
                    elif malformed == "missing parent":
                        conn.execute("PRAGMA foreign_keys = OFF")
                        parent = 999_999
                    conn.execute("UPDATE registration SET renewed_from_id = ? WHERE id = ?", (parent, prior))
                    audits = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
                for path, fields in ((extend, renew), (adjust, cancel)):
                    status, _, body = self.request(path, fields)
                    self.assertEqual(status, 409, body)
                    self.assertIn("연장 이력의 접수 연결을 확인할 수 없습니다", body)
                with self.connection() as conn:
                    self.assertEqual(svc.get_registration(conn, prior)["status"], "접수")
                    self.assertEqual(conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall(), audits)

    def test_replacement_preserves_legacy_cancellation_payments_and_audit_history(self):
        prior = self.register(paid=30_000, start="2028-02-01", end="2028-02-29")
        path = f"/intake/{prior}/extend"
        clerk = self.as_user("clerk")
        old_form = self.reviewed(path, {"confirm": 1}, clerk)
        canceled, _ = self.renew(prior)
        self.cancel_renewal(canceled)
        with self.connection() as conn:
            previous = svc.get_registration(conn, prior)
            canceled_record = svc.get_registration(conn, canceled)
            people = svc.participants(conn, canceled)
            payments = svc.payments(conn, prior)
            ledger = self.ledger_hashes(conn)
            adjustments = conn.execute("SELECT * FROM arrears_adjustment ORDER BY id").fetchall()
            audits = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
            # Restore the schema 8 index on the populated database before starting the upgrade.
            conn.execute("DROP INDEX registration_active_successor")
            conn.execute("DROP INDEX registration_renewal_history")
            conn.execute("CREATE UNIQUE INDEX registration_renewed_from ON registration(renewed_from_id)")
            conn.execute("PRAGMA user_version = 8")
            db.init(conn)
            db.init(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            svc.save_event(conn, previous["event_id"], amount=125_000)

        canceled_path = f"/intake/{canceled}"
        details = self.get(canceled_path + "/adjust", "가상 연장 취소")
        self.assertIn(f'href="{path}"', details)
        self.assertIn("대체 접수 확인", details)
        self.assertEqual(self.request(canceled_path + "/extend")[0], 422)
        viewer = self.as_user("viewer")
        for fields in (None, old_form):
            self.assertEqual(self.request(path, fields, headers=viewer)[0], 403)

        status, _, preview = self.request(path, old_form, headers=clerk)
        self.assertEqual(status, 409, preview)
        self.assertIn("대체 접수 미리보기", preview)
        self.assertIn(f'href="{canceled_path}/adjust"', preview)
        self.assertIn("125,000원", preview)
        self.assertIn("2028-03-31", preview)
        fields = {"review": self.review_from(preview)}
        self.assertEqual(self.request(path, fields, headers=clerk)[0], 422)
        fields["confirm"] = 1
        status, response, body = self.request(path, fields, headers=clerk)
        self.assertEqual(status, 303, body)
        saved = int(response["Location"].split("/")[2])
        retry_status, retry, _ = self.request(path, fields, headers=clerk)
        self.assertEqual((retry_status, retry["Location"]), (303, response["Location"]))
        self.assertEqual(self.request(path)[0], 409)
        with self.connection() as conn:
            replacement = svc.get_registration(conn, saved)
            self.assertEqual((replacement["renewed_from_id"], replacement["status"]), (prior, "접수"))
            self.assertEqual((replacement["term_start"], replacement["term_end"]), ("2028-03-01", "2028-03-31"))
            self.assertEqual((replacement["pledged"], replacement["paid"]), (125_000, 0))
            self.assertEqual(svc.participants(conn, saved), people)
            self.assertEqual(svc.get_registration(conn, prior), previous)
            self.assertEqual(svc.get_registration(conn, canceled), canceled_record)
            self.assertEqual(svc.payments(conn, prior), payments)
            self.assertEqual(self.ledger_hashes(conn), ledger)
            self.assertEqual(conn.execute("SELECT * FROM arrears_adjustment ORDER BY id").fetchall(), adjustments)
            current_audits = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
            self.assertEqual(current_audits[:len(audits)], audits)
            replacement_audit, = [row for row in current_audits[len(audits):] if row["action"] == "term.extend"]
            related = json.loads(replacement_audit["detail_json"])["related"]
            self.assertEqual((replacement_audit["actor_id"], related["registration"],
                              related["canceled_registration"]), (self.user_ids["clerk"], prior, canceled))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE registration SET status = '접수' WHERE id = ?", (canceled,))
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_replacement_requires_review_of_a_free_lamp_and_rolls_back_on_audit_failure(self):
        prior = self.register(lamp=True)
        path = f"/intake/{prior}/extend"
        canceled, _ = self.renew(prior)
        with self.connection() as conn:
            old = svc.get_registration(conn, canceled)
            released = old["slot_id"]
            other_slot = svc.lamp_slots(conn, old["event_id"])[1]["id"]
        self.cancel_renewal(canceled)
        fields = self.reviewed(path, {"confirm": 1, "slot_id": released})
        occupant = self.register(lamp=True, event_id=old["event_id"])
        status, _, preview = self.request(path, fields)
        self.assertEqual(status, 409, preview)
        self.assertIn("배정할 수 없습니다. 빈 위치를 선택해 주세요.", preview)
        self.assertNotIn(f'<option value="{released}"', preview)
        fields["review"] = self.review_from(preview)
        self.assertEqual(self.request(path, fields)[0], 422)

        with self.connection() as conn:
            svc.save_event(conn, old["event_id"], amount=175_000, end_on="2028-01-31")
        fields["slot_id"] = other_slot
        status, _, preview = self.request(path, fields)
        self.assertEqual(status, 409, preview)
        self.assertIn("175,000원", preview)
        self.assertIn("2028-02-01", preview)
        self.assertIn(f'<option value="{other_slot}" selected>', preview)
        fields["review"] = self.review_from(preview)
        with patch("kumgang.auth.audit", side_effect=svc.RuleError("가상 감사 오류")):
            self.assertEqual(self.request(path, fields)[0], 422)
        with self.connection() as conn:
            slots = svc.lamp_slots(conn, old["event_id"])
            self.assertEqual([row["registration_id"] for row in slots], [occupant, None])
            self.assertEqual(conn.execute("SELECT count(*) FROM registration WHERE renewed_from_id = ?", (prior,))
                             .fetchone()[0], 1)
        saved, replay = self.post_together((path, fields), (path, fields))
        self.assertEqual((saved[0], replay[0]), (303, 303))
        self.assertEqual(saved[1]["Location"], replay[1]["Location"])
        with self.connection() as conn:
            replacement, = conn.execute("""
                SELECT id, pledged, term_start FROM registration WHERE renewed_from_id = ? AND status = '접수'
            """, (prior,))
            self.assertEqual(tuple(replacement)[1:], (175_000, "2028-02-01"))
            self.assertEqual([row["registration_id"] for row in svc.lamp_slots(conn, old["event_id"])],
                             [occupant, replacement["id"]])
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.extend'").fetchone()[0], 2)

    def test_concurrent_replacements_and_stale_reviews_after_another_cancellation(self):
        prior = self.register()
        path = f"/intake/{prior}/extend"
        first, _ = self.renew(prior)
        self.cancel_renewal(first)
        clerk = self.as_user("clerk")
        forms = [self.reviewed(path, {"confirm": 1}, headers) for headers in (None, clerk)]
        results = self.post_together((path, forms[0]), (path, forms[1], clerk))
        self.assertEqual(sorted(result[0] for result in results), [303, 409])
        index = next(i for i, result in enumerate(results) if result[0] == 303)
        location = results[index][1]["Location"]
        second = int(location.split("/")[2])
        self.cancel_renewal(second)

        sessions = (None, clerk)
        status, replay, _ = self.request(path, forms[index], headers=sessions[index])
        self.assertEqual((status, replay["Location"]), (303, f"/intake/{second}/adjust"))
        status, _, preview = self.request(path, forms[1 - index], headers=sessions[1 - index])
        self.assertEqual(status, 409, preview)
        for canceled in (first, second):
            self.assertIn(f'href="/intake/{canceled}/adjust"', preview)
        self.renew(prior)
        with self.connection() as conn:
            successors = conn.execute("SELECT status FROM registration WHERE renewed_from_id = ? ORDER BY id", (prior,))
            self.assertEqual([row["status"] for row in successors], ["취소", "취소", "접수"])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_renewal_rechecks_reviewed_fee_dates_and_lamp(self):
        for changed, new_value in (("fee", "150,000원"), ("dates", "2029-02-28"), ("lamp", "2번 등 위치")):
            with self.subTest(changed=changed):
                registration_id = self.register(lamp=True, name=f"가상 기간 연장 행사 {changed}")
                path = f"/intake/{registration_id}/extend"
                clerk = self.as_user("clerk")
                fields = self.reviewed(path, {"confirm": 1}, clerk)
                with self.connection() as conn:
                    prior = svc.get_registration(conn, registration_id)
                    event_id = prior["event_id"]
                    if changed == "fee":
                        svc.save_event(conn, event_id, amount=150_000)
                    elif changed == "dates":
                        svc.save_event(conn, event_id, end_on="2028-01-31")
                    else:
                        other_slot = svc.lamp_slots(conn, event_id)[1]["id"]
                        svc.change_lamp_slot(conn, registration_id, other_slot)
                    reviewed_after_change = svc.get_registration(conn, registration_id)
                    audit_count = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]

                status, _, fresh = self.request(path, fields, headers=clerk)
                self.assertEqual(status, 409, fresh)
                self.assertIn(new_value, fresh)
                self.assertIn("새 미리보기를 확인해 주세요.", fresh)
                checkbox, = [control for control in FormHTML(fresh).controls if control["name"] == "confirm"]
                self.assertNotIn("checked", checkbox)
                with self.connection() as conn:
                    self.assertEqual(svc.registrations(conn, event_id=event_id), [reviewed_after_change])
                    self.assertEqual(conn.execute("SELECT count(*) FROM audit_log").fetchone()[0], audit_count)
                confirmed = {**fields, "review": self.review_from(fresh)}
                status, response, body = self.request(path, confirmed, headers=clerk)
                self.assertEqual(status, 303, body)
                saved_id = int(response["Location"].split("/")[2])
                with self.connection() as conn:
                    saved = svc.get_registration(conn, saved_id)
                    expected = (150_000 if changed == "fee" else 100_000,
                                "2029-02-28" if changed == "dates" else "2028-12-31",
                                reviewed_after_change["slot_id"])
                    self.assertEqual((saved["pledged"], saved["term_end"], saved["slot_id"]), expected)

    def test_extend_rejects_a_foreign_participant_and_rolls_back_slot_handover(self):
        registration_id = self.register(lamp=True)
        with self.connection() as conn:
            prior = svc.get_registration(conn, registration_id)
            foreign = svc.get_household(conn, 1)["head_member_id"]
            conn.execute("UPDATE registration_participant SET member_id = ? WHERE registration_id = ?",
                         (foreign, registration_id))
        path = f"/intake/{registration_id}/extend"
        status, _, body = self.request(path, self.reviewed(path, {"confirm": 1}))
        self.assertEqual(status, 404)
        self.assertIn("이 축원의 가족을 찾을 수 없습니다.", body)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id)["slot_id"], prior["slot_id"])
            self.assertEqual(len(svc.registrations(conn, event_id=prior["event_id"])), 1)

    def test_extend_rejects_monthly_fee_cancelled_and_out_of_range_terms(self):
        registration_id = self.register(fee_type="월회비")
        path = f"/intake/{registration_id}/extend"
        self.assertEqual(self.request(path, {"confirm": 1})[0], 422)
        with self.connection() as conn:
            event = svc.get_registration(conn, registration_id)["event_id"]
            svc.save_event(conn, event, end_on="9999-12-31")
            conn.execute("UPDATE event SET fee_type = '동참금' WHERE id = ?", (event,))
        self.assertIn("날짜 범위", self.request(path, {"confirm": 1})[2])
        adjust = f"/intake/{registration_id}/adjust"
        self.assertEqual(self.request(adjust, self.reviewed(adjust, {"kind": "취소", "reason": "가상 취소"}))[0], 303)
        self.assertEqual(self.request(path)[0], 422)
        self.assertEqual(self.request(path, {"confirm": 1})[0], 422)

    def test_arrears_edit_zero_and_cancel_are_audited_and_keep_ledger(self):
        registration_id = self.register(lamp=True, paid=30_000)
        path = f"/intake/{registration_id}/adjust"
        clerk = self.as_user("clerk")
        with self.connection() as conn:
            prior = svc.get_registration(conn, registration_id)
            hashes = self.ledger_hashes(conn)
            payments = svc.payments(conn, registration_id)
        for kind, pledged in (("수정", 75_000), ("0원", 30_000)):
            with self.subTest(kind=kind):
                fields = self.reviewed(path, {"kind": kind, "pledged": 75_000, "reason": "가상 <정정>"}, clerk)
                status, headers, body = self.request(path, fields, headers=clerk)
                self.assertEqual(status, 303, body)
                html = self.get(headers["Location"], "미수 금액을 정정했습니다.")
                self.assertIn("가상 &lt;정정&gt;", html)
                with self.connection() as conn:
                    row = svc.get_registration(conn, registration_id)
                    self.assertEqual((row["pledged"], row["status"], row["slot_id"]),
                                     (pledged, "접수", prior["slot_id"]))

        unpaid = self.register(lamp=True, event_id=prior["event_id"])
        unpaid_path = f"/intake/{unpaid}/adjust"
        fields = self.reviewed(unpaid_path, {"kind": "취소", "reason": "가상 중복 접수"}, clerk)
        draft = {**fields, "kind": "수정", "pledged": 60_000, "reason": "가상 취소 전 초안"}
        status, headers, body = self.request(unpaid_path, fields, headers=clerk)
        self.assertEqual(status, 303, body)
        self.assertIn("가상 중복 접수", self.get(headers["Location"], "미수 정정 이력"))
        status, _, replay = self.request(unpaid_path, fields, headers=clerk)
        self.assertEqual(status, 200)
        self.assertIn("미수 금액을 정정했습니다.", replay)
        self.assertNotIn("미수 정정 저장", replay)
        status, _, conflict = self.request(unpaid_path, draft, headers=clerk)
        self.assertEqual(status, 409)
        self.assertIn("가상 취소 전 초안", conflict)
        self.assertNotIn("미수 정정 저장", conflict)
        with self.connection() as conn:
            row = svc.get_registration(conn, unpaid)
            self.assertEqual((row["pledged"], row["status"], row["slot_id"]), (0, "취소", None))
            history = conn.execute("SELECT * FROM arrears_adjustment ORDER BY id").fetchall()
            self.assertEqual([(a["registration_id"], a["kind"], a["before_pledged"], a["after_pledged"])
                              for a in history], [(registration_id, "수정", 90_000, 75_000),
                                                  (registration_id, "0원", 75_000, 30_000), (unpaid, "취소", 90_000, 0)])
            audits = conn.execute("SELECT * FROM audit_log WHERE action = 'term.adjust' ORDER BY id").fetchall()
            self.assertEqual(len(audits), len(history))
            for audit, correction in zip(audits, history):
                self.assertEqual(audit["entity_id"], correction["id"])
                self.assertEqual(audit["actor_id"], correction["actor_id"])
                self.assertEqual(correction["actor_id"], self.user_ids["clerk"])
                self.assertNotIn(correction["reason"], audit["detail_json"])
            self.assertEqual(svc.payments(conn, registration_id), payments)
            self.assertEqual(self.ledger_hashes(conn), hashes)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_arrears_correction_requires_reason_and_rejects_cancel_with_payments(self):
        registration_id = self.register(paid=30_000)
        path = f"/intake/{registration_id}/adjust"
        self.assertEqual(self.request(path, {"kind": "0원", "reason": "가상 확인 없는 요청"})[0], 409)
        for fields, message in (
            ({"kind": "0원", "reason": "  "}, "정정 사유"),
            ({"kind": "수정", "reason": "가상 수정", "pledged": 29_999}, "이미 입금한 금액보다 적을 수 없습니다."),
            ({"kind": "취소", "reason": "가상 취소"}, "입금 내역이 있는 접수는 취소할 수 없습니다. 0원 처리를 사용해 주세요."),
            ({"kind": "미정", "reason": "가상 정정"}, "처리 방법"),
        ):
            with self.subTest(fields=fields):
                status, _, body = self.request(path, self.reviewed(path, fields))
                self.assertEqual(status, 422)
                self.assertIn(message, body)
        with self.connection() as conn:
            ledger = svc.payments(conn, registration_id)[0]["ledger_id"]
            svc.delete_ledger(conn, ledger)
        status, _, body = self.request(path, self.reviewed(path, {"kind": "취소", "reason": "가상 취소"}))
        self.assertEqual(status, 422)
        self.assertIn("입금 내역이 있는 접수", body)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id)["pledged"], 90_000)
            self.assertEqual(conn.execute("SELECT count(*) FROM arrears_adjustment").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.adjust'").fetchone()[0], 0)

    def test_stale_arrears_draft_cannot_restore_waived_dues_and_retry_is_idempotent(self):
        registration_id = self.register(paid=30_000)
        path = f"/intake/{registration_id}/adjust"
        clerk = self.as_user("clerk")
        waiver = self.reviewed(path, {"kind": "0원", "reason": "가상 면제"}, clerk)
        draft = self.reviewed(path, {"kind": "수정", "pledged": 75_000, "reason": "가상 <초안>"})
        self.assertEqual(self.request(path, waiver, headers=clerk)[0], 303)
        status, _, body = self.request(path, draft)
        self.assertEqual(status, 409)
        self.assertIn("현재 금액과 정정 내용을 다시 확인해 주세요.", body)
        self.assertIn('name="pledged" value="75000"', body)
        self.assertIn("가상 &lt;초안&gt;", body)
        self.assertIn("미수 정정 이력", body)
        self.assertIn("가상 면제", body)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id)["pledged"], 30_000)
            self.assertEqual(conn.execute("SELECT count(*) FROM arrears_adjustment").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.adjust'").fetchone()[0], 1)

        confirmed = {**draft, "review": self.review_from(body)}
        self.assertEqual(self.request(path, confirmed)[0], 303)
        for fields, headers in ((waiver, clerk), (confirmed, None)):
            status, _, replay = self.request(path, fields, headers=headers)
            self.assertEqual(status, 200)
            self.assertIn("미수 금액을 정정했습니다.", replay)
        self.assertEqual(self.request(path, {**confirmed, "reason": "가상 다른 요청"})[0], 409)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id)["pledged"], 75_000)
            self.assertEqual([tuple(row) for row in conn.execute("""
                SELECT before_pledged, after_pledged FROM arrears_adjustment ORDER BY id
            """)], [(90_000, 30_000), (30_000, 75_000)])
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.adjust'").fetchone()[0], 2)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_concurrent_arrears_submissions_check_history_even_when_amount_does_not_change(self):
        for same_request, expected in ((True, [200, 303]), (False, [303, 409])):
            with self.subTest(same_request=same_request):
                registration_id = self.register(name=f"가상 동시 정정 행사 {same_request}")
                path = f"/intake/{registration_id}/adjust"
                fields = self.reviewed(path, {"kind": "수정", "pledged": 90_000, "reason": "가상 금액 확인"})
                other = fields if same_request else {**fields, "reason": "가상 다른 사유"}
                results = self.post_together((path, fields), (path, other))
                self.assertEqual(sorted(status for status, _, _ in results), expected)
                with self.connection() as conn:
                    correction, = conn.execute(
                        "SELECT id FROM arrears_adjustment WHERE registration_id = ?", (registration_id,))
                    audit, = conn.execute(
                        "SELECT id FROM audit_log WHERE action='term.adjust' AND entity_id = ?", (correction["id"],))
                    self.assertIsNotNone(audit["id"])

    def test_access_denials_and_failed_audit_roll_back_both_saves(self):
        registration_id = self.register(lamp=True)
        viewer = self.as_user("viewer")
        with self.connection() as conn:
            prior = svc.get_registration(conn, registration_id)
        for action, fields in (("extend", {"confirm": 1}), ("adjust", {"kind": "취소", "reason": "가상 취소"})):
            with self.subTest(action=action):
                path = f"/intake/{registration_id}/{action}"
                for payload in (None, fields):
                    self.assertEqual(self.request(path, payload, headers=viewer)[0], 403)
                fields = self.reviewed(path, fields)
                with patch("kumgang.auth.audit", side_effect=svc.RuleError("가상 감사 오류")):
                    self.assertEqual(self.request(path, fields)[0], 422)
                self.assertEqual(self.request(f"/intake/99999/{action}", fields)[0], 404)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id), prior)
            self.assertEqual(len(svc.registrations(conn, event_id=prior["event_id"])), 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM arrears_adjustment").fetchone()[0], 0)
            audits = conn.execute("SELECT action, actor_id FROM audit_log WHERE action LIKE 'term.%' "
                                  "OR action = 'access.denied'").fetchall()
            self.assertEqual([tuple(a) for a in audits], [("access.denied", self.user_ids["viewer"])] * 4)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_concurrent_renewal_saves_one_successor_and_hands_over_lamp_once(self):
        registration_id = self.register(lamp=True)
        path = f"/intake/{registration_id}/extend"
        clerk = self.as_user("clerk")
        results = self.post_together(
            (path, self.reviewed(path, {"confirm": 1})),
            (path, self.reviewed(path, {"confirm": 1}, clerk), clerk),
        )
        self.assertEqual(sorted(status for status, _, _ in results), [303, 409])
        with self.connection() as conn:
            saved, = conn.execute("SELECT * FROM registration WHERE renewed_from_id = ?", (registration_id,))
            slots = svc.lamp_slots(conn, saved["event_id"])
            self.assertEqual(slots[0]["registration_id"], saved["id"])
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.extend'").fetchone()[0], 1)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_concurrent_cancellation_and_renewal_cannot_both_commit(self):
        clerk = self.as_user("clerk")
        registration_id = self.register(lamp=True)
        middle, _ = self.renew(registration_id, clerk)
        adjust = f"/intake/{middle}/adjust"
        extend = f"/intake/{middle}/extend"
        draft = "가상 동시 취소 초안"
        cancel = self.reviewed(adjust, {"kind": "취소", "reason": draft}, clerk)
        renew = self.reviewed(extend, {"confirm": 1}, clerk)
        canceled, renewed = self.post_together((adjust, cancel, clerk), (extend, renew, clerk))
        self.assertIn((canceled[0], renewed[0]), ((303, 422), (409, 303)))
        with self.connection() as conn:
            record = svc.get_registration(conn, middle)
            slots = svc.lamp_slots(conn, record["event_id"])
            descendants = conn.execute("SELECT id FROM registration WHERE renewed_from_id = ?", (middle,)).fetchall()
            if canceled[0] == 303:
                self.assertEqual((record["status"], descendants, slots[0]["registration_id"]), ("취소", [], None))
                self.assertEqual(self.request(adjust, cancel, headers=clerk)[0], 200)
            else:
                descendant, = descendants
                self.assertEqual(record["status"], "접수")
                self.assertEqual(slots[0]["registration_id"], descendant["id"])
                self.assertIn(draft, canceled[2])
                self.assertIn(f'href="/intake/{descendant["id"]}/adjust"', canceled[2])
                replay = self.request(extend, renew, headers=clerk)
                self.assertEqual((replay[0], replay[1]["Location"]), (303, renewed[1]["Location"]))
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_concurrent_payment_and_correction_preserve_paid_floor(self):
        registration_id = self.register(paid=30_000)
        path = f"/intake/{registration_id}"
        adjust = f"{path}/adjust"
        fields = self.reviewed(adjust, {"kind": "수정", "pledged": 40_000, "reason": "가상 동시 정정"})
        pay, correct = self.post_together(
            (f"{path}/pay", {"amount": 20_000, "paid_on": "2027-01-02"}),
            (adjust, fields),
        )
        self.assertIn((pay[0], correct[0]), ((303, 409), (422, 303)))
        if pay[0] == 303:
            status, _, body = self.request(adjust, {**fields, "review": self.review_from(correct[2])})
            self.assertEqual(status, 422)
            self.assertIn("이미 입금한 금액보다 적을 수 없습니다.", body)
        with self.connection() as conn:
            row = svc.get_registration(conn, registration_id)
            expected = (90_000, 50_000) if pay[0] == 303 else (40_000, 30_000)
            self.assertEqual((row["pledged"], row["paid"]), expected)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_k17_walkthrough_labels_exist(self):
        registration_id = self.register(lamp=True)
        prior = f"/intake/{registration_id}"
        clerk = self.as_user("clerk")
        preview_path = prior + "/extend"
        status, _, preview = self.request(preview_path, headers=clerk)
        self.assertEqual(status, 200, preview)
        scenario = run_path(str(SCENARIO))
        canceled_id, _ = self.renew(registration_id)
        canceled = f"/intake/{canceled_id}/adjust"
        status, _, body = self.request(canceled, self.reviewed(canceled, {"kind": "취소", "reason": scenario["CANCEL_REASON"]}))
        self.assertEqual(status, 303, body)
        canceled_html = self.get(canceled, scenario["CANCEL_REASON"])
        replacement_path = preview_path + "#replacement"
        replacement_html = self.get(preview_path, "대체 접수 미리보기")
        with self.connection() as conn:
            event_id = svc.get_registration(conn, registration_id)["event_id"]
            slot_id = svc.lamp_slots(conn, event_id)[0]["id"]
        status, response, body = self.request(preview_path, {
            "review": self.review_from(replacement_html), "confirm": 1, "slot_id": slot_id,
        })
        self.assertEqual(status, 303, body)
        saved = response["Location"]
        saved_id = int(saved.split("/")[2])
        adjust = f"/intake/{saved_id}/adjust"
        status, headers, body = self.request(adjust, self.reviewed(adjust, {"kind": "0원", "reason": scenario["REASON"]}))
        self.assertEqual(status, 303, body)
        values = dict(prior=prior, canceled=canceled, replacement=replacement_path,
                      saved=saved, result=headers["Location"], reg_no=1)
        forms = {preview_path: FormHTML(preview), canceled: FormHTML(canceled_html),
                 replacement_path: FormHTML(replacement_html)}
        for path, label, role in scenario["LABELS"]:
            path, label = path.format(**values), label.format(**values)
            with self.subTest(path=path, label=label):
                if path not in forms:
                    status, _, html = self.request(path, headers=clerk)
                    self.assertEqual(status, 200, html)
                    forms[path] = FormHTML(html)
                html = forms[path]
                if role:
                    self.assertIn(label, html.elements[role])
                else:
                    controls = [control for control in html.controls if html.labels[control.get("id")] == [label]]
                    self.assertEqual(len(controls), 1)


if __name__ == "__main__":
    unittest.main()
