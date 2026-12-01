"""Birthday drafts may explicitly use a verified household representative mobile."""

from contextlib import closing
from datetime import date
from html import unescape
import json
import re
from unittest.mock import patch
from urllib.parse import urlencode

from test_web import WebFixture, db, svc
from kumgang.domains import messaging


OPTION = messaging.BIRTHDAY_HOUSEHOLD_MOBILE


class BirthdayHouseholdMobileHTTP(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(db, "today", return_value=date(2027, 5, 5)))

    def family(self, conn, household, name, day, *, mobile=""):
        return svc.save_member(conn, household, name=name, relation="가족", mobile=mobile, calendar="양",
                                birth_y=1990, birth_m=5, birth_d=day)

    def test_opt_in_uses_only_verified_blank_family_numbers_and_deduplicates(self):
        with closing(db.connect(self.db_path)) as conn:
            household = svc.create_household(conn, "가상 대표가족", mobile="010 0000 8031", sms_ok=True)
            first = self.family(conn, household, "가상 첫 생일", 5)
            second = self.family(conn, household, "가상 둘째 생일", 6)
            malformed = self.family(conn, household, "가상 잘못된 번호", 7, mobile="010-12x")
            shared = svc.create_household(conn, "가상 번호 중복", mobile="01000008032", sms_ok=True)
            shadow = self.family(conn, shared, "가상 번호 중복 가족", 5)
            direct = self.family(conn, household, "가상 직접 수신", 8, mobile="010-0000-8032")
            head_household = svc.create_household(conn, "가상 대주", mobile="010-0000-8033", sms_ok=True)
            head = svc.get_household(conn, head_household)["head_member_id"]
            svc.save_member(conn, head_household, head, mobile="", calendar="양", birth_y=1985, birth_m=5, birth_d=5)
            no_consent = svc.create_household(conn, "가상 미동의", mobile="010-0000-8034")
            declined = self.family(conn, no_consent, "가상 미동의 가족", 5)
            unverified = svc.create_household(conn, "가상 미검토", mobile="010-0000-8035", sms_ok=True)
            flagged = self.family(conn, unverified, "가상 미검토 가족", 5)
            conn.execute("UPDATE household SET flags_review = 1 WHERE id = ?", (unverified,))
            invalid = svc.create_household(conn, "가상 도시 전화", mobile="02-000-8036", sms_ok=True)
            blank = self.family(conn, invalid, "가상 대표번호 미충족", 5)

            default = {person.key: person for person in messaging.audience_for(conn, "birthday", 5).recipients}
            self.assertIn("휴대전화 없음", default[first].exclusions)
            self.assertEqual((default[head].number, default[head].exclusions), ("010-0000-8033", ()))
            self.assertFalse(default[head].via_household_mobile)
            enabled = messaging.audience_for(conn, "birthday", 5, birthday_household_mobile=True)
            people = {person.key: person for person in enabled.recipients}
            self.assertEqual((people[first].number, people[first].exclusions), ("010-0000-8031", ()))
            self.assertTrue(people[first].via_household_mobile)
            self.assertEqual(people[head], default[head])
            self.assertEqual(people[malformed], default[malformed])
            self.assertIn("수신 동의 없음", people[declined].exclusions)
            self.assertIn("수신 동의 확인 필요", people[flagged].exclusions)
            self.assertIn("휴대전화 없음", people[blank].exclusions)
            duplicate = "같은 번호의 수신자가 이미 선택 대상에 있습니다."
            self.assertEqual(people[second].exclusions, (duplicate,))
            self.assertEqual(people[shadow].exclusions, (duplicate,))
            self.assertEqual(people[direct], default[direct])

        url = "/messages?source=birthday&month=5"
        default_page = self.get(url, "휴대전화 없는 가족에 축원 휴대전화 사용")
        self.assertNotIn("가상 첫 생일 선택", default_page)
        with patch.object(messaging, "BATCH_SIZE", 1):
            index = next(i for i, person in enumerate(enabled.recipients, 1) if person.key == shadow)
            batch = self.get(url + f"&{OPTION}=1&batch={index}", "가상 번호 중복 가족")
            self.assertIn(duplicate, batch)
            self.assertIn(f"{OPTION}=1", batch)
            self.assertNotIn("가상 번호 중복 가족 선택", batch)
        nonbirthday = self.get(f"/messages?source=household&household={household}&{OPTION}=1", "가상 대표가족 선택")
        self.assertNotIn("축원 휴대전화 대체", nonbirthday)

    def test_review_recomputes_snapshot_and_archive_marks_replacement(self):
        with closing(db.connect(self.db_path)) as conn:
            household = svc.create_household(conn, "가상 검토 대주", mobile="010-0000-8040", sms_ok=True)
            member = self.family(conn, household, "가상 검토 생일", 5)
        scope = {"source": "birthday", "month": "5", "start_on": "2027-05-05", "end_on": "2027-05-05"}
        url = "/messages?" + urlencode(scope)
        page = self.get(url, "휴대전화 없는 가족에 축원 휴대전화 사용")
        option_link = re.search(r'href="([^"]+)"[^>]*>휴대전화 없는 가족에 축원 휴대전화 사용</a>', page)[1]
        self.assertIn("start_on=2027-05-05", option_link)
        self.assertIn("end_on=2027-05-05", option_link)
        self.get(unescape(option_link), "가상 검토 생일 선택")
        fields = {**scope, OPTION: "1", "household_ids": [f"{member}:2027-05-05"],
                  "callback": "010-0000-8041", "body": "가상 {이름} {날짜}", "stage": "review"}
        archive, preview = self.review(fields)
        self.assertIn('name="birthday_household_mobile" value="1"', preview)
        self.assertIn("축원 휴대전화 대체", preview)
        self.assertIn("가상 가상 검토 생일 2027-05-05", preview)
        self.assertEqual(self.request("/messages", {**archive, OPTION: "0"})[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            svc.update_household(conn, household, mobile="010 0000 8042", sms_ok=True)
        self.assertEqual(self.request("/messages", archive)[0], 409)
        archive, new_preview = self.review(fields)
        self.assertIn("010-0000-8042", new_preview)
        with closing(db.connect(self.db_path)) as conn:
            svc.update_household(conn, household, sms_ok=False)
        self.assertEqual(self.request("/messages", archive)[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sms_outbox").fetchone()[0], 0)
            svc.update_household(conn, household, sms_ok=True)
        archive, _ = self.review(fields)
        location = self.submit("/messages", archive, "message-archived")
        history = self.get(location, "축원 휴대전화 대체")
        self.assertIn("보관(미발송)", history)
        with closing(db.connect(self.db_path)) as conn:
            row, = conn.execute("SELECT id, recipients_json FROM sms_outbox")
            recipient, = json.loads(row["recipients_json"])
            context = messaging.archive_context(conn, row["id"])
            self.assertTrue(json.loads(context["scope_json"])[OPTION])
            self.assertEqual((recipient["number"], recipient["via_household_mobile"]), ("010-0000-8042", True))
            audit = conn.execute("SELECT detail_json FROM audit_log WHERE entity = 'sms_outbox'").fetchone()
            self.assertEqual(json.loads(audit[0])["related"]["household_mobile_count"], 1)
        reuse = f'/messages?reuse={row["id"]}'
        self.assertNotIn("가상 검토 생일 선택", self.get(reuse, "휴대전화 없는 가족에 축원 휴대전화 사용"))
        opt_again = self.get(reuse + f"&{OPTION}=1", "가상 검토 생일 선택")
        self.assertIn(f'value="{member}:2027-05-05" type="checkbox" checked', opt_again)

    def review(self, fields):
        status, _, body = self.request("/messages", fields)
        self.assertEqual(status, 200, body)
        self.assertIn("수신자 검토", body)
        tokens = {name: re.search(rf'name="{name}" value="([0-9a-f]+)"', body)[1]
                  for name in ("review_id", "review_token")}
        return {**fields, **tokens, "stage": "archive"}, body
