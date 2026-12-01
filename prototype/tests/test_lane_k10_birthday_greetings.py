"""K10 birthday list, letters and recurring greeting verification."""

from contextlib import closing, redirect_stderr
from datetime import date, timedelta
from html import escape, unescape
from io import StringIO
import json
import re
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit

from test_web import BufferedHTTPConnection, WebFixture, auth, db, svc, web
from kumgang import birthday_lists, calendar_entries, maintenance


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

    def test_custom_letter_body_is_literal_scoped_and_read_only(self):
        _, first = self.person("가상본문받는분", day=10)
        _, second = self.person("가상본문다른분", day=11)
        _, outside = self.person("가상칠월사진", month=7)
        scope = {"basis": "calendar", "year": "2027", "start": "05-10", "end": "05-11", "sort": "name"}
        selected = {**scope, "member_ids": [f"{first}:2027-05-10", f"{second}:2027-05-11"]}
        path = "/birthdays/letter"
        standard_url = f"{path}?{urlencode(selected, doseq=True)}"
        marker = "가상편지봄편지 🌸"
        typed = f'\r\n{marker} <script>literal</script>\r\n  둘째 줄 {{이름}} & "인사"'
        printed = escape(typed.replace("\r\n", "\n"))
        viewer = self.as_user("viewer")
        staff = self.as_user("clerk")
        default = self.get(standard_url, "생일을 맞으신 것을 축하드립니다.")
        self.assertIn("축하편지 편집", default)
        self.assertIn('action="/birthdays/letter" method="post"', default)
        self.assertIn(f'name="member_ids" value="{first}:2027-05-10"', default)
        viewer_default = self.request(standard_url, headers=viewer)[2]
        self.assertIn("생일을 맞으신 것을 축하드립니다.", viewer_default)
        self.assertNotIn("축하편지 편집", viewer_default)
        self.assertEqual(self.request(path, {**selected, "letter_body": typed}, viewer)[0], 403)
        staff_preview = self.request(standard_url, headers=staff)[2]
        submitted = {**selected, "letter_body": typed, "letter_review": self.hidden(staff_preview, "letter_review")}

        with self.connection() as conn:
            conn.execute("UPDATE session SET last_seen = ? WHERE user_id = ?",
                         ((db.now() - timedelta(minutes=2)).isoformat(), self.user_ids["clerk"]))
            before = list(conn.iterdump())
        logs = StringIO()
        with redirect_stderr(logs), closing(BufferedHTTPConnection(self.server, handler_class=web.Handler)) as client:
            client.request("POST", path, urlencode(submitted, doseq=True).encode(),
                           {"Content-Type": "application/x-www-form-urlencoded", **staff})
            with closing(client.getresponse()) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                self.assertIsNone(response.getheader("Location"))
                body = response.read().decode()
        self.assertEqual(body.count(f'<p class="birthday-letter-body">{printed}</p>'), 2)
        self.assertNotIn("<script>literal</script>", body)
        self.assertNotIn("생일을 맞으신 것을 축하드립니다.", body)
        self.assertNotIn("가상칠월사진", body)
        self.assertIn("가상본문받는분 님", body)
        self.assertIn("2027-05-10", body)
        back = unescape(re.search(r'<a href="([^"]+)"[^>]*data-back-link', body)[1])
        back_url = urlsplit(back)
        self.assertEqual(back_url.path, "/birthdays")
        self.assertEqual(dict(parse_qsl(back_url.query)), scope)
        self.assertIn("POST /birthdays/letter 200", logs.getvalue())
        self.assertNotIn(marker, logs.getvalue())
        self.assertNotIn("letter_body", logs.getvalue())
        with self.connection() as conn:
            self.assertEqual(list(conn.iterdump()), before)
        self.assertNotIn(marker, self.get(back, "생일관리"))
        tampered = {**scope, "member_ids": f"{outside}:2027-07-10", "letter_body": typed}
        status, _, error = self.request(path, tampered, staff)
        self.assertEqual(status, 404)
        self.assertNotIn(marker, error)
        from_query = self.get(standard_url + "&" + urlencode({"letter_body": typed}), "생일을 맞으신 것을 축하드립니다.")
        self.assertNotIn(marker, from_query)

    def test_custom_letter_blank_restores_age_wishes_and_invalid_body_cannot_print(self):
        household, member = self.person("가상연령본문")
        with self.connection() as conn:
            svc.save_member(conn, household, member, birth_y=2015)
        fields = {"member_ids": member, "year": "2027", "start": "05-10", "end": "05-10"}
        path = "/birthdays/letter"
        preview = self.get(f"{path}?{urlencode(fields)}", "축하편지 편집")
        fields["letter_review"] = self.hidden(preview, "letter_review")
        status, _, body = self.request(path, {**fields, "letter_body": " \n\t "})
        self.assertEqual(status, 200)
        self.assertIn("좋아하는 일을 찾아가는 하루하루", body)
        for invalid in ("가" * (birthday_lists.LETTER_BODY_LIMIT + 1), "가상\x00문구"):
            with self.subTest(length=len(invalid)):
                status, _, body = self.request(path, {**fields, "letter_body": invalid})
                self.assertEqual(status, 422)
                self.assertIn("축하편지 편집", body)
                self.assertIn("data-print-button autofocus disabled", body)
                self.assertNotIn('class="birthday-letter-body"', body)

    def test_custom_letter_rejects_a_reused_recipient_id(self):
        home, _ = self.person("가상 기존 가족의 대주")
        other, _ = self.person("가상 다른 가족의 대주")
        with self.connection() as conn:
            recipient = svc.save_member(conn, home, name="가상 기존 수신인", relation="자녀",
                                        birth_y=2010, birth_m=5, birth_d=11)
        path = "/birthdays/letter"
        fields = {"member_ids": recipient, "year": "2027", "start": "05-11", "end": "05-11"}
        target = f"{path}?{urlencode(fields)}"
        preview = self.get(target, "가상 기존 수신인 님")
        old_post = {**fields, "letter_body": "가상 받는 분만 읽는 문구", "letter_review": self.hidden(preview, "letter_review")}
        with self.connection() as conn:
            svc.delete_member(conn, home, recipient)
            replacement = svc.save_member(conn, other, name="가상 새 수신인", relation="자녀",
                                          birth_y=2010, birth_m=5, birth_d=11)
        self.assertEqual(replacement, recipient)
        status, _, rejected = self.request(path, old_post)
        self.assertEqual(status, 409)
        self.assertNotIn(old_post["letter_body"], rejected)
        self.assertNotIn("가상 새 수신인 님", rejected)
        fresh = self.get(target, "가상 새 수신인 님")
        current = {**fields, "letter_body": "가상 새 수신인용 문구", "letter_review": self.hidden(fresh, "letter_review")}
        self.assertEqual(self.request(path, current)[0], 200)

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
