"""K12/K13 filtered and prelinked household print workflows."""

from contextlib import closing
from html import unescape
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from test_web import WebFixture, db, svc


class HouseholdPrintHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def person(self, conn, name, **fields):
        household = svc.create_household(conn, name, **fields)
        saved = svc.get_household(conn, household)
        return household, saved["head_member_id"], saved["chukwon_no"]

    def test_search_reuse_intersects_flags_kind_and_number_range_and_returns_to_filters(self):
        with self.connection() as conn:
            first, _, no1 = self.person(conn, "가상가축원", kind="신도")
            second, _, no2 = self.person(conn, "가상나축원", kind="신도")
            other, _, _ = self.person(conn, "가상비신도", kind="비신도")
            outside, _, _ = self.person(conn, "가상미검토", kind="신도")
            for household, name in ((first, "가상회향가족 하나"), (second, "가상회향가족 둘"),
                                    (other, "가상회향가족 셋"), (outside, "가상회향가족 넷")):
                svc.save_member(conn, household, name=name, relation="자녀")
            conn.executemany("UPDATE household SET flags_review=1 WHERE id=?", [(first,), (second,), (other,)])
        origin = "/chukwon?" + urlencode({
            "q": "회향가족", "field": "성명", "kind": "신도", "partial": "1", "flags_review": "1",
        })
        self.assertIn("가상회향가족 하나", self.get(origin, "검색 결과 · 2세대"))
        html = self.get(origin, "검색 결과 인쇄")
        match = re.search(r'href="([^"]+)"[^>]*>검색 결과 인쇄</a>', html)
        path = unescape(match[1])
        query = urlsplit(path)
        self.assertEqual(query.path, "/print")
        params = {key: value[0] for key, value in parse_qs(query.query).items()}
        self.assertEqual(params, {
            "scope": "search", "show": "1", "q": "회향가족", "field": "성명",
            "member_kind": "신도", "partial": "1", "flags_review": "1",
        })
        self.get(path, "인쇄 대상 · 2세대")
        preview = {**params, "kind": "roster", "sort": "name", "direction": "desc",
                   "number_first": no1, "number_last": no2}
        del preview["show"]
        status, headers, _ = self.request("/print?" + urlencode(preview))
        self.assertEqual(status, 303)
        html = self.get(headers["Location"], "전체신도 명단 미리보기")
        self.assertLess(html.index("가상회향가족 둘"), html.index("가상회향가족 하나"))
        self.assertNotIn("가상회향가족 셋", html)
        self.assertNotIn("가상회향가족 넷", html)
        back = re.search(r'href="([^"]+)"[^>]*>돌아가기</a>', html)
        reopened = unescape(back[1])
        self.get(reopened, '<option value="roster" selected>')
        kept = {key: value[0] for key, value in parse_qs(urlsplit(reopened).query).items()}
        self.assertEqual(kept["number_last"], no2)
        self.assertEqual(kept["q"], "회향가족")
        self.assertEqual(kept["direction"], "desc")
        narrowed = {**preview, "number_first": no2}
        html = self.get("/print/roster?" + urlencode(narrowed), "가상회향가족 둘")
        self.assertNotIn("가상회향가족 하나", html)
        self.assertEqual(self.request("/print/roster?" + urlencode({
            **narrowed, "number_last": no1,
        }))[0], 422)
        ranged = self.get(f"/print/roster?scope=selected&number_first={no2}&number_last={no2}", "가상회향가족 둘")
        self.assertNotIn("가상회향가족 하나", ranged)

    def test_pages_keep_filters_and_print_the_full_result(self):
        with self.connection() as conn:
            with db.atomic(conn):
                for number in range(101):
                    self.person(conn, f"가상검색대상 {number:03d}", kind="신도")
                self.person(conn, "가상검색대상 제외", kind="비신도")
        origin = "/chukwon?" + urlencode({"q": "검색대상", "partial": "1", "kind": "신도"})
        first_page = self.get(origin, "검색 결과 · 101세대")
        self.assertIn("가상검색대상 000", first_page)
        self.assertNotIn("가상검색대상 100", first_page)
        next_page = re.search(r'href="([^"]+)"[^>]*>다음 페이지</a>', first_page)
        second_page = self.get(unescape(next_page[1]), "2/2 페이지")
        self.assertIn("가상검색대상 100", second_page)
        self.assertNotIn("가상검색대상 000", second_page)
        self.assertNotIn("가상검색대상 제외", second_page)
        self.assertIn("이전 페이지", second_page)
        print_link = re.search(r'href="([^"]+)"[^>]*>검색 결과 인쇄</a>', second_page)
        self.get(unescape(print_link[1]), "인쇄 대상 · 101세대")

    def test_personal_links_and_selected_living_memorial_and_lamp_scope(self):
        with self.connection() as conn:
            household, head, _ = self.person(conn, "가상개인대주")
            other, foreign, _ = self.person(conn, "가상다른축원")
            selected = svc.save_member(conn, household, name="가상포함가족", relation="자녀")
            omitted = svc.save_member(conn, household, name="가상제외가족", relation="자녀")
            spirit = svc.save_spirit(conn, household, name="가상포함영가", bokwi_member_id=head)
            svc.save_spirit(conn, household, name="가상제외영가", bokwi_member_id=head)
            svc.save_spirit(conn, other, name="가상다른영가", bokwi_member_id=foreign)
            event = svc.save_event(conn, year=2026, category="연등행사", name="가상등표법회",
                                   intake_type="등접수", lamp_count=3, location_prefix="가상법당")
            slots = svc.lamp_slots(conn, event)
            for (hid, member), slot in zip(((household, selected), (household, omitted), (other, foreign)), slots):
                svc.create_registration(conn, event, hid, member_ids=[member], slot_id=slot["id"])
        home = self.get(f"/chukwon/{household}", "이 축원 인쇄")
        for kind in ("chukwon", "spirit-chukwon", "wipae", "lamp"):
            self.assertIn(f"/print/{kind}?household={household}", home)
        self.assertIn(f"/messages?household={household}", home)
        options = re.search(r'href="([^"]+)"[^>]*>인쇄 양식과 동참자 선택</a>', home)
        hub = self.get(unescape(options[1]), "동참자 범위")
        self.assertIn("가상포함가족", hub)
        self.assertIn("가상포함영가", hub)
        self.assertNotIn("가상다른영가", hub)
        fields = {
            "household": household, "participants": "selected", "member_ids": selected, "spirit_ids": spirit,
            "prayer_text": "가상 문구 <연꽃>",
        }
        preview = self.get("/print/combined?" + urlencode(fields), "가상포함가족")
        self.assertIn("가상포함영가", preview)
        self.assertIn("가상 문구 &lt;연꽃&gt;", preview)
        for excluded in ("가상제외가족", "가상제외영가", "가상다른영가"):
            self.assertNotIn(excluded, preview)
        tablet = self.get("/print/wipae?" + urlencode(fields), "가상포함영가")
        self.assertNotIn("가상제외영가", tablet)
        print_lamps = self.get("/print/lamp?" + urlencode({**fields, "event": event}), "가상포함가족")
        self.assertIn(slots[0]["location_label"], print_lamps)
        self.assertNotIn(slots[1]["location_label"], print_lamps)
        self.assertNotIn("가상다른축원", print_lamps)
        status, _, html = self.request("/print/combined?" + urlencode({**fields, "member_ids": foreign}))
        self.assertEqual(status, 422)
        self.assertIn("선택한 축원에 없는 가족", html)
        self.get(f"/print/lamp?household={household}&participants=selected", "인쇄할 자료가 없습니다")

    def test_envelopes_only_use_mailable_records_and_dues_use_active_household_postings(self):
        with self.connection() as conn:
            known, member, _ = self.person(conn, "가상배송", zipcode="01234", road_addr="가상 꽃길",
                                           addr_detail="가상 상세", mobile="010-0000-7401")
            unknown, _, _ = self.person(conn, "가상주소불명", road_addr="가상 주소불명로", addr_unknown=True)
            pending, _, _ = self.person(conn, "가상검토", road_addr="가상 검토로")
            conn.execute("UPDATE household SET flags_review=1 WHERE id=?", (pending,))
            event = svc.save_event(conn, year=2026, category="일반행사", name="가상납부법회", amount=10000)
            other = svc.save_event(conn, year=2026, category="일반행사", name="가상다른법회", amount=10000)
            reg = svc.create_registration(conn, event, known, member_ids=[member])
            svc.add_payment(conn, reg, 3000, paid_on="2026-11-19")
            svc.create_registration(conn, other, known, member_ids=[member])
            historical = [tuple(row) for row in conn.execute("SELECT * FROM registration ORDER BY id")]
        scope = urlencode({"scope": "selected", "household_ids": f"{known},{unknown},{pending}"})
        viewer = self.as_user("viewer")
        for kind, marker in (("envelope", "받는 분"), ("labels", "봉투·라벨 미리보기")):
            status, _, html = self.request(f"/print/{kind}?{scope}", headers=viewer)
            self.assertEqual(status, 200)
            self.assertIn(marker, html)
            self.assertIn("가상 꽃길 가상 상세", html)
            self.assertNotIn("가상 주소불명로", html)
            self.assertNotIn("가상 검토로", html)
            self.assertNotIn("010-0000-7401", html)
        review = self.get(f"/print/roster?{scope}&address_status=unknown", "가상주소불명")
        self.assertIn("가상검토", review)
        self.assertNotIn("가상배송", review)
        preview = self.get(f"/print/dues-card?household={known}&event={event}", "회비수납카드 미리보기")
        for expected in ("가상납부법회", "10,000원", "3,000원", "7,000원", "2026-11-19"):
            self.assertIn(expected, preview)
        self.assertNotIn("가상다른법회", preview)
        self.assertNotIn("010-0000-7401", preview)
        with self.connection() as conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT * FROM registration ORDER BY id")], historical)
