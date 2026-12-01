"""K12/K13 family lantern formats use only linked registrations and participants."""

from contextlib import closing
from html import unescape
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from test_web import WebFixture, db, svc


PAIR = {"lamp_layout": "horizontal", "lamp_faces": "pair", "lamp_paper": "landscape"}


class LanternPrintHTTP(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        with closing(db.connect(self.db_path)) as conn, db.atomic(conn):
            self.household = svc.create_household(conn, "가상 등표 대주", mobile="010-0000-9100",
                                                  road_addr="가상 등표 주소")
            self.chosen = svc.save_member(conn, self.household, name="가상 선택 가족", relation="자녀")
            self.other = svc.save_member(conn, self.household, name="가상 제외 가족", relation="자녀")
            spirit = svc.save_spirit(conn, self.household, name="가상 연결 영가")
            outsider = svc.create_household(conn, "가상 다른 세대")
            self.outsider = svc.get_household(conn, outsider)["head_member_id"]
            self.event = svc.save_event(conn, year=2026, name="가상 대상 연등법회", category="연등행사",
                                        intake_type="등접수", lamp_count=5, location_prefix="가상연꽃")
            self.other_event = svc.save_event(conn, year=2026, name="가상 별도 연등법회", category="연등행사",
                                              intake_type="등접수", lamp_count=2, location_prefix="가상매화")
            ordinary = svc.save_event(conn, year=2026, name="가상 일반 접수", category="일반행사")
            slots = svc.lamp_slots(conn, self.event)
            other_slots = svc.lamp_slots(conn, self.other_event)
            self.locations = [row["location_label"] for row in slots]
            self.other_location = other_slots[0]["location_label"]
            svc.create_registration(conn, self.event, self.household, member_ids=[self.chosen], slot_id=slots[0]["id"],
                                    applicant="가상 다른 신청자")
            svc.create_registration(conn, self.event, self.household, member_ids=[self.other], slot_id=slots[1]["id"])
            svc.create_registration(conn, self.event, outsider, member_ids=[self.outsider], slot_id=slots[2]["id"])
            canceled = svc.create_registration(conn, self.event, self.household, member_ids=[self.chosen],
                                               slot_id=slots[3]["id"])
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (canceled,))
            svc.create_registration(conn, self.event, self.household, spirit_ids=[spirit], slot_id=slots[4]["id"])
            svc.create_registration(conn, self.other_event, self.household, member_ids=[self.chosen],
                                    slot_id=other_slots[0]["id"])
            self.invalid_event_slot = other_slots[1]["id"]
            svc.create_registration(conn, ordinary, self.household, member_ids=[self.chosen])

    def page(self, fields, marker="등표 미리보기"):
        return self.get("/print/lamp?" + urlencode(fields), marker)

    def test_default_is_same_single_face_and_pair_uses_only_same_selected_slot(self):
        selected = {"household": self.household, "event": self.event,
                    "participants": "selected", "member_ids": self.chosen}
        base = self.page(selected)
        self.assertEqual(base.count('<article class="print-paper lamp-card">'), 1)
        self.assertNotIn('class="lamp-sheet', base)
        self.assertIn("가상 선택 가족", base)
        self.assertIn(self.locations[0], base)
        self.assertNotIn("가상 다른 신청자", base)
        pair = self.page(selected | PAIR)
        self.assertIn('class="lamp-sheet lamp-horizontal lamp-stock-landscape"', pair)
        self.assertEqual(pair.count('aria-label="앞면"'), 1)
        self.assertEqual(pair.count('aria-label="뒷면"'), 1)
        self.assertEqual(pair.count("가상 선택 가족"), 1)
        self.assertEqual(pair.count(self.locations[0]), 2)
        self.assertIn("위에 앞면, 아래에 뒷면", pair)
        for omitted in (self.other_location, *self.locations[1:], "가상 다른 세대", "가상 제외 가족",
                        "가상 연결 영가", "가상 일반 접수", "가상 등표 주소", "010-0000-9100"):
            self.assertNotIn(omitted, pair)
            self.assertNotIn(omitted, base)

    def test_active_household_pairs_exclude_canceled_and_cross_event_slots(self):
        with closing(db.connect(self.db_path)) as conn:
            mismatched = conn.execute("""
                SELECT id FROM registration WHERE event_id = ? AND slot_id = (
                    SELECT id FROM lamp_slot WHERE event_id = ? AND slot_no = 2
                )
            """, (self.event, self.event)).fetchone()[0]
            conn.execute("UPDATE registration SET slot_id = ? WHERE id = ?", (self.invalid_event_slot, mismatched))
        options = PAIR | {"lamp_layout": "vertical", "lamp_paper": "portrait"}
        result = self.page({"household": self.household, "event": self.event} | options)
        self.assertEqual(result.count('class="lamp-sheet'), 2)
        self.assertEqual(result.count("가상 연결 영가"), 1)
        self.assertLess(result.index(self.locations[0]), result.index(self.locations[4]))
        self.assertIn("왼쪽에 앞면, 오른쪽에 뒷면", result)
        self.assertNotIn("가상매화", result)
        self.assertNotIn("가상 제외 가족", result)
        self.assertNotIn(self.locations[3], result)

    def test_scope_and_format_round_trip_and_empty_print_restrictions(self):
        fields = {"scope": "selected", "kind": "lamp", "household": self.household,
                  "event": self.event, "participants": "selected", "member_ids": self.chosen,
                  "sort": "number", "direction": "desc"}
        status, headers, _ = self.request("/print?" + urlencode(fields | PAIR))
        self.assertEqual(status, 303)
        path = urlsplit(headers["Location"])
        selected = fields.copy()
        selected.pop("kind")
        expected = {key: [str(value)] for key, value in (selected | PAIR).items()}
        self.assertEqual(path.path, "/print/lamp")
        self.assertEqual(parse_qs(path.query), expected)
        preview = self.get(headers["Location"], "등표 미리보기")
        back = unescape(re.search(r'href="([^"]+)"[^>]*>돌아가기</a>', preview)[1])
        expected.update(format=["lamp"], show=["1"])
        self.assertEqual(parse_qs(urlsplit(back).query), expected)
        hub = self.get(back, "등표 인쇄 설정")
        self.assertIn('<option value="landscape" selected>', hub)
        self.assertIn(f'<option value="{self.event}" selected>', hub)
        self.assertIn('<option value="selected" selected>선택한 가족·영가', hub)
        self.assertIn(f'name="member_ids" value="{self.chosen}"', preview)
        self.assertIn(f'name="event" value="{self.event}"', preview)

        no_people = self.page({"household": self.household, "participants": "selected"} | PAIR, "인쇄할 자료가 없습니다")
        self.assertRegex(no_people, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")
        self.assertNotIn('class="lamp-sheet', no_people)
        self.assertEqual(self.request("/print/lamp?" + urlencode(fields | PAIR | {"member_ids": self.outsider}))[0], 422)
        for key in PAIR:
            self.assertEqual(self.request("/print/lamp?" + urlencode(fields | PAIR | {key: "임의"}))[0], 422)

    def test_horizontal_single_face_preserves_names_and_viewer_can_preview(self):
        params = {"household": self.household, "event": self.event, "lamp_layout": "horizontal",
                  "participants": "selected", "member_ids": self.chosen}
        status, _, body = self.request("/print/lamp?" + urlencode(params), headers=self.as_user("viewer"))
        self.assertEqual(status, 200)
        self.assertIn('class="print-paper lamp-card lamp-horizontal lamp-stock-portrait"', body)
        self.assertIn("가상 선택 가족", body)
        self.assertNotIn('aria-label="뒷면"', body)
