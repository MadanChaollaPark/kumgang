"""K25 문자 준비, 수신자 검토와 로컬 보관을 HTTP 진입점에서 확인한다."""

from base64 import b64encode
from contextlib import closing
from datetime import date
from html import unescape
import json
import re
import struct
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
import zlib

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc
from kumgang import maintenance
from kumgang.domains import messaging


class MessagingHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def make_household(self, name, mobile="010-0000-7201", consent=True, kind="신도"):
        with self.connection() as conn:
            household = svc.create_household(conn, name, mobile=mobile, sms_ok=consent, kind=kind)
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

    def test_k25_list_handoffs_load_birthday_modum_event_audiences(self):
        birthday, birthday_member = self.make_household("가상생일수신")
        modum, _ = self.make_household("가상모듬수신")
        event_household, event_member = self.make_household("가상행사수신")
        event = self.make_event()
        self.register(event, event_household, event_member)
        self.register(event, event_household, event_member)
        with self.connection() as conn:
            svc.save_member(conn, birthday, birthday_member, birth_y=1980, birth_m=3, birth_d=5)
            svc.save_member(conn, event_household, event_member, birth_y=1980, birth_m=4, birth_d=5)
            group = conn.execute("INSERT INTO modum (name) VALUES ('가상 문자 모듬')").lastrowid
            svc.set_modum_members(conn, group, [modum], "add")
        for origin, action, target, heading, recipient_id, recipient_name in (
            ("/birthdays?start=03-01&end=03-31", "이 달 생일자 문자 준비", "/messages?source=birthday&month=3&start=03-01&end=03-31",
             "생일 · 생일관리 검색 결과", birthday_member, "가상생일수신"),
            (f"/modum?modum={group}", "이 모듬 문자 준비", f"/messages?source=modum&modum={group}",
             "모듬 · 가상 문자 모듬", modum, "가상모듬수신"),
            ("/events?year=2026", "행사 문자 준비", f"/messages?source=event&event={event}",
             "행사 · 2026년 가상 연꽃 법회", event_household, "가상행사수신"),
        ):
            with self.subTest(origin=origin):
                html = self.get(origin, action)
                links = re.findall(r'<a\b[^>]*?\bhref="([^"]+)"[^>]*>' + re.escape(action) + r"</a>", html)
                self.assertIn(target, map(unescape, links))
                compose = FormHTML(self.get(target, heading))
                recipients = [control for control in compose.controls if control.get("name") == "household_ids"]
                choice, = recipients
                self.assertEqual(choice["value"], str(recipient_id))
                self.assertIn("checked", choice)
                self.assertEqual(compose.labels[choice["id"]], [f"{recipient_name} 선택"])
                self.assertIn("수신자와 본문 검토", compose.elements["button"])
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])

    def test_k25_birthday_handoff_keeps_reviewed_filters(self):
        fixtures = (
            ("가상양력신도", "신도", "양", 5, 5, 46),
            ("가상음력비신도", "비신도", "음", 5, 25, 46),
            ("가상양력비신도", "비신도", "양", 5, 5, 46),
            ("가상양력범위밖", "신도", "양", 5, 25, 46),
            ("가상양력나이밖", "신도", "양", 5, 5, 30),
            ("가상다음달생일", "신도", "양", 6, 4, 46),
        )
        member_ids = {}
        for name, kind, calendar, month, day, age in fixtures:
            household, member = self.make_household(name, kind=kind)
            member_ids[name] = member
            with self.connection() as conn:
                svc.save_member(conn, household, member, calendar=calendar, birth_y=db.today().year - age + 1,
                                birth_m=month, birth_d=day)
        filters = {"start": "05-01", "end": "05-07", "min_age": "45", "max_age": "50", "kind": "신도"}
        source = {"source": "birthday", "month": 5}
        url = "/messages?" + urlencode({**source, **filters})
        origin = self.get("/birthdays?" + urlencode(filters), "검색 결과 · 1명")
        self.assertIn(url, unescape(origin))
        included = "가상양력신도"
        next_month = "가상다음달생일"
        expected_ids = [str(member_ids[included])]
        compose = FormHTML(self.get(url, "생일관리 검색 결과"))
        self.assertEqual([field["value"] for field in compose.controls if field.get("name") == "household_ids"],
                         expected_ids)
        for name in member_ids.keys() - {included}:
            self.assertNotIn(name, compose.elements["cell"])
        monthly = self.get("/messages?" + urlencode(source), "생일 · 5월")
        self.assertIn("가상음력비신도 선택", monthly)
        self.assertNotIn(next_month, monthly)
        spanning = self.get("/messages?" + urlencode({**source, **filters, "end": "06-05"}), "생일관리 검색 결과")
        self.assertIn(next_month, spanning)
        self.assertIn(f"{db.today().year}-06-04", spanning)

        payload, review = self.review(**source, **filters, household_ids=expected_ids)
        self.assertIn("양력 시작 월일 05-01 · 양력 끝 월일 05-07 · 최소 나이 45 · 최대 나이 50 · 신도 구분 신도",
                      review)
        for key, value in filters.items():
            self.assertIn(f'name="{key}" value="{value}"', review)
        status, _, edit = self.request("/messages", {**payload, "stage": "edit"})
        self.assertEqual(status, 200)
        recipient, = [field for field in FormHTML(edit).controls if field.get("name") == "household_ids"]
        self.assertEqual(recipient["value"], expected_ids[0])
        self.assertIn("checked", recipient)
        self.assertEqual(self.request("/messages", {**payload, "end": "05-08"})[0], 409)
        self.assertEqual(self.request("/messages", {**payload, "end": "invalid"})[0], 409)
        self.submit("/messages", payload, "message-archived")
        _, recipients = self.one_archive()
        self.assertEqual([person["name"] for person in recipients], [included])

    def test_general_search_handoff_binds_current_filters_and_uses_post(self):
        included, _ = self.make_household("가상선택목록")
        self.make_household("가상선택외부", kind="비신도")
        self.make_household("가상기타")
        filters = {"q": "가상선택", "field": "성명", "kind": "신도", "partial": "1"}
        origin = "/chukwon?" + urlencode(filters)
        html = self.get(origin, "검색 결과 문자 준비")
        self.assertIn('action="/messages" method="post"', html)
        self.assertNotIn("/messages?source=search", html)
        scope = {"source": "search", "search": "1", **filters}
        status, _, html = self.request("/messages", {**scope, "stage": "handoff"})
        self.assertEqual(status, 200)
        self.assertIn("전체신도검색 · 검색 결과", html)
        self.assertIn("가상선택목록 선택", html)
        self.assertNotIn("가상선택외부 선택", html)
        self.assertNotIn("가상기타 선택", html)
        payload, _ = self.review(**scope, household_ids=[included])
        self.assertEqual(self.request("/messages", {**payload, "q": "선택목록"})[0], 409)
        self.submit("/messages", payload, "message-archived")
        row, records = self.one_archive()
        self.assertEqual([record["name"] for record in records], ["가상선택목록"])
        reuse = self.get(f'/messages?reuse={row["id"]}', "검색어 가상선택")
        self.assertNotIn("가상선택외부 선택", reuse)
        status, _, html = self.request(origin, headers=self.as_user("viewer"))
        self.assertEqual(status, 200)
        self.assertNotIn("검색 결과 문자 준비", html)

    def test_calendar_birthday_handoff_binds_occurrence_dates(self):
        household, member = self.make_household("가상달력생일")
        outside, other_member = self.make_household("가상달력제외")
        with self.connection() as conn:
            svc.save_member(conn, household, member, birth_y=1980, birth_m=1, birth_d=1)
            svc.save_member(conn, outside, other_member, birth_y=1980, birth_m=1, birth_d=2)
        scope = {"source": "birthday", "start_on": "2026-01-01", "end_on": "2026-01-01"}
        html = self.get("/messages?" + urlencode(scope), "생일 · 달력 목록")
        self.assertIn(f'value="{member}:2026-01-01"', html)
        self.assertNotIn("가상달력제외 선택", html)
        long_scope = {**scope, "end_on": "2027-01-01"}
        html = self.get("/messages?" + urlencode(long_scope), "가상달력생일 선택")
        self.assertIn(f'value="{member}:2026-01-01"', html)
        self.assertIn(f'value="{member}:2027-01-01"', html)
        payload, html = self.review(**long_scope, household_ids=[f"{member}:2027-01-01"], body="{날짜}")
        self.assertIn("달력 종료일 2027-01-01", html)
        self.assertIn(">2027-01-01</td>", html)
        self.assertEqual(self.request("/messages", {**payload, "end_on": "2026-12-31"})[0], 409)
        self.assertEqual(self.request("/messages", {**payload, "end_on": ""})[0], 409)
        self.submit("/messages", payload, "message-archived")
        _, records = self.one_archive()
        self.assertEqual([(row["name"], row["date"]) for row in records], [("가상달력생일", "2027-01-01")])

    def test_calendar_expiry_handoff_uses_dates_and_skips_active_renewals(self):
        event = self.make_event()
        household, member = self.make_household("가상달력만료")
        other, other_member = self.make_household("가상달력연장")
        registration = self.register(event, household, member)
        renewed = self.register(event, other, other_member)
        successor = self.register(event, other, other_member)
        with self.connection() as conn:
            conn.execute("UPDATE registration SET term_end = ?, renewed_from_id = ? WHERE id = ?",
                         ("2026-11-30", renewed, successor))
        scope = {"source": "expiry", "start_on": "2026-11-22", "end_on": "2026-11-22"}
        with patch.object(db, "today", return_value=date(2026, 12, 1)):
            html = self.get("/messages?" + urlencode(scope), "기간 만료 · 2026-11-22 ~ 2026-11-22")
            self.assertIn("가상달력만료 선택", html)
            self.assertNotIn("가상달력연장 선택", html)
            payload, _ = self.review(**scope, household_ids=[registration], body="{날짜}")
            self.assertEqual(self.request("/messages", {**payload, "start_on": "2026-11-21"})[0], 409)
            self.submit("/messages", payload, "message-archived")
        _, records = self.one_archive()
        self.assertEqual([(row["name"], row["date"]) for row in records], [("가상달력만료", "2026-11-22")])

    def test_k25_stale_archive_confirmation_rejected_after_recipient_change(self):
        event = self.make_event()
        household, member = self.make_household("가상번호정정")
        self.register(event, household, member)
        draft = {"source": "event", "event": event, "household_ids": [household], "body": "가상 검토 본문"}
        payload, reviewed = self.review(**draft)
        self.assertIn("010-0000-7201", reviewed)
        self.submit(f"/chukwon/{household}", {
            "kind": "신도", "mobile": "010-0000-7299", "sms_ok": "1",
        }, "household-saved")
        status, _, html = self.request("/messages", payload)
        self.assertEqual(status, 409)
        self.assertIn("다시 검토해 주세요", html)
        self.assertIn("010-0000-7299", html)
        self.assertIn(draft["body"], html)
        self.assertNotIn("010-0000-7201", html)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])
            self.assertIsNone(conn.execute("SELECT 1 FROM audit_log WHERE action = 'messaging.compose'").fetchone())
        fresh, _ = self.review(**draft)
        self.submit("/messages", fresh, "message-archived")
        _, people = self.one_archive()
        self.assertEqual([person["number"] for person in people], ["010-0000-7299"])

    def test_k25_removed_member_excluded_from_audience(self):
        household, head = self.make_household("가상유지대주")
        removed_household, _ = self.make_household("가상삭제축원")
        with self.connection() as conn:
            svc.save_member(conn, household, head, birth_y=1980, birth_m=3, birth_d=5)
            removed_member = svc.save_member(
                conn, household, name="가상삭제가족", relation="자녀", birth_y=2000, birth_m=3, birth_d=6,
                mobile="010-0000-7234",
            )
            group = conn.execute("INSERT INTO modum (name) VALUES ('가상 삭제 모듬')").lastrowid
            svc.set_modum_members(conn, group, [household, removed_household], "add")
        birthday, reviewed = self.review(source="birthday", month=3, household_ids=[head, removed_member])
        modum, group_reviewed = self.review(source="modum", modum=group, household_ids=[household, removed_household])
        self.assertIn("가상삭제가족", reviewed)
        self.assertIn("가상삭제축원", group_reviewed)
        self.submit(f"/chukwon/{household}/member/{removed_member}/delete", {}, "member-deleted")
        self.submit(f"/chukwon/{removed_household}/delete", {}, "household-deleted")
        for archived, path, removed in (
            (birthday, "/messages?source=birthday&month=3", "가상삭제가족"),
            (modum, f"/messages?source=modum&modum={group}", "가상삭제축원"),
        ):
            with self.subTest(path=path):
                self.assertNotIn(removed, self.get(path, "가상유지대주 선택"))
                status, _, html = self.request("/messages", archived)
                self.assertEqual(status, 409)
                self.assertIn("다시 검토해 주세요", html)
                self.assertNotIn(removed, html)
                self.assertEqual(self.request("/messages", {**archived, "stage": "review"})[0], 422)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])
            self.assertIsNone(conn.execute("SELECT 1 FROM audit_log WHERE action = 'messaging.compose'").fetchone())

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

    @staticmethod
    def png(red):
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data)))
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes((0, red, 0, 0)))) + chunk(b"IEND", b""))

    def image_review(self, draft, image, filename="가상연꽃.png"):
        boundary = "kumgang-test-local-mms"
        parts = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            for key, value in draft.items()
        )
        parts += (f'--{boundary}\r\nContent-Disposition: form-data; name="image_file"; filename="{filename}"\r\n'
                  f'Content-Type: image/png\r\n\r\n').encode() + image + f'\r\n--{boundary}--\r\n'.encode()
        status, headers, body = self.request_bytes(
            "/messages", parts, {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        return status, headers, body.decode()

    def test_mms_image_review_archive_download_and_tamper_protection(self):
        household, _ = self.make_household("가상이미지수신")
        path = f"/messages?household={household}"
        self.assertIn('enctype="multipart/form-data"', self.get(path, "MMS 이미지"))
        draft = {"stage": "review", "household": household, "household_ids": household,
                 "callback": "010-0000-7200", "body": "안내"}
        png = self.png(150)
        status, headers, html = self.image_review(draft, png)
        self.assertEqual(status, 200, html)
        self.assertIn("MMS · 4바이트", html)
        self.assertIn("가상연꽃.png", html)
        self.assertIn("MMS 이미지 미리보기", html)
        self.assertIn("img-src 'self' data:", headers["Content-Security-Policy"])
        encoded = b64encode(png).decode("ascii")
        self.assertIn(f'src="data:image/png;base64,{encoded}"', html)
        details = {
            name: unescape(re.search(rf'name="{name}" value="([^"]*)"', html)[1])
            for name in ("image_name", "image_payload", "review_id", "review_token")
        }
        payload = {**draft, **details, "stage": "archive"}
        wrong_image = b64encode(self.png(225)).decode("ascii")
        self.assertEqual(self.request("/messages", {**payload, "image_payload": wrong_image})[0], 409)
        self.assertEqual(self.request("/messages", {**payload, "image_payload": ""})[0], 409)
        self.assertEqual(self.request("/messages", {**payload, "image_name": "다른파일.png"})[0], 409)
        status, _, html = self.request("/messages", {**payload, "stage": "edit"})
        self.assertEqual(status, 200)
        self.assertIn("가상연꽃.png 첨부 해제", html)
        status, _, html = self.request("/messages", {**payload, "stage": "review", "remove_image": "1"})
        self.assertEqual(status, 200)
        self.assertIn("SMS · 4바이트", html)
        self.assertNotIn("MMS 이미지 미리보기", html)
        location = self.submit("/messages", payload, "message-archived")
        self.assertEqual(self.request("/messages", payload)[0], 200)
        html = self.get(location, "가상연꽃.png 저장")
        row, _ = self.one_archive()
        self.assertEqual((row["kind"], row["status"]), ("MMS", svc.SMS_ARCHIVED))
        download = f'/messages/history?entry={row["id"]}&image=download'
        self.assertIn(download, unescape(html))
        status, headers, data = self.request_bytes(download, headers=self.as_user("viewer"))
        self.assertEqual((status, headers["Content-Type"], data), (200, "image/png", png))
        self.assertIn(f'message-{row["id"]}.png', headers["Content-Disposition"])
        self.assertNotEqual(self.request_bytes(download, anonymous=True)[0], 200)
        with self.connection() as conn:
            detail, = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'messaging.compose'").fetchone()
            self.assertNotIn("가상연꽃.png", detail)
            self.assertNotIn(encoded, detail)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_mms_image_rejects_wrong_format_and_oversize(self):
        household, _ = self.make_household("가상첨부제한")
        draft = {"stage": "review", "household": household, "household_ids": household,
                 "callback": "010-0000-7200", "body": "안내"}
        for data, message in ((b"<svg/>", "PNG 또는 JPEG"), (b" " * 524289, "512KB까지")):
            with self.subTest(message=message):
                status, _, html = self.image_review(draft, data)
                self.assertEqual(status, 422)
                self.assertIn(message, html)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])

    def test_reuse_selection_rechecks_phone_consent_and_current_audience(self):
        event = self.make_event()
        people = [self.make_household(name, f"010-0000-721{index}") for index, name in enumerate(
            ("가상유지", "가상동의변경", "가상번호변경", "가상원래제외")
        )]
        for household, member in people:
            self.register(event, household, member)
        payload, _ = self.review(source="event", event=event, household_ids=[person[0] for person in people[:3]])
        self.submit("/messages", payload, "message-archived")
        row, _ = self.one_archive()
        with self.connection() as conn:
            conn.execute("UPDATE household SET sms_ok = 0 WHERE id = ?", (people[1][0],))
            conn.execute("UPDATE household SET mobile = '010-0000-7299' WHERE id = ?", (people[2][0],))
        added, member = self.make_household("가상신규")
        self.register(event, added, member)
        location = f'/messages?reuse={row["id"]}'
        history = self.get("/messages/history", "이 수신자 선택 다시 사용")
        self.assertIn(location, history)
        compose = FormHTML(self.get(location, "보관 당시의 수신자 중"))
        controls = [control for control in compose.controls if control.get("name") == "household_ids"]
        self.assertEqual({control["value"] for control in controls},
                         {str(people[0][0]), str(people[2][0]), str(people[3][0]), str(added)})
        self.assertEqual([control["value"] for control in controls if "checked" in control],
                         [str(people[0][0])])
        self.assertEqual(self.request(location, headers=self.as_user("viewer"))[0], 403)
        viewer_history = self.request("/messages/history", headers=self.as_user("viewer"))[2]
        self.assertNotIn(location, viewer_history)

    def test_version_seven_archive_is_still_readable_after_migration(self):
        with self.connection() as conn:
            conn.execute("DROP TABLE sms_archive_context")
            conn.execute("PRAGMA user_version = 7")
            entry = conn.execute("""
                INSERT INTO sms_outbox (created_at, recipients_json, body, kind)
                VALUES ('2026-11-27T09:00:00', '[]', '가상이전본문', 'SMS')
            """).lastrowid
            self.assertEqual(maintenance.validate_snapshot(conn), 7)
            maintenance.migrate_snapshot(conn)
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertIn("sms_archive_context", db.REQUIRED_TABLES)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        html = self.get(f"/messages/history?entry={entry}", "이전 보관 기록")
        self.assertNotIn("이 수신자 선택 다시 사용", html)
        self.assertEqual(self.request(f"/messages?reuse={entry}")[0], 404)

    def test_archive_requires_current_review_token_and_is_audited(self):
        event = self.make_event()
        hid, mid = self.make_household("가상검토")
        second, second_member = self.make_household("가상추가 검토", "010-0000-7202")
        self.register(event, hid, mid)
        self.register(event, second, second_member)
        draft = {"source": "event", "event": event, "household_ids": [hid], "body": "가상 검토 본문"}
        payload, _ = self.review(**draft)
        for changes, headers, expected in (
            ({"review_token": ""}, None, 422), ({"body": "다른 본문"}, None, 409),
            ({"callback": "010-0000-7203"}, None, 409), ({"household_ids": [hid, second]}, None, 409),
            ({"review_token": "a" * 63 + "가"}, None, 422), ({}, self.as_user("clerk"), 409),
        ):
            status, _, html = self.request("/messages", {**payload, **changes}, headers=headers)
            self.assertEqual(status, expected)
            self.assertIn("다시 검토해 주세요", html)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM audit_log WHERE action = 'messaging.compose'"
            ).fetchone()[0], 0)
        self.submit("/messages", payload, "message-archived")
        status, _, html = self.request("/messages", payload)
        self.assertEqual(status, 200)
        self.assertIn("문자 보관 기록", html)
        row, people = self.one_archive()
        self.assertEqual(people[0]["number"], "010-0000-7201")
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
        self.assertEqual(self.request("/messages", payload)[0], 409)
        self.assertEqual(self.request(f"{path}/delete", {"confirm": "1"}, headers=self.as_user("clerk"))[0], 403)
        self.assertEqual(self.request(f"{path}/delete", {})[0], 422)
        payload, html = self.review(source="event", event=event, household_ids=[household], template_id=tid)
        self.assertIn("가상치환수신님, 가상 연꽃 법회 안내", html)
        location = self.submit("/messages", payload, "message-archived")
        row, people = self.one_archive()
        self.assertEqual(row["template_id"], tid)
        self.assertEqual(people[0]["body"], "가상치환수신님, 가상 연꽃 법회 안내")
        delete_form = self.get(path, "문구 삭제")
        delete_token = re.search(r'name="review_token" value="([0-9a-f]+)"', delete_form)[1]
        self.submit(f"{path}/delete", {"confirm": "1", "review_token": delete_token}, "template-deleted")
        row, _ = self.one_archive()
        self.assertIsNone(row["template_id"])
        html = self.get(location, "가상 법회 알림")
        self.assertIn("가상치환수신님, 가상 연꽃 법회 안내", html)
        with self.connection() as conn:
            actions = {row["action"] for row in conn.execute("SELECT action FROM audit_log")}
        self.assertTrue({"messaging.templates", "messaging.template", "messaging.remove_template"} <= actions)

    def test_k25_stale_template_delete_rejected_after_edit(self):
        self.submit("/messages/templates", {"name": "가상 삭제 확인", "body": "가상 원본"}, "template-saved")
        with self.connection() as conn:
            tid = conn.execute("SELECT id FROM sms_template WHERE name = '가상 삭제 확인'").fetchone()["id"]
        path = f"/messages/templates/{tid}"
        html = self.get(path, "문구 삭제")
        token = re.search(r'name="review_token" value="([0-9a-f]+)"', html)[1]
        status, _, _ = self.request(path, {"name": "가상 삭제 확인", "body": "가상 정정"},
                                    headers=self.as_user("clerk"))
        self.assertEqual(status, 303)
        status, _, html = self.request(f"{path}/delete", {"confirm": "1", "review_token": token})
        self.assertEqual(status, 409)
        self.assertIn("다시 검토해 주세요", html)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT body FROM sms_template WHERE id = ?", (tid,)).fetchone()[0],
                             "가상 정정")
            self.assertIsNone(conn.execute("SELECT 1 FROM audit_log WHERE action = 'messaging.remove_template'").fetchone())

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
