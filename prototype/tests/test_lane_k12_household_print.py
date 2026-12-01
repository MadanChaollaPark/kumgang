"""K12/K13 filtered and prelinked household print workflows."""

from contextlib import closing
from html import unescape
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from test_web import WebFixture, db, svc
from kumgang import office_profile


class HouseholdPrintHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def test_lantern_honors_inherited_search_order_and_explicit_print_override(self):
        with self.connection() as conn:
            later_name, later_head, _ = self.person(conn, "가상등표 순서 Z")
            earlier_name, earlier_head, _ = self.person(conn, "가상등표 순서 A")
            event = svc.save_event(conn, year=2026, category="연등행사", name="가상 순서 확인",
                                   intake_type="등접수", lamp_count=2, location_prefix="가상 법당")
            first_slot, second_slot = svc.lamp_slots(conn, event)
            svc.create_registration(conn, event, later_name, member_ids=(later_head,), slot_id=first_slot["id"])
            svc.create_registration(conn, event, earlier_name, member_ids=(earlier_head,), slot_id=second_slot["id"])
        filters = {"q": "가상등표 순서", "field": "성명", "partial": "1", "event": event}
        for scope in ("search", "event"):
            with self.subTest(scope=scope):
                chosen = filters | {"scope": scope}
                inherited = self.get("/print/lamp?" + urlencode(chosen | {"search_order": "name"}), "등표 미리보기")
                self.assertLess(inherited.index("가상등표 순서 A"), inherited.index("가상등표 순서 Z"))
                slot_order = self.get("/print/lamp?" + urlencode(chosen), "등표 미리보기")
                self.assertLess(slot_order.index("가상등표 순서 Z"), slot_order.index("가상등표 순서 A"))
                override = self.get("/print/lamp?" + urlencode(chosen | {"search_order": "name", "sort": "number"}),
                                    "등표 미리보기")
                self.assertLess(override.index("가상등표 순서 Z"), override.index("가상등표 순서 A"))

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

    def test_saved_address_filter_and_sort_keep_identical_print_and_message_scope(self):
        with self.connection() as conn:
            self.person(conn, "가상편지가", road_addr="가상 거기길", mobile="010-0000-9202", sms_ok=True)
            self.person(conn, "가상편지나", road_addr="가상 여기길", mobile="010-0000-9201", sms_ok=True)
            self.person(conn, "가상편지다", road_addr="가상 확인길", addr_unknown=True)
        query = {"q": "가상편지", "address_status": "known", "sort": "mobile"}
        listing = self.get("/chukwon?" + urlencode(query), "검색 결과 · 2세대")
        self.assertLess(listing.index("가상편지나"), listing.index("가상편지가"))
        self.assertNotIn("가상편지다", listing)
        print_link = re.search(r'href="([^"]+)"[^>]*>검색 결과 인쇄</a>', listing)
        selection = self.get(unescape(print_link[1]), "인쇄 대상 · 2세대")
        self.assertLess(selection.index("가상편지나"), selection.index("가상편지가"))
        self.assertNotIn("가상편지다", selection)
        self.assertIn('name="search_order" value="mobile"', selection)
        status, _, result = self.request("/messages", {
            "source": "search", "search": "1", "stage": "handoff", "q": "가상편지",
            "address_status": "known", "search_order": "mobile",
        })
        self.assertEqual(status, 200)
        self.assertLess(result.index("가상편지나"), result.index("가상편지가"))
        self.assertNotIn("가상편지다", result)
        self.get("/chukwon?" + urlencode({**query, "address_status": "unknown"}), "검색 결과 · 1세대")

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

    def test_batch_postcard_print_uses_current_confirmed_addresses_and_stock(self):
        with self.connection() as conn:
            known, _, _ = self.person(conn, "가상우편 가능", zipcode="01234", road_addr="가상 연꽃길",
                                       addr_detail="가상 상세", mobile="010-0000-7401")
            self.person(conn, "가상우편 공란")
            self.person(conn, "가상우편 불명", road_addr="가상 우편불명길", addr_unknown=True)
            pending, _, _ = self.person(conn, "가상우편 검토", road_addr="가상 우편검토길")
            conn.execute("UPDATE household SET flags_review=1 WHERE id=?", (pending,))
            self.person(conn, "가상 범위밖", road_addr="가상 범위밖길")
            office_profile.save(conn, {"office_name": "가상 <사찰>", "office_address": "가상 발신길",
                                       "office_phone": "02-000-0042"})
        query = {
            "kind": "postcard", "scope": "search", "q": "가상우편", "field": "성명",
            "partial": "1", "paper": "alternate", "prayer_text": "이전 양식 문구",
        }
        status, headers, _ = self.request("/print?" + urlencode(query))
        self.assertEqual(status, 303)
        path = headers["Location"]
        self.assertNotIn("prayer_text", path)
        status, _, preview = self.request(path, headers=self.as_user("viewer"))
        self.assertEqual(status, 200)
        self.assertIn('class="print-paper postal-postcard postal-alternate postal-address-face"', preview)
        self.assertIn("우편 인쇄 대상 1세대 · 대주 또는 우편 주소 확인 필요 3세대", preview)
        for displayed in ("가상우편 가능", "가상 연꽃길 가상 상세", "01234", "가상 &lt;사찰&gt;", "가상 발신길"):
            self.assertIn(displayed, preview)
        for hidden in ("가상우편 공란", "가상 우편불명길", "가상 우편검토길", "가상 범위밖길",
                       "010-0000-7401", "02-000-0042", "postal-text-face", "postal_body"):
            self.assertNotIn(hidden, preview)
        back = re.search(r'href="([^"]+)"[^>]*>돌아가기</a>', preview)
        reopened = self.get(unescape(back[1]), '<option value="postcard" selected>')
        self.assertIn('name="paper" value="alternate"', reopened)
        with self.connection() as conn:
            conn.execute("UPDATE household SET road_addr='' WHERE id=?", (known,))
        missing = self.get(path, "선택한 조건에 우편 인쇄할 자료가 없습니다.")
        self.assertNotIn('class="print-paper postal-postcard', missing)

    def test_personal_letter_requires_staff_review_of_literal_text_and_does_not_write(self):
        with self.connection() as conn:
            household, _, _ = self.person(conn, "가상 받는 분", road_addr="가상 편지길", zipcode="03456")
            _, _, _ = self.person(conn, "가상 다른 분", road_addr="가상 다른길")
            office_profile.save(conn, {"office_name": "가상 사찰", "office_address": "가상 보낸길"})
        path = f"/print/letter?household={household}"
        profile = self.get(f"/chukwon/{household}", "이 축원 인쇄")
        self.assertIn(f'href="{path}"', profile)
        self.assertIn(f'href="/print/postcard?household={household}"', profile)
        value = "가상 첫 줄 <문구>\r\n가상 둘째 줄"
        initial = self.get(path + "&" + urlencode({"postal_body": value}), "편지 본문을 입력하고")
        self.assertNotIn("가상 첫 줄", initial)
        self.assertNotIn('class="print-paper postal-letter', initial)
        fields = {"household": household, "paper": "alternate", "postal_body": value}
        status, _, _ = self.request("/print/letter", fields, headers=self.as_user("viewer"))
        self.assertEqual(status, 403)
        self.assertEqual(self.request("/print/letter", fields | {"postal_body": " "})[0], 422)
        with self.connection() as conn:
            before = [tuple(row) for row in conn.execute("SELECT * FROM household ORDER BY id")]
            audits = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        status, _, preview = self.request("/print/letter", fields)
        self.assertEqual(status, 200)
        self.assertIn('class="print-paper postal-letter postal-alternate"', preview)
        self.assertIn('<p class="postal-text">가상 첫 줄 &lt;문구&gt;\n가상 둘째 줄</p>', preview)
        self.assertIn("가상 받는 분", preview)
        self.assertIn("가상 보낸길", preview)
        self.assertNotIn("가상 다른 분", preview)
        back = re.search(r'href="([^"]+)"[^>]*>돌아가기</a>', preview)
        restored = parse_qs(urlsplit(unescape(back[1])).query)
        self.assertEqual(restored["household"], [str(household)])
        self.assertEqual(restored["paper"], ["alternate"])
        self.assertNotIn("postal_body", restored)
        with self.connection() as conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT * FROM household ORDER BY id")], before)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], audits)

    def test_postcard_body_is_an_optional_separate_face_with_stock_and_length_validation(self):
        with self.connection() as conn:
            known, _, _ = self.person(conn, "가상 엽서", road_addr="가상 엽서길")
        fields = {"household": known, "postal_body": "가상 <엽서>\n가상 다음 줄"}
        status, _, preview = self.request("/print/postcard", fields, self.as_user("clerk"))
        self.assertEqual(status, 200)
        self.assertEqual(preview.count("postal-address-face"), 1)
        self.assertEqual(preview.count("postal-text-face"), 1)
        self.assertIn('<p class="postal-text">가상 &lt;엽서&gt;\n가상 다음 줄</p>', preview)
        self.assertEqual(self.request("/print/postcard", fields | {"postal_body": "가" * 241})[0], 422)
        self.assertEqual(self.request("/print/postcard", fields | {"postal_body": "\n".join(["가"] * 9)})[0], 422)
        self.assertEqual(self.request("/print/letter", fields | {"paper": "invalid"})[0], 422)
