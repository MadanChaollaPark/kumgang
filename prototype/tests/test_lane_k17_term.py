"""K17 기간 연장과 미수 정정의 HTTP 회귀 검증."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
from runpy import run_path
from threading import Barrier
import unittest
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import PROTOTYPE, WebFixture, auth, db, svc


SCENARIO = PROTOTYPE.parent / "walkthroughs" / "scenarios" / "k17_term.py"


class TermHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def register(self, *, start="2027-01-01", end="2027-12-31", lamp=False,
                 fee_type="동참금", paid=0, event_id=None):
        with self.connection() as conn:
            if event_id is None:
                event_id = svc.save_event(
                    conn, year=2027, category="인등행사" if lamp else "일반행사",
                    name="가상 기간 연장 행사", start_on=start, end_on=end, fee_type=fee_type,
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

    def renew(self, registration_id, headers=None):
        status, response, body = self.request(f"/intake/{registration_id}/extend", {"confirm": 1}, headers=headers)
        self.assertEqual(status, 303, body)
        location = response["Location"]
        self.assertRegex(location, r"^/intake/[0-9]+/adjust\?notice=term-extended$")
        return int(location.split("/")[2]), location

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

    def test_extend_rejects_a_foreign_participant_and_rolls_back_slot_handover(self):
        registration_id = self.register(lamp=True)
        with self.connection() as conn:
            prior = svc.get_registration(conn, registration_id)
            foreign = svc.get_household(conn, 1)["head_member_id"]
            conn.execute("UPDATE registration_participant SET member_id = ? WHERE registration_id = ?",
                         (foreign, registration_id))
        status, _, body = self.request(f"/intake/{registration_id}/extend", {"confirm": 1})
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
        self.assertEqual(self.request(f"/intake/{registration_id}/adjust", {"kind": "취소", "reason": "가상 취소"})[0],
                         303)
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
                status, headers, body = self.request(
                    path, {"kind": kind, "pledged": 75_000, "reason": "가상 <정정>"}, headers=clerk)
                self.assertEqual(status, 303, body)
                html = self.get(headers["Location"], "미수 금액을 정정했습니다.")
                self.assertIn("가상 &lt;정정&gt;", html)
                with self.connection() as conn:
                    row = svc.get_registration(conn, registration_id)
                    self.assertEqual((row["pledged"], row["status"], row["slot_id"]),
                                     (pledged, "접수", prior["slot_id"]))

        unpaid = self.register(lamp=True, event_id=prior["event_id"])
        unpaid_path = f"/intake/{unpaid}/adjust"
        fields = {"kind": "취소", "reason": "가상 중복 접수"}
        status, headers, body = self.request(unpaid_path, fields, headers=clerk)
        self.assertEqual(status, 303, body)
        self.assertIn("가상 중복 접수", self.get(headers["Location"], "미수 정정 이력"))
        self.assertEqual(self.request(unpaid_path, fields, headers=clerk)[0], 422)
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
        for fields, message in (
            ({"kind": "0원", "reason": "  "}, "정정 사유"),
            ({"kind": "수정", "reason": "가상 수정", "pledged": 29_999}, "이미 입금한 금액보다 적을 수 없습니다."),
            ({"kind": "취소", "reason": "가상 취소"}, "입금 내역이 있는 접수는 취소할 수 없습니다. 0원 처리를 사용해 주세요."),
            ({"kind": "미정", "reason": "가상 정정"}, "처리 방법"),
        ):
            with self.subTest(fields=fields):
                status, _, body = self.request(path, fields)
                self.assertEqual(status, 422)
                self.assertIn(message, body)
        with self.connection() as conn:
            ledger = svc.payments(conn, registration_id)[0]["ledger_id"]
            svc.delete_ledger(conn, ledger)
        status, _, body = self.request(path, {"kind": "취소", "reason": "가상 취소"})
        self.assertEqual(status, 422)
        self.assertIn("입금 내역이 있는 접수", body)
        with self.connection() as conn:
            self.assertEqual(svc.get_registration(conn, registration_id)["pledged"], 90_000)
            self.assertEqual(conn.execute("SELECT count(*) FROM arrears_adjustment").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.adjust'").fetchone()[0], 0)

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
        path, fields = f"/intake/{registration_id}/extend", {"confirm": 1}
        results = self.post_together((path, fields), (path, fields, self.as_user("clerk")))
        self.assertEqual(sorted(status for status, _, _ in results), [303, 409])
        with self.connection() as conn:
            saved, = conn.execute("SELECT * FROM registration WHERE renewed_from_id = ?", (registration_id,))
            slots = svc.lamp_slots(conn, saved["event_id"])
            self.assertEqual(slots[0]["registration_id"], saved["id"])
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action='term.extend'").fetchone()[0], 1)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_concurrent_payment_and_correction_preserve_paid_floor(self):
        registration_id = self.register(paid=30_000)
        path = f"/intake/{registration_id}"
        pay, correct = self.post_together(
            (f"{path}/pay", {"amount": 20_000, "paid_on": "2027-01-02"}),
            (f"{path}/adjust", {"kind": "수정", "pledged": 40_000, "reason": "가상 동시 정정"}),
        )
        self.assertEqual(sorted((pay[0], correct[0])), [303, 422])
        with self.connection() as conn:
            row = svc.get_registration(conn, registration_id)
            expected = (90_000, 50_000) if pay[0] == 303 else (40_000, 30_000)
            self.assertEqual((row["pledged"], row["paid"]), expected)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_k17_walkthrough_labels_exist(self):
        registration_id = self.register()
        prior = f"/intake/{registration_id}"
        clerk = self.as_user("clerk")
        preview_path = prior + "/extend"
        status, _, preview = self.request(preview_path, headers=clerk)
        self.assertEqual(status, 200, preview)
        saved_id, saved = self.renew(registration_id)
        scenario = run_path(str(SCENARIO))
        status, headers, body = self.request(
            f"/intake/{saved_id}/adjust", {"kind": "0원", "reason": scenario["REASON"]})
        self.assertEqual(status, 303, body)
        values = dict(prior=prior, saved=saved, result=headers["Location"], reg_no=1)
        forms = {preview_path: FormHTML(preview)}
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
