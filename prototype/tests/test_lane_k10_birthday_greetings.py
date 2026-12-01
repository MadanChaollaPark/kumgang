"""K10 birthday list, letters and recurring greeting verification."""

from contextlib import closing
from datetime import date
from html import unescape
import json
import re
from unittest.mock import patch
from urllib.parse import urlencode

from test_web import WebFixture, auth, db, svc
from kumgang import calendar_entries, maintenance


PRESETS = "/birthdays/presets"


class BirthdayGreetingsHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def person(self, name, month=5, day=10, *, calendar="양", consent=True, unknown=False):
        with self.connection() as conn:
            household = svc.create_household(conn, name, road_addr="가상 연꽃로", addr_unknown=unknown,
                                             mobile="010-0000-7701", sms_ok=consent)
            member = svc.get_household(conn, household)["head_member_id"]
            svc.save_member(conn, household, member, birth_y=1980, birth_m=month, birth_d=day, calendar=calendar)
        return household, member

    def template(self):
        self.submit("/messages/templates", {
            "name": "가상 생일 인사", "body": "{이름}님 {날짜} 생일을 축하합니다.",
        }, "template-saved")
        with self.connection() as conn:
            return conn.execute("SELECT id FROM sms_template WHERE name = '가상 생일 인사'").fetchone()["id"]

    @staticmethod
    def hidden(html, name):
        return unescape(re.search(rf'name="{name}" value="([^"]*)"', html)[1])

    def test_birthday_search_sorts_filters_and_limits_the_print_selection(self):
        head, member = self.person("가상나다", day=10)
        _, later = self.person("가상가다", day=20)
        _, unknown = self.person("가상주소대기", day=12, unknown=True)
        with self.connection() as conn:
            svc.save_member(conn, head, name="가상가족", relation="형제", birth_y=1980, birth_m=5, birth_d=15)
        scope = {
            "basis": "calendar", "year": "2026", "start": "05-01", "end": "05-31",
            "people": "head", "address": "mailable", "min_age": "47", "max_age": "47",
        }
        for sort, ordered in (
            ("birthday", ("가상나다", "가상가다")),
            ("name", ("가상가다", "가상나다")),
            ("number", ("가상나다", "가상가다")),
        ):
            with self.subTest(sort=sort):
                html = self.get("/birthdays?" + urlencode({**scope, "sort": sort}), "검색 결과 · 2명")
                self.assertLess(html.index(ordered[0] + " 선택"), html.index(ordered[1] + " 선택"))
                self.assertIn(f'value="{member}:2026-05-10"', html)
                self.assertNotIn("가상가족 선택", html)
                self.assertNotIn("가상주소대기 선택", html)
                self.assertIn("반복 인사 조건 저장", html)
        print_scope = {**scope, "sort": "name", "member_ids": [f"{member}:2026-05-10", f"{later}:2026-05-20"]}
        html = self.get("/birthdays/letter?" + urlencode(print_scope, doseq=True), "생일 편지 미리보기")
        self.assertLess(html.index("가상가다 님"), html.index("가상나다 님"))
        self.assertIn("2026-05-20", html)
        invalid = {**scope, "member_ids": f"{unknown}:2026-05-12"}
        self.assertEqual(self.request("/birthdays/letter?" + urlencode(invalid))[0], 404)

    def test_preset_recomputes_recipients_by_year_and_rejects_stale_consent(self):
        prior, member = self.person("가상과거동의")
        _, outside = self.person("가상범위밖", month=6)
        template = self.template()
        saved = {
            "name": "가상 오월 인사", "basis": "calendar", "start": "05-01", "end": "05-31",
            "people": "head", "address": "mailable", "sort": "name",
            "callback": "010 0000 7700", "template_id": template,
        }
        self.submit(PRESETS, saved, "birthday-preset-saved")
        with self.connection() as conn:
            rule = conn.execute("SELECT * FROM birthday_greeting_preset WHERE name = ?", (saved["name"],)).fetchone()
            self.assertNotIn("year", json.loads(rule["scope_json"]))
            self.assertNotIn(str(member), json.loads(rule["scope_json"]).values())
        path = f'/messages?birthday_preset={rule["id"]}&year=2027'
        launch = self.get(PRESETS + "?year=2027", "가상 오월 인사 문자 준비")
        self.assertIn(path, unescape(launch))
        compose = self.get(path, "가상과거동의 선택")
        self.assertIn(f'value="{member}:2027-05-10"', compose)
        self.assertNotIn(f'value="{outside}:2027-06-10"', compose)
        self.assertIn(f'<option value="{template}" selected>', compose)
        self.assertIn('name="callback" value="010-0000-7700"', compose)
        fields = {
            name: self.hidden(compose, name)
            for name in ("source", "month", "batch", "start", "end", "basis", "year", "people", "address",
                         "sort", "birthday_preset", "callback")
        }
        draft = {**fields, "template_id": template, "stage": "review", "household_ids": f"{member}:2027-05-10"}
        status, _, html = self.request("/messages", draft)
        self.assertEqual(status, 200, html)
        self.assertIn("가상과거동의님 2027-05-10 생일을 축하합니다.", html)
        approval = {**draft, "stage": "archive", "review_id": self.hidden(html, "review_id"),
                    "review_token": self.hidden(html, "review_token")}
        with self.connection() as conn:
            conn.execute("UPDATE household SET sms_ok=0 WHERE id=?", (prior,))
        _, newcomer = self.person("가상신규동의", day=11)
        self.assertEqual(self.request("/messages", approval)[0], 409)
        compose = self.get(path, "가상신규동의 선택")
        self.assertIn(f'value="{newcomer}:2027-05-11"', compose)
        self.assertIn("수신 동의 없음", compose)
        self.assertNotIn("가상과거동의 선택", compose)
        fresh = {**draft, "household_ids": f"{newcomer}:2027-05-11"}
        status, _, html = self.request("/messages", fresh)
        self.assertEqual(status, 200)
        self.submit("/messages", {
            **fresh, "stage": "archive", "review_id": self.hidden(html, "review_id"),
            "review_token": self.hidden(html, "review_token"),
        }, "message-archived")
        with self.connection() as conn:
            (archive, recipients), = svc.sms_outbox(conn)
            self.assertEqual((archive["status"], recipients[0]["name"]), (svc.SMS_ARCHIVED, "가상신규동의"))
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_presets_edit_safely_and_keep_scope_after_template_deletion(self):
        _, member = self.person("가상수정대상")
        template = self.template()
        fields = {"name": "가상 범위", "start": "05-01", "end": "05-31", "template_id": template}
        self.submit(PRESETS, fields, "birthday-preset-saved")
        with self.connection() as conn:
            preset = conn.execute("SELECT id FROM birthday_greeting_preset").fetchone()["id"]
        path = f"{PRESETS}/{preset}"
        html = self.get(path, "반복 인사 조건 수정")
        edited = {**fields, "name": "가상 수정 범위", "review_token": self.hidden(html, "review_token")}
        self.submit(path, edited, "birthday-preset-saved")
        self.assertEqual(self.request(path, {**edited, "name": "가상 오래된 수정"})[0], 409)
        self.assertEqual(self.request(path, {**edited, "review_token": "가" * 64})[0], 409)
        viewer = self.as_user("viewer")
        self.assertEqual(self.request(PRESETS, headers=viewer)[0], 403)
        self.assertEqual(self.request("/messages?birthday_preset=" + str(preset), headers=viewer)[0], 403)
        with self.connection() as conn:
            conn.execute("DELETE FROM sms_template WHERE id=?", (template,))
            row = conn.execute("SELECT name, template_id FROM birthday_greeting_preset WHERE id=?", (preset,)).fetchone()
            self.assertEqual(tuple(row), ("가상 수정 범위", None))
        html = self.get(f"/messages?birthday_preset={preset}&year=2028", "가상수정대상 선택")
        self.assertIn(f'value="{member}"', html)
        self.assertIn('<option value="" selected>직접 작성</option>', html)

    def test_calendar_occurrences_and_schema14_upgrade(self):
        _, lunar = self.person("가상음력", month=4, day=8, calendar="음")
        _, leap = self.person("가상윤년", month=2, day=29)
        with patch.object(calendar_entries, "lunar_day", side_effect=lambda day: (
            calendar_entries.LunarDay(4, 8, False, "") if day == date(2026, 5, 15) else None
        )):
            html = self.get("/birthdays?basis=calendar&year=2026&start=05-15&end=05-15", "가상음력 선택")
            self.assertIn(f'value="{lunar}:2026-05-15"', html)
        missing = self.get("/birthdays?basis=calendar&year=2026&start=02-29&end=02-29", "검색 결과 · 0명")
        self.assertNotIn("가상윤년 선택", missing)
        found = self.get("/birthdays?basis=calendar&year=2028&start=02-29&end=02-29", "가상윤년 선택")
        self.assertIn(f'value="{leap}:2028-02-29"', found)
        with self.connection() as conn:
            conn.execute("DROP TABLE birthday_greeting_preset")
            conn.execute("PRAGMA user_version=14")
            self.assertEqual(maintenance.validate_snapshot(conn), 14)
            maintenance.migrate_snapshot(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.get(PRESETS, "저장된 조건이 없습니다.")

    def test_winter_preset_uses_the_running_season_when_opened_in_january(self):
        self.person("가상연말", month=12, day=30)
        self.person("가상연초", month=1, day=5)
        self.submit(PRESETS, {
            "name": "가상 겨울 인사", "start": "12-20", "end": "01-10", "basis": "recorded",
        }, "birthday-preset-saved")
        with self.connection() as conn:
            preset = conn.execute("SELECT id FROM birthday_greeting_preset").fetchone()["id"]
        with patch.object(db, "today", return_value=date(2027, 1, 5)):
            html = self.get(f"/messages?birthday_preset={preset}", "기준 연도 2026")
        self.assertIn("2026-12-30", html)
        self.assertIn("2027-01-05", html)
        self.assertLess(html.index("가상연말 선택"), html.index("가상연초 선택"))
