"""기부금영수증, 인쇄 및 종무실 보조 업무를 실제 데이터와 HTTP로 검증한다."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from inspect import getsource
import json
from threading import Barrier
import unittest
from unittest.mock import patch

from test_web import WebFixture, db, svc as services, web


class RoundTwoHTTP(WebFixture):
    def connection(self):
        return closing(db.connect(self.db_path))

    def add_donation(self, amount=120_000):
        with self.connection() as conn:
            account = conn.execute("SELECT id FROM account WHERE name = '시주금' AND level = '목'").fetchone()[0]
            return services.add_ledger(conn, tx_date="2026-04-16", direction="수입", account_id=account,
                                       amount=amount, household_id=1, memo="시제품 확인용 시주", payer_name="김하늘")

    def issue(self, ledger_id, **donor):
        fields = {"household": 1, "year": 2026, "ledger_ids": [ledger_id], **donor}
        if donor.get("donor_confirmed"):
            status, _, body = self.request("/receipts/new", fields)
            self.assertEqual(status, 422)
            from test_round3 import donor_review
            fields["donor_review"] = donor_review(body)
        with patch.object(db, "today", return_value=date(2026, 11, 20)):
            return self.submit("/receipts/new", fields, "receipt-issued")

    def test_round_two_get_routes_and_titles(self):
        event, _, _ = self.intake_data()
        for path, title in (
            ("/receipts", "기부금영수증 발급내역"), ("/receipts/new?household=1&year=2026", "기부금영수증 발급"),
            ("/print", "전체신도 인쇄"), ("/print/chukwon?scope=all", "축원문 미리보기"),
            ("/print/spirit-chukwon?scope=all", "영가축원문 미리보기"),
            (f'/print/lamp?event={event["id"]}', "등표 미리보기"),
            ("/print/wipae?household=1", "위패 미리보기"), ("/print/labels?scope=all", "봉투·라벨 미리보기"),
            ("/birthdays", "생일관리"), ("/modum", "모듬관리"), ("/sms", "문자 보관함"),
            ("/schedule", "일정관리"), ("/schedule/new", "일정추가"),
        ):
            with self.subTest(path=path):
                self.get(path, f"<title>{title} · 연화 사찰 사무실</title>")

    def test_receipt_issue_duplicate_void_edit_and_reissue(self):
        ledger_id = self.add_donation()
        new_url = "/receipts/new?household=1&year=2026"
        option = f'name="ledger_ids" value="{ledger_id}"'
        self.get(new_url, option)
        location = self.issue(ledger_id, donor_name="<기부자>", donor_addr="가상시 연꽃로 88", donor_confirmed=1)
        path = location.split("?")[0]
        receipt = self.get(location, "2026-0001")
        for text in ("일련번호", "합계", "120,000원", "금 일십이만원정", "(직인)", "******-*******",
                     "가상시 연꽃로 1", "000-00-00000", "&lt;기부자&gt;", "2026-04-16", "시주금"):
            self.assertIn(text, receipt)
        self.assertNotIn("<기부자>", receipt)
        self.assertNotIn(option, self.get(new_url, "기부내용선택"))
        status, _, body = self.request("/receipts/new", {"household": 1, "year": 2026, "ledger_ids": [ledger_id]})
        self.assertEqual(status, 422)
        self.assertIn("이미 영수증", body)
        void = self.submit(path.removesuffix("/print") + "/void", {"reason": "<기재 오류>"}, "receipt-voided")
        self.get(void, 'class="void-watermark">취소')
        self.get(void, "&lt;기재 오류&gt;")
        self.get("/receipts?household=1", 'badge ">취소')
        self.get(new_url, option)
        with self.connection() as conn:
            row = services.get_ledger(conn, ledger_id)
            services.update_ledger(conn, ledger_id, **{**dict(row), "tx_date": "2026-04-17", "amount": 90_000})
        second = self.issue(ledger_id)
        self.get(second, "2026-0002")
        self.get(second, "90,000원")
        old = self.get(path, "2026-0001")
        self.assertIn("120,000원", old)
        self.assertIn("2026-04-16", old)
        self.assertNotIn("2026-04-17", old)

    def test_receipt_void_requires_reason_and_post(self):
        self.issue(self.add_donation())
        url = "/receipts/1/void"
        self.assertEqual(self.request(url)[0], 405)
        status, _, body = self.request(url, {"reason": " "})
        self.assertEqual(status, 422)
        self.assertIn("취소 사유", body)
        self.assertNotIn("void-watermark", self.get("/receipts/1/print", "2026-0001"))
        self.submit(url, {"reason": "발급 오류"}, "receipt-voided")
        self.assertEqual(self.request(url, {"reason": "두 번째 요청"})[0], 422)
        self.get("/receipts/1/print", "발급 오류")

    def test_receipt_concurrent_issue_produces_one_active_receipt(self):
        ledger_id = self.add_donation()
        ready = Barrier(2, timeout=5)

        def issue():
            ready.wait()
            return self.request("/receipts/new", {"household": 1, "year": 2026, "ledger_ids": ledger_id})[0]

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(issue) for _ in range(2)]
            self.assertEqual(sorted(future.result() for future in futures), [303, 422])
        with self.connection() as conn:
            self.assertEqual(len(services.receipts(conn)), 1)

    def test_receipt_links_from_household(self):
        body = self.get("/chukwon/1", "/receipts/new?household=1")
        self.assertIn("/receipts?household=1", body)
        self.assertIn("기부금발급내역", body)

    def test_receipt_default_respects_unknown_donor_address(self):
        with self.connection() as conn:
            services.update_household(conn, 1, road_addr="가상시 보호로 123", addr_unknown=True)
        body = self.get(self.issue(self.add_donation()), "주소불명")
        self.assertNotIn("가상시 보호로 123", body)

    def test_chukwon_contains_head_family_address_and_birth_year_in_order(self):
        body = self.get("/print/chukwon?scope=all", "대주 김하늘")
        self.assertIn("배우자 박하람", body)
        self.assertIn("가상시 연꽃로 12 샘물동 1호", body)
        self.assertLess(body.index("대주 김하늘"), body.index("배우자 박하람"))
        self.assertRegex(body, r"박하람 · \d{4}년 [가-힣]{2}")

    def test_spirit_chukwon_includes_bokwi_and_spirits(self):
        body = self.get("/print/spirit-chukwon?household=1", "복위 김하늘")
        self.assertIn("김해송", body)
        self.assertNotIn("박달솔", body)

    def test_lamp_includes_event_slot_and_actual_participant(self):
        event, _, _ = self.intake_data()
        with self.connection() as conn:
            registrations = services.registrations(conn, event_id=event["id"])
            participant = services.participants(conn, registrations[0]["id"])[0]["name"]
        body = self.get(f'/print/lamp?event={event["id"]}', event["name"])
        self.assertEqual(body.count("lamp-card"), len(registrations))
        self.assertIn(registrations[0]["location_label"], body)
        self.assertIn(participant, body)
        self.assertNotIn("연꽃마당 연등", body)
        css = self.get("/static/app.css", "EV-126")
        self.assertRegex(css, r"\.lamp-card \{ width: var\(--lamp-width, 74mm\); min-height: var\(--lamp-height, 210mm\);")

    def test_wipae_filters_registered_spirits_by_event(self):
        body = self.get("/print/wipae?household=1", "故 김해송 영가")
        self.assertIn("복위 김하늘", body)
        self.get("/static/app.css", "writing-mode: vertical-rl")
        with self.connection() as conn:
            event = services.events(conn, 2026, "영가행사")[0]
            registrations = services.registrations(conn, event_id=event["id"])
            names = {services.participants(conn, row["id"])[0]["name"] for row in registrations}
        event_preview = self.get(f'/print/wipae?event={event["id"]}', "위패 미리보기")
        self.assertEqual(event_preview.count("tablet-card"), len(names))
        for name in names:
            self.assertIn(f"故 {name} 영가", event_preview)

    def test_labels_exclude_flagged_and_missing_address(self):
        with self.connection() as conn:
            services.create_household(conn, "누락주소 가상인")
            services.create_household(conn, "주소불명 가상인", road_addr="가상 주소 77", addr_unknown=True)
            services.create_household(conn, "상세주소만 가상인", addr_detail="가상 101호")
        body = self.get("/print/labels?scope=all", "가상시 연꽃로 12")
        self.assertNotIn("누락주소 가상인", body)
        self.assertNotIn("주소불명 가상인", body)
        self.assertNotIn("상세주소만 가상인", body)
        for household_id in (11, 22):
            with self.connection() as conn:
                unknown = services.get_household(conn, household_id)["head_name"]
            self.assertNotIn(unknown, body)
        self.assertEqual(body.count("address-label"), 23)
        self.get("/static/app.css", "grid-template-rows: repeat(8, 34mm)")

    def test_print_hub_filters_selected_numbers_and_groups(self):
        status, headers, _ = self.request("/print?scope=selected&kind=chukwon&numbers=000001")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/print/chukwon?scope=selected&numbers=000001")
        body = self.get(headers["Location"], "김하늘")
        self.assertNotIn("박서연", body)
        self.assertEqual(self.request("/print/chukwon?scope=selected")[0], 422)
        body = self.get("/print/chukwon?scope=modum&modum=2", "박서연")
        self.assertNotIn("김하늘", body)
        self.assertEqual(self.request("/print/chukwon?scope=event")[0], 422)

    def test_print_returns_to_hub_with_selected_households_and_format(self):
        preview = self.get("/print/labels?scope=selected&household_ids=1&household_ids=4", "봉투·라벨 미리보기")
        back = "/print?scope=selected&format=labels&numbers=000001%2C+000004"
        self.assertIn(f'href="{web.h(back)}"', preview)
        hub = self.get(back, 'value="000001, 000004"')
        self.assertIn('<option value="selected" selected>', hub)
        self.assertIn('<option value="labels" selected>', hub)
        individual = self.get("/print/wipae?household=1", "위패 미리보기")
        self.assertIn('href="/chukwon/1" class="button secondary" data-back-link', individual)

    def test_birthdays_solar_month_age_and_kind_filters(self):
        with self.connection() as conn:
            head = services.get_household(conn, 1)["head_member_id"]
            services.save_member(conn, 1, head, birth_y=1980, birth_m=11, birth_d=20)
        with patch.object(db, "today", return_value=date(2026, 11, 20)):
            period = "/birthdays?start=11-01&end=11-30"
            self.get(period, "김하늘")
            self.get(period, "박서연")
            body = self.get(period + "&min_age=47&max_age=47&kind=%EC%8B%A0%EB%8F%84", "김하늘")
            self.assertIn("<td>47</td>", body)
            self.assertNotIn("박서연", body)
            self.assertNotIn("김하늘", self.get(period + "&max_age=46", "생일관리"))
            self.assertNotIn("김하늘", self.get("/birthdays?start=12-01&end=12-31", "생일관리"))
        for invalid in ("02-30", "W01-1", "0105"):
            with self.subTest(invalid=invalid):
                status, _, body = self.request(f"/birthdays?start={invalid}")
                self.assertEqual(status, 422)
                self.assertIn("월-일 형식으로 입력해 주세요.", body)

    def test_birthdays_lunar_label_and_selected_letter(self):
        with self.connection() as conn:
            lunar = next(row for row in services.members(conn, 3) if row["calendar"] == "음")
        rendered = self.get("/birthdays", f'{lunar["birth_y"]}.{lunar["birth_m"]}.{lunar["birth_d"]} (음)')
        self.assertIn(lunar["name"], rendered)
        letter = self.get(f'/birthdays/letter?ids={lunar["id"]}', lunar["name"])
        self.assertIn("음력", letter)
        self.assertIn("연화사 합장", letter)
        self.assertNotIn("김하늘", letter)
        self.assertEqual(self.request("/birthdays/letter")[0], 422)

    def test_modum_add_remove_counts_and_idempotence(self):
        base = "/modum"

        def apply(fields):
            status, _, preview = self.request(base, fields)
            self.assertEqual(status, 200)
            self.assertIn("모듬 소속 변경 확인", preview)
            token = preview.split('name="review_token" value="', 1)[1].split('"', 1)[0]
            return self.submit(base, {**fields, "review_token": token}, "modum-changed")

        form = {"group": 1, "household_ids": [2, 3, 3], "action": "add"}
        location = apply(form)
        self.get(location, "2세대의 모듬 소속을 변경했습니다.")
        self.get(location, "11세대")
        self.get(apply(form), "0세대의 모듬 소속을 변경했습니다.")
        form["action"] = "remove"
        location = apply(form)
        self.get(location, "2세대의 모듬 소속을 변경했습니다.")
        with self.connection() as conn:
            self.assertTrue({2, 3}.isdisjoint(services.modum_household_ids(conn, 1)))

    def test_modum_invalid_id_aborts_entire_batch(self):
        with self.connection() as conn:
            before = services.modum_household_ids(conn, 1)
        result, _, _ = self.request("/modum", {"group": 1, "household_ids": [2, 6600], "action": "add"})
        self.assertEqual(result, 404)
        with self.connection() as conn:
            self.assertEqual(services.modum_household_ids(conn, 1), before)

    def test_modum_filtered_list_and_selected_handoffs(self):
        body = self.get("/modum?modum=2", "박서연")
        self.assertNotIn("김하늘", body)
        self.assertIn('formaction="/print/chukwon" formmethod="get"', body)
        self.assertIn('formaction="/print/labels" formmethod="get"', body)
        self.assertIn('formaction="/sms" formmethod="get"', body)
        compose = self.get("/sms?household_ids=4&household_ids=5", "문자 작성")
        self.assertIn('name="household_ids" value="4" type="checkbox" checked', compose)
        self.assertNotIn('name="household_ids" value="5"', compose)

    def test_sms_records_only_individuals_with_phone_and_consent(self):
        with self.connection() as conn:
            no_phone = services.create_household(conn, "가상 무번호", sms_ok=True)
        location = self.submit("/sms", {"body": "<신도 안내>", "household_ids": [1, 4, 8, 8, no_phone]}, "sms-archived")
        body = self.get(location, "2건을 문자 보관함에 기록했습니다.")
        self.assertIn(web.SMS_BANNER, body)
        self.assertIn("보관(미발송)", body)
        self.assertIn("&lt;신도 안내&gt;", body)
        self.assertNotIn("<신도 안내>", body)
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM sms_outbox").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["status"] for row in rows}, {"보관(미발송)"})
        self.assertEqual({json.loads(row["recipients_json"])[0]["number"] for row in rows},
                         {"010-0000-0004", "010-0000-0008"})

    def test_sms_groups_and_empty_selection(self):
        self.assertEqual(self.request("/sms", {"body": "빈 대상", "household_ids": 1})[0], 422)
        location = self.submit("/sms", {"body": "모둠 안내", "modum": 1, "audience": "modum"}, "sms-archived")
        self.get(location, "2건을 문자 보관함에 기록했습니다.")
        with self.connection() as conn:
            rows = services.sms_outbox(conn)
        self.assertEqual({recipients[0]["number"] for _, recipients in rows}, {"010-0000-0004", "010-0000-0016"})

    def test_sms_source_has_no_network_clients(self):
        local_path = (web.Page.sms, services.archive_sms, services.sms_recipients, services.sms_outbox,
                      services.selected_households, services.modum_household_ids)
        code = "\n".join(getsource(function) for function in local_path)
        self.assertNotRegex(code, r"\b(?:urllib|http\.client|smtplib|requests|socket)\b")

    def test_schedule_create_edit_delete_and_show_on_dashboard(self):
        today = date(2026, 11, 20)
        fields = {"date": today.isoformat(), "start_time": "11:36", "category": "법회",
                  "title": "<가상 법회>", "content": "<공양간>"}
        with patch.object(db, "today", return_value=today):
            location = self.submit("/schedule/new", fields, "schedule-saved")
            body = self.get(location, "&lt;가상 법회&gt;")
            self.assertIn("11:36", body)
            self.assertIn("법회", body)
            self.assertIn("&lt;공양간&gt;", body)
            self.assertNotIn("<가상 법회>", body)
            self.get("/", "&lt;가상 법회&gt;")
            with self.connection() as conn:
                schedule_id = conn.execute("SELECT id FROM schedule WHERE title = ?", (fields["title"],)).fetchone()[0]
            self.get(f"/schedule/{schedule_id}", 'value="11:36"')
            fields.update(date="2026-12-01", start_time="13:30", title="가상 봉사 일정", category="봉사")
            updated = self.submit(f"/schedule/{schedule_id}", fields, "schedule-saved")
            self.assertIn("month=2026-12", updated)
            self.get(updated, "가상 봉사 일정")
            self.assertNotIn("가상 법회", self.get("/", "오늘 일정"))
            self.assertEqual(self.request(f"/schedule/{schedule_id}/delete")[0], 405)
            deleted = self.submit(f"/schedule/{schedule_id}/delete", {}, "schedule-deleted")
            self.assertNotIn("가상 봉사 일정", self.get(deleted, "일정을 삭제했습니다."))
            self.assertEqual(self.request(f"/schedule/{schedule_id}")[0], 404)

    def test_new_mutations_reject_cross_origin_and_bad_time(self):
        for route in ("/sms", "/receipts/new", "/receipts/1/void", "/modum", "/schedule/new", "/schedule/1/delete"):
            with self.subTest(route=route):
                self.assertEqual(self.request(route, {}, {"Origin": "http://example.invalid"})[0], 403)
        fields = {"date": "2026-11-20", "start_time": "24:01", "category": "법회", "title": "가상 검증"}
        response, _, body = self.request("/schedule/new", fields)
        self.assertEqual(response, 422)
        self.assertIn("00:00~23:59", body)


class RoundTwoServices(unittest.TestCase):
    def test_korean_amount(self):
        for amount, label in ((0, "영"), (10, "일십"), (120_000, "일십이만"),
                              (1_005_000, "일백만오천"), (100_010_001, "일억일만일")):
            with self.subTest(amount=amount):
                self.assertEqual(services.korean_amount(amount), label)

    def test_upgrade_keeps_existing_receipt_schedule_and_outbox(self):
        with closing(db.connect(":memory:")) as conn:
            db.init(conn)
            household_id = services.create_household(conn, "가상 이관자")
            account_id = conn.execute("""
                INSERT INTO account (level, name, direction) VALUES ('목', '시주금', '수입')
            """).lastrowid
            ledger_id = services.add_ledger(conn, tx_date="2026-04-05", direction="수입", account_id=account_id,
                                            amount=120_000, household_id=household_id)
            conn.executescript("""
                DROP TABLE receipt_item;
                ALTER TABLE receipt DROP COLUMN voided_at;
                ALTER TABLE receipt DROP COLUMN void_reason;
                CREATE TABLE receipt_item (
                    receipt_id INTEGER NOT NULL REFERENCES receipt(id) ON DELETE CASCADE,
                    ledger_id INTEGER NOT NULL UNIQUE REFERENCES ledger(id),
                    amount INTEGER NOT NULL CHECK (amount > 0),
                    PRIMARY KEY (receipt_id, ledger_id)
                );
                ALTER TABLE schedule DROP COLUMN start_time;
                ALTER TABLE schedule DROP COLUMN category;
                INSERT INTO schedule (date, title, content) VALUES ('2026-04-05', '가상 기존 일정', '기존 메모');
                DROP TABLE sms_outbox;
                CREATE TABLE sms_outbox (
                    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, recipients_json TEXT NOT NULL,
                    body TEXT NOT NULL, kind TEXT NOT NULL, status TEXT DEFAULT '기록됨(미발송)'
                );
                INSERT INTO sms_outbox (created_at, recipients_json, body, kind)
                VALUES ('2026-04-05', '["가상 수신자"]', '가상 기존 문자', 'SMS');
            """)
            receipt_id = conn.execute("""
                INSERT INTO receipt (receipt_no, household_id, donor_name, issued_on, year, total)
                VALUES ('2026-0001', ?, '가상 이관자', '2026-04-06', 2026, 120000)
            """, (household_id,)).lastrowid
            conn.execute("INSERT INTO receipt_item VALUES (?, ?, 120000)", (receipt_id, ledger_id))
            db.init(conn)
            db.init(conn)
            self.assertTrue(services.receipt_uses_ledger(conn, ledger_id))
            self.assertEqual(tuple(services.receipt_items(conn, receipt_id)[0]),
                             (receipt_id, ledger_id, 120_000, "2026-04-05", "시주금"))
            self.assertEqual(services.get_schedule(conn, 1)["title"], "가상 기존 일정")
            self.assertEqual(services.get_schedule(conn, 1)["category"], "기타")
            outbox, recipients = services.sms_outbox(conn)[0]
            self.assertEqual((outbox["status"], outbox["body"], recipients),
                             ("보관(미발송)", "가상 기존 문자", ["가상 수신자"]))
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())


if __name__ == "__main__":
    unittest.main()
