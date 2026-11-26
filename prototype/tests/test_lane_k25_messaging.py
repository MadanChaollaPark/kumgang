"""K25 문자 준비, 수신자 검토와 로컬 보관을 HTTP 진입점에서 확인한다."""

from contextlib import closing
from datetime import date
import json
import re
import unittest
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc
from kumgang.domains import messaging


class MessagingHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def make_household(self, name, mobile="010-0000-7201", consent=True):
        with self.connection() as conn:
            household = svc.create_household(conn, name, mobile=mobile, sms_ok=consent)
            return household, svc.get_household(conn, household)["head_member_id"]

    def make_event(self):
        with self.connection() as conn:
            return svc.save_event(conn, year=2026, category="일반행사", name="가상 연꽃 법회",
                                  start_on="2026-11-20", end_on="2026-11-22")

    def register(self, event, household, member):
        with self.connection() as conn:
            return svc.create_registration(conn, event, household, member_ids=[member])

    def review(self, **fields):
        draft = {"stage": "review", "callback": "010 0000 7200", "body": "가상 안내", **fields}
        status, _, html = self.request("/messages", draft)
        self.assertEqual(status, 200, html)
        self.assertIn("수신자 검토", html)
        signature = {
            name: re.search(rf'name="{name}" value="([0-9a-f]+)"', html)[1]
            for name in ("review_id", "review_token")
        }
        return {**draft, **signature, "stage": "archive"}, html

    def one_archive(self):
        with self.connection() as conn:
            row, = svc.sms_outbox(conn)
            return row

    def test_compose_from_event_lists_consenting_mobiles_and_exclusions(self):
        event = self.make_event()
        fixtures = [
            ("가상수신", "010-0000-7201", True),
            ("가상미동의", "010-0000-7202", False),
            ("가상번호없음", "", True),
            ("가상검토대기", "010-0000-7203", True),
            ("가상번호오류", "010-가상번호", True),
            ("가상취소", "010-0000-7204", True),
        ]
        ids = []
        for fixture in fixtures:
            hid, mid = self.make_household(*fixture)
            ids.append((hid, self.register(event, hid, mid)))
        with self.connection() as conn:
            conn.execute("UPDATE household SET flags_review = 1 WHERE id = ?", (ids[3][0],))
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (ids[5][1],))
        html = self.get(f"/messages?source=event&event={event}", "가상 연꽃 법회")
        rows = re.findall(r"<tr>.*?</tr>", html)
        for name, expected in (
            ("가상수신", "가상수신 선택"), ("가상미동의", "수신 동의 없음"),
            ("가상번호없음", "휴대전화 없음"), ("가상검토대기", "수신 동의 확인 필요"),
            ("가상번호오류", "휴대전화 형식 확인 필요"),
        ):
            row, = [row for row in rows if name in row]
            self.assertIn(expected, row)
            if name != "가상수신":
                self.assertNotIn('name="household_ids"', row)
        self.assertNotIn("가상취소", " ".join(rows))
        status, _, html = self.request("/messages", {
            "source": "event", "event": event, "stage": "review", "callback": "010-0000-7200", "body": "안내",
            "household_ids": [ids[0][0], ids[1][0]],
        })
        self.assertEqual(status, 422)
        self.assertIn("수신 동의가 바뀌었습니다", html)

    def test_compose_from_birthday_and_expiry_sources(self):
        household, head = self.make_household("가상생일대주")
        event = self.make_event()
        registration = self.register(event, household, head)
        fallback, fallback_member = self.make_household("가상행사종료")
        self.register(event, fallback, fallback_member)
        skipped, skipped_member = self.make_household("가상개별만료제외")
        skipped_registration = self.register(event, skipped, skipped_member)
        renewed, renewed_member = self.make_household("가상연장완료")
        previous = self.register(event, renewed, renewed_member)
        successor = self.register(event, renewed, renewed_member)
        with self.connection() as conn:
            svc.save_member(conn, household, head, birth_y=1980, birth_m=2, birth_d=29)
            svc.save_member(conn, household, name="가상생일가족", relation="자녀", calendar="음",
                            birth_y=2000, birth_m=2, birth_d=3, mobile="010-0000-7211")
            svc.save_member(conn, household, name="가상휴대전화미등록", relation="자녀",
                            birth_y=2000, birth_m=2, birth_d=5)
            conn.execute("UPDATE registration SET term_end = ? WHERE id = ?", ("2026-11-21", registration))
            conn.execute("UPDATE registration SET term_end = ? WHERE id = ?", ("2026-11-23", skipped_registration))
            conn.execute("UPDATE registration SET term_end = ?, renewed_from_id = ? WHERE id = ?",
                         ("2026-11-24", previous, successor))
        with patch.object(db, "today", return_value=date(2026, 11, 20)):
            html = self.get("/messages?source=birthday&month=2", "가상생일대주 선택")
            self.assertIn("02-29", html)
            self.assertIn("음력 02-03", html)
            self.assertIn("가상생일가족 선택", html)
            self.assertIn("010-0000-7211", html)
            self.assertRegex(html, r"가상휴대전화미등록</td>.*?휴대전화 없음")
            html = self.get("/messages?source=expiry&days=1", "기간 만료 · 2026-11-20 ~ 2026-11-21")
            self.assertIn("가상생일대주 선택", html)
            self.assertNotIn("가상행사종료 선택", html)
            html = self.get("/messages?source=expiry&days=2", "가상행사종료 선택")
            self.assertIn("가상생일대주 선택", html)
            self.assertNotIn("가상개별만료제외 선택", html)
            self.assertNotIn("가상연장완료 선택", html)
            payload, review = self.review(source="expiry", days=2, household_ids=[registration],
                                          body="{이름} {행사} {날짜}")
            self.assertIn("가상생일대주 가상 연꽃 법회 2026-11-21", review)
            self.submit("/messages", payload, "message-archived")

    def test_household_prefill_and_modum_source_stay_scoped(self):
        hid, _ = self.make_household("가상모듬회원")
        self.make_household("가상모듬외부")
        with self.connection() as conn:
            group = conn.execute("INSERT INTO modum (name) VALUES ('가상 전용 모듬')").lastrowid
            svc.set_modum_members(conn, group, [hid], "add")
        html = self.get(f"/messages?household={hid}", "가상모듬회원 선택")
        self.assertIn(f'<option value="{hid}" selected>', html)
        html = self.get(f"/messages?source=modum&modum={group}", "가상 전용 모듬")
        self.assertIn("가상모듬회원 선택", html)
        self.assertNotIn("가상모듬외부", html)

    def test_byte_count_switches_to_mms_and_rejects_over_limit(self):
        household, _ = self.make_household("가상바이트")
        draft = {"household": household, "household_ids": [household]}
        for body, label in (("한" * 45, "SMS · 90바이트"), ("한" * 45 + "A", "MMS · 91바이트"),
                            ("한" * 1000, "MMS · 2000바이트"), ("한" * 44 + "🙂", "MMS · 92바이트")):
            with self.subTest(label=label):
                _, html = self.review(body=body, **draft)
                self.assertIn(label, html)
        status, _, html = self.request("/messages", {
            "stage": "review", "callback": "010-0000-7200", "body": "한" * 1000 + "A", **draft,
        })
        self.assertEqual(status, 422)
        self.assertIn("2,000바이트까지", html)
        status, _, _ = self.request("/messages", {
            "stage": "review", "callback": "가상 번호", "body": "안내", **draft,
        })
        self.assertEqual(status, 422)

    def test_archive_requires_current_review_token_and_is_audited(self):
        event = self.make_event()
        hid, mid = self.make_household("가상검토")
        second, second_member = self.make_household("가상추가 검토", "010-0000-7202")
        self.register(event, hid, mid)
        self.register(event, second, second_member)
        draft = {"source": "event", "event": event, "household_ids": [hid], "body": "가상 검토 본문"}
        payload, _ = self.review(**draft)
        for changes, headers in (
            ({"review_token": ""}, None), ({"body": "다른 본문"}, None),
            ({"callback": "010-0000-7203"}, None), ({"household_ids": [hid, second]}, None),
            ({"review_token": "a" * 63 + "가"}, None), ({}, self.as_user("clerk")),
        ):
            status, _, html = self.request("/messages", {**payload, **changes}, headers=headers)
            self.assertEqual(status, 422)
            self.assertIn("다시 검토해 주세요", html)
        with self.connection() as conn:
            conn.execute("UPDATE household SET mobile = ? WHERE id = ?", ("010-0000-7299", hid))
        status, _, html = self.request("/messages", payload)
        self.assertEqual(status, 422)
        self.assertIn("다시 검토해 주세요", html)
        self.assertIn("010-0000-7299", html)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM audit_log WHERE action = 'messaging.compose'"
            ).fetchone()[0], 0)
        payload, _ = self.review(**draft)
        self.submit("/messages", payload, "message-archived")
        status, _, html = self.request("/messages", payload)
        self.assertEqual(status, 200)
        self.assertIn("문자 보관 기록", html)
        row, people = self.one_archive()
        self.assertEqual(people[0]["number"], "010-0000-7299")
        with self.connection() as conn:
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'messaging.compose'").fetchall()
            self.assertEqual((audit["actor_id"], audit["entity_id"]), (self.user_ids["admin"], row["id"]))
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail["related"]["recipient_count"], 1)
            self.assertNotIn("010-0000", audit["detail_json"])
            self.assertNotIn("가상", audit["detail_json"])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_template_crud_placeholder_fill_and_admin_only_delete(self):
        event = self.make_event()
        household, member = self.make_household("가상치환수신")
        self.register(event, household, member)
        template = {"name": "가상 법회 알림", "body": "{이름}님, {날짜} {행사}"}
        self.submit("/messages/templates", template, "template-saved")
        status, _, html = self.request("/messages/templates", template)
        self.assertEqual(status, 422)
        self.assertIn("같은 이름", html)
        status, _, html = self.request("/messages/templates", {"name": "가상 오류", "body": "{휴대전화}"})
        self.assertEqual(status, 422)
        self.assertIn("{이름}, {행사}, {날짜}", html)
        with self.connection() as conn:
            tid = conn.execute("SELECT id FROM sms_template WHERE name = ?", (template["name"],)).fetchone()["id"]
        path = f"/messages/templates/{tid}"
        payload, html = self.review(source="event", event=event, household_ids=[household], template_id=tid)
        self.assertIn("가상치환수신님, 2026-11-20 가상 연꽃 법회", html)
        status, headers, _ = self.request(path, {**template, "body": "{이름}님, {행사} 안내"},
                                          headers=self.as_user("clerk"))
        self.assertEqual(status, 303)
        self.assertIn("template-saved", headers["Location"])
        self.assertEqual(self.request("/messages", payload)[0], 422)
        self.assertEqual(self.request(f"{path}/delete", {"confirm": "1"}, headers=self.as_user("clerk"))[0], 403)
        self.assertEqual(self.request(f"{path}/delete", {})[0], 422)
        payload, html = self.review(source="event", event=event, household_ids=[household], template_id=tid)
        self.assertIn("가상치환수신님, 가상 연꽃 법회 안내", html)
        location = self.submit("/messages", payload, "message-archived")
        row, people = self.one_archive()
        self.assertEqual(row["template_id"], tid)
        self.assertEqual(people[0]["body"], "가상치환수신님, 가상 연꽃 법회 안내")
        self.submit(f"{path}/delete", {"confirm": "1"}, "template-deleted")
        row, _ = self.one_archive()
        self.assertIsNone(row["template_id"])
        html = self.get(location, "가상 법회 알림")
        self.assertIn("가상치환수신님, 가상 연꽃 법회 안내", html)
        with self.connection() as conn:
            actions = {row["action"] for row in conn.execute("SELECT action FROM audit_log")}
        self.assertTrue({"messaging.templates", "messaging.template", "messaging.remove_template"} <= actions)

    def test_archive_records_source_callback_and_never_sends(self):
        event = self.make_event()
        first, first_member = self.make_household("가상첫수신")
        second, second_member = self.make_household("가상두번째수신", "010-0000-7202")
        self.register(event, first, first_member)
        self.register(event, second, second_member)
        payload, _ = self.review(source="event", event=event, household_ids=[first, second], body="{이름}님 <확인>")
        status, _, html = self.request("/messages", {**payload, "stage": "edit"})
        self.assertEqual(status, 200)
        self.assertIn("{이름}님 &lt;확인&gt;", html)
        self.assertIn("가상첫수신 선택", html)
        self.assertIn("가상두번째수신 선택", html)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])
        location = self.submit("/messages", payload, "message-archived")
        row, people = self.one_archive()
        self.assertEqual((row["source"], row["callback"], row["kind"], row["status"]),
                         ("행사 · 2026년 가상 연꽃 법회", "010-0000-7200", "SMS", "보관(미발송)"))
        self.assertEqual(row["byte_count"], max(person["byte_count"] for person in people))
        self.assertEqual([person["body"] for person in people], ["가상첫수신님 <확인>", "가상두번째수신님 <확인>"])
        denied = self.request("/messages", payload, headers=self.as_user("viewer"))
        self.assertEqual(denied[0], 403)
        status, _, html = self.request(location, headers=self.as_user("viewer"))
        self.assertEqual(status, 200)
        self.assertIn("보관(미발송)", html)
        self.assertIn("가상첫수신님 &lt;확인&gt;", html)
        self.assertNotIn("<확인>", html)

    def test_history_reads_legacy_archive(self):
        household, _ = self.make_household("가상이전기록")
        with self.connection() as conn:
            svc.archive_sms(conn, "가상 이전 본문", [household])
        html = self.get("/messages/history", "이전 보관 기록")
        self.assertIn("가상 이전 본문", html)
        self.assertIn("미기록", html)

    def test_large_audience_batches_keep_review_scoped(self):
        event = self.make_event()
        households = []
        for number in range(1, 4):
            household, member = self.make_household(f"가상 묶음{number}", f"010-0000-721{number}")
            self.register(event, household, member)
            households.append(household)
        draft = {"source": "event", "event": event, "batch": 2}
        with patch.object(messaging, "BATCH_SIZE", 2):
            html = self.get(f"/messages?source=event&event={event}", "다음 묶음")
            self.assertIn("대상 묶음 1 / 2", html)
            self.assertNotIn("가상 묶음3 선택", html)
            html = self.get(f"/messages?source=event&event={event}&batch=2", "대상 묶음 2 / 2")
            self.assertIn("가상 묶음3 선택", html)
            status, _, _ = self.request("/messages", {
                **draft, "stage": "review", "callback": "010-0000-7200", "body": "가상 안내",
                "household_ids": [households[0]],
            })
            self.assertEqual(status, 422)
            payload, _ = self.review(**draft, household_ids=[households[-1]])
            self.submit("/messages", payload, "message-archived")
            _, people = self.one_archive()
            self.assertEqual([row["name"] for row in people], ["가상 묶음3"])

    def test_k25_walkthrough_labels_exist(self):
        from walkthroughs.scenarios.k25_messaging import LABELS

        household, _ = self.make_household("가상검토 수신")
        event = self.make_event()
        _, review = self.review(household=household, household_ids=[household])
        pages = {"/messages#review": FormHTML(review)}
        for path, label, role in LABELS:
            path = path.format(household=household, event=event)
            with self.subTest(path=path, label=label):
                if path not in pages:
                    status, _, html = self.request(path)
                    self.assertEqual(status, 200, html)
                    pages[path] = FormHTML(html)
                parsed = pages[path]
                if role:
                    self.assertIn(label, parsed.elements[role])
                else:
                    controls = [control for control in parsed.controls if parsed.labels[control.get("id")] == [label]]
                    self.assertEqual(len(controls), 1)


if __name__ == "__main__":
    unittest.main()
