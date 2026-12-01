from contextlib import closing
from http import HTTPStatus
import json
from urllib.parse import urlencode

from test_web import WebFixture, auth, db, svc
from kumgang import maintenance


class MemorialDirectoryTests(WebFixture):
    in_process = True

    def test_code_search_offers_editor_and_print_and_preserves_code_on_correction(self):
        with closing(db.connect(self.db_path)) as conn:
            first = svc.spirits(conn, 1)[0]
            code = first["public_code"]
            svc.save_spirit(conn, 1, first["id"], name="가상영가 <표시>")
            self.assertEqual(svc.get_spirit(conn, 1, first["id"])["public_code"], code)
        status, _, view = self.request("/spirits?" + urlencode({"q": code.lower()}))
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn(f'/chukwon/1/spirit/{first["id"]}', view)
        self.assertIn(code, view)
        self.assertIn("가상영가 &lt;표시&gt;", view)
        status, _, printed = self.request(f"/spirits/print?code={code}&size=small")
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(printed.count('class="print-paper tablet-card memorial-small"'), 1)
        self.assertIn("가상영가 &lt;표시&gt;", printed)
        self.assertIn('class="screen-only no-print"', printed)

    def test_selected_event_contains_only_its_active_memorial_participants(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit = svc.spirits(conn, 1)[0]
            other = svc.spirits(conn, 2)[0]
            event = svc.save_event(conn, year=2026, category="영가행사", name="가상 추모", amount=0,
                                   intake_type="일반접수")
            svc.create_registration(conn, event, 1, spirit_ids=(spirit["id"],), initial_amount=0)
        status, _, printed = self.request(f"/spirits/print?event={event}&format=lantern&layout=vertical")
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("앞면", printed)
        self.assertIn("뒷면", printed)
        self.assertIn("memorial-vertical", printed)
        self.assertIn(spirit["name"], printed)
        self.assertNotIn(other["name"], printed)
        self.assertEqual(printed.count('class="print-paper memorial-lantern'), 2)

    def test_deleted_record_code_never_resolves_to_a_replacement(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit_id = svc.save_spirit(conn, 1, name="가상 코드검증")
            code = svc.get_spirit(conn, 1, spirit_id)["public_code"]
            svc.delete_spirit(conn, 1, spirit_id)
            replacement_id = svc.save_spirit(conn, 1, name="가상 새 영가")
            self.assertNotEqual(svc.get_spirit(conn, 1, replacement_id)["public_code"], code)
        status, _, printed = self.request(f"/spirits/print?code={code}")
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("인쇄할 영가가 없습니다", printed)
        self.assertNotIn("가상 새 영가", printed)

    def test_cheonhonmun_previews_only_staff_text_for_the_exact_code(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit = svc.spirits(conn, 1)[0]
            other = svc.spirits(conn, 2)[0]
        scope = {"code": spirit["public_code"], "format": "cheonhonmun"}
        viewer = self.as_user("viewer")
        self.assertEqual(self.request("/spirits/print?" + urlencode(scope))[0], HTTPStatus.UNPROCESSABLE_ENTITY)
        self.assertEqual(self.request("/spirits/print", scope)[0], HTTPStatus.UNPROCESSABLE_ENTITY)
        text = "가상 첫 줄 <표시>\n가상 둘째 줄"
        form = scope | {"rite_text": text}
        self.assertEqual(self.request("/spirits/print", form, viewer)[0], HTTPStatus.FORBIDDEN)
        status, _, preview = self.request("/spirits/print", form, self.as_user("clerk"))
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(preview.count('class="print-paper chukwon-sheet memorial-rite"'), 1)
        self.assertIn(spirit["name"], preview)
        self.assertNotIn(other["name"], preview)
        self.assertIn('<p class="memorial-rite-text">가상 첫 줄 &lt;표시&gt;\n가상 둘째 줄</p>', preview)
        self.assertIn('<div class="no-print">', preview)

    def test_preset_keeps_format_and_applies_current_participants(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit = svc.spirits(conn, 1)[0]
            event = svc.save_event(conn, year=2026, category="영가행사", name="가상 반복 추모", amount=0,
                                   intake_type="일반접수")
            registration = svc.create_registration(conn, event, 1, spirit_ids=(spirit["id"],), initial_amount=0)
        parameters = {
            "name": "가상 등표 반복", "event": event, "format": "lantern", "size": "large",
            "layout": "vertical", "sort": "memorial",
        }
        location = self.submit("/spirits/presets", parameters, "memorial-print-preset-saved")
        viewer = self.as_user("viewer")
        self.assertEqual(self.request("/spirits/presets", headers=viewer)[0], HTTPStatus.FORBIDDEN)
        self.assertEqual(self.request(location, headers=viewer)[0], HTTPStatus.FORBIDDEN)
        self.get("/spirits/presets", "가상 등표 반복")
        reopened = self.get(location, spirit["name"])
        for value in ("lantern", "large", "vertical", "memorial"):
            self.assertIn(f'value="{value}" selected', reopened)
        status, _, preview = self.request("/spirits/print", parameters)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("memorial-lantern memorial-large memorial-vertical", preview)
        self.assertEqual(self.request("/spirits/presets", parameters)[0], HTTPStatus.UNPROCESSABLE_ENTITY)
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (registration,))
            self.assertIsNone(auth.verify_audit_chain(conn))
        reopened = self.get(location, "조건에 맞는 영가가 없습니다")
        self.assertNotIn(spirit["name"], reopened)

    def test_preset_literal_body_is_reusable_and_stays_out_of_links_and_audit(self):
        marker = "가상 본문 <검증>"
        location = self.submit("/spirits/presets", {
            "name": "가상 천혼문 반복", "format": "cheonhonmun", "rite_text": marker,
        }, "memorial-print-preset-saved")
        self.assertNotIn(urlencode({"rite_text": marker}), location)
        reopened = self.get(location, "가상 본문 &lt;검증&gt;")
        self.assertNotIn(urlencode({"rite_text": marker}), reopened)
        with closing(db.connect(self.db_path)) as conn:
            audit = conn.execute(
                "SELECT detail_json FROM audit_log WHERE entity = 'memorial_print_preset'",
            ).fetchone()
            self.assertNotIn(marker, audit["detail_json"])

    def test_migration_adds_empty_presets_without_changing_memorial_records(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit = dict(svc.spirits(conn, 1)[0])
            conn.execute("DROP TABLE memorial_print_preset")
            conn.execute("PRAGMA user_version = 21")
            self.assertEqual(maintenance.validate_snapshot(conn), 21)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 21)
            maintenance.migrate_snapshot(conn)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM memorial_print_preset").fetchone()[0], 0)
            self.assertEqual(dict(svc.spirits(conn, 1)[0]), spirit)

    def test_memorial_mail_uses_current_exact_participants_and_deduplicates_verified_households(self):
        with closing(db.connect(self.db_path)) as conn:
            known = svc.create_household(conn, "가상 받는 집", road_addr="가상 꽃길", zipcode="01234",
                                         mobile="010-0000-9712")
            other = svc.create_household(conn, "가상 대주 대체", road_addr="가상 둘째길")
            pending = svc.create_household(conn, "가상 주소 검토", road_addr="가상 검토길")
            corrupt = svc.create_household(conn, "가상 연결 오류", road_addr="가상 연결길")
            outside = svc.create_household(conn, "가상 범위 밖", road_addr="가상 범위길")
            conn.execute("UPDATE household SET flags_review=1 WHERE id=?", (pending,))
            sponsor = svc.save_member(conn, known, name="가상 이름이 다른 복위", relation="자녀")
            first = svc.save_spirit(conn, known, name="가상대상 01", bokwi_member_id=sponsor)
            second = svc.save_spirit(conn, known, name="가상대상 02", bokwi_member_id=sponsor)
            fallback = svc.save_spirit(conn, other, name="가상대상 03")
            review = svc.save_spirit(conn, pending, name="가상대상 04")
            invalid = svc.save_spirit(conn, corrupt, name="가상대상 05")
            conn.execute("UPDATE spirit SET bokwi_member_id=? WHERE id=?", (sponsor, invalid))
            svc.save_spirit(conn, outside, name="가상대상 06")
            event = svc.save_event(conn, year=2026, category="영가행사", name="가상 우편 추모", amount=0)
            for household, spirits in ((known, (first, second)), (other, (fallback,)),
                                       (pending, (review,)), (corrupt, (invalid,))):
                svc.create_registration(conn, event, household, spirit_ids=spirits, initial_amount=0)
        scope = {"q": "가상대상", "event": event, "view": "spirit", "sort": "name"}
        viewer = self.as_user("viewer")
        status, _, directory = self.request("/spirits?" + urlencode(scope), headers=viewer)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn('<form action="/spirits/mail" method="post">', directory)
        status, headers, labels = self.request("/spirits/mail", scope | {"format": "labels"}, viewer)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertNotIn("Location", headers)
        self.assertIn("검색 영가 5명 · 우편 인쇄 대상 2세대 · 확인 필요 2세대", labels)
        self.assertEqual(labels.count('class="address-label"'), 2)
        self.assertLess(labels.index("가상 받는 집"), labels.index("가상 대주 대체"))
        for private in ("가상 이름이 다른 복위", "가상 검토길", "가상 연결길", "가상 범위길", "010-0000-9712"):
            self.assertNotIn(private, labels)
        restored = self.request("/spirits/mail", scope | {"format": "directory"}, viewer)[2]
        self.assertIn("가상대상 05", restored)
        self.assertNotIn("가상대상 06", restored)
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("UPDATE household SET addr_unknown=1 WHERE id=?", (known,))
        status, _, envelopes = self.request("/spirits/mail", scope | {"format": "envelope"}, viewer)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(envelopes.count('class="print-paper envelope-sheet"'), 1)
        self.assertIn("가상 대주 대체", envelopes)
        self.assertNotIn("가상 꽃길", envelopes)

    def test_memorial_mail_uses_results_on_later_pages_with_the_same_search(self):
        with closing(db.connect(self.db_path)) as conn, db.atomic(conn):
            first = svc.create_household(conn, "가상 첫 페이지", road_addr="가상 하나길")
            later = svc.create_household(conn, "가상 다음 페이지", road_addr="가상 둘길")
            for number in range(50):
                svc.save_spirit(conn, first, name=f"가상 우편쪽 {number:02d}")
            svc.save_spirit(conn, later, name="가상 우편쪽 51")
        scope = {"q": "가상 우편쪽", "sort": "name"}
        directory = self.get("/spirits?" + urlencode(scope), "다음 페이지")
        self.assertNotIn("가상 우편쪽 51", directory)
        status, _, envelopes = self.request("/spirits/mail", scope | {"format": "envelope"})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(envelopes.count('class="print-paper envelope-sheet"'), 2)
        self.assertIn("가상 다음 페이지", envelopes)

    def test_memorial_mail_back_restores_page_and_only_staff_get_the_saved_preset(self):
        with closing(db.connect(self.db_path)) as conn, db.atomic(conn):
            household = svc.create_household(conn, "가상 우편 축원", road_addr="가상 우편길")
            for number in range(51):
                svc.save_spirit(conn, household, name=f"가상 우편 페이지 {number:02d}")
        private_body = "가상 담당 직원만 보는 본문"
        query = {"q": "가상 우편 페이지", "sort": "name"}
        preset = self.submit("/spirits/presets", {
            **query, "name": "가상 보관 우편 검색", "format": "cheonhonmun", "rite_text": private_body,
        }, "memorial-print-preset-saved")
        preset_id = preset.split("?")[0].rsplit("/", 1)[-1]
        directory = self.get(preset + "&page=2", "가상 우편 페이지 50")
        self.assertIn('name="page" value="2"', directory)
        scope = {**query, "page": 2, "preset_id": preset_id}
        status, _, preview = self.request("/spirits/mail", scope | {"format": "envelope"})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(preview.count("data-back-link"), 1)
        self.assertIn('name="page" value="2"', preview)
        self.assertIn(f'name="preset_id" value="{preset_id}"', preview)
        self.assertNotIn(private_body, preview)
        status, _, restored = self.request("/spirits/mail", scope | {"format": "directory"})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("가상 우편 페이지 50", restored)
        self.assertNotIn("가상 우편 페이지 00", restored)
        self.assertIn("가상 보관 우편 검색", restored)
        self.assertIn(private_body, restored)
        status, _, viewer = self.request("/spirits/mail", scope | {"format": "directory"}, self.as_user("viewer"))
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("가상 우편 페이지 50", viewer)
        self.assertNotIn("가상 보관 우편 검색", viewer)
        self.assertNotIn(private_body, viewer)

    def test_memorial_mail_body_preview_is_staff_only_and_post_only(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit = svc.spirits(conn, 1)[0]
        scope = {"code": spirit["public_code"], "format": "letter", "paper": "alternate",
                 "postal_body": "가상 주소 문구 <검증>\r\n가상 둘째 줄"}
        viewer = self.as_user("viewer")
        self.assertEqual(self.request("/spirits/mail", scope, anonymous=True)[0], HTTPStatus.UNAUTHORIZED)
        self.assertEqual(self.request("/spirits/mail?" + urlencode(scope))[0], HTTPStatus.METHOD_NOT_ALLOWED)
        status, _, viewer_result = self.request("/spirits/mail", scope, viewer)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertNotIn("가상 주소 문구", viewer_result)
        self.assertNotIn("postal-letter", viewer_result)
        self.assertEqual(self.request("/spirits/mail/content", scope, viewer)[0], HTTPStatus.FORBIDDEN)
        status, headers, staff_result = self.request("/spirits/mail/content", scope, self.as_user("clerk"))
        self.assertEqual(status, HTTPStatus.OK)
        self.assertNotIn("Location", headers)
        self.assertIn('class="print-paper postal-letter postal-alternate"', staff_result)
        self.assertIn('<p class="postal-text">가상 주소 문구 &lt;검증&gt;\n가상 둘째 줄</p>', staff_result)
        self.assertNotIn(spirit["name"], staff_result)
        self.assertIn('<form action="/spirits/mail/content" method="post"', staff_result)

    def test_landscape_paper_is_opt_in_and_separate_from_card_geometry(self):
        with closing(db.connect(self.db_path)) as conn:
            code = svc.spirits(conn, 1)[0]["public_code"]
        for kind, print_class, size, card_class in (
            ("tablet", "tablet", "standard", "tablet-card memorial-standard"),
            ("sponsor", "tablet", "small", "tablet-card memorial-small"),
            ("lantern", "lantern", "large", "memorial-lantern memorial-large memorial-vertical"),
        ):
            with self.subTest(kind=kind):
                fields = {"code": code, "format": kind, "size": size, "layout": "vertical"}
                normal = self.get("/spirits/print?" + urlencode(fields), card_class)
                screen = self.get("/spirits/print?" + urlencode(fields | {"paper": "a4-landscape"}), card_class)
                self.assertNotIn(f"memorial-paper-{print_class}", normal)
                self.assertIn(f'class="print-stack memorial-paper-{print_class}"', screen)
                self.assertIn('aria-current="true"', screen)
        prayer = self.get(f"/spirits/print?code={code}&format=prayer&paper=a4-landscape", "영가축원문 미리보기")
        self.assertNotIn("memorial-paper-", prayer)

    def test_large_tablet_cannot_be_clipped_in_landscape_print(self):
        with closing(db.connect(self.db_path)) as conn:
            code = svc.spirits(conn, 1)[0]["public_code"]
        fields = {"code": code, "format": "tablet", "size": "large", "paper": "a4-landscape"}
        preview = self.get("/spirits/print?" + urlencode(fields), "대형 위패는 기본 용지를 사용해 주세요.")
        self.assertIn('class="print-stack memorial-paper-tablet no-print"', preview)
        self.assertIn("tablet-card memorial-large", preview)
        self.assertIn("data-print-button autofocus disabled", preview)
        normal = self.get("/spirits/print?" + urlencode(fields | {"paper": "default"}), "tablet-card memorial-large")
        self.assertNotIn("data-print-button autofocus disabled", normal)
        self.assertEqual(self.request("/spirits/presets", fields | {"name": "가상 잘리는 설정"})[0], 422)

    def test_saved_paper_values_and_legacy_preset_without_paper(self):
        with closing(db.connect(self.db_path)) as conn:
            code = svc.spirits(conn, 1)[0]["public_code"]
            legacy = conn.execute(
                "INSERT INTO memorial_print_preset (name, settings_json) VALUES (?, ?)",
                ("가상 기존 설정", json.dumps({"format": "tablet", "code": code, "size": "large"})),
            ).lastrowid
        self.get(f"/spirits/presets/{legacy}", '<option value="default" selected>')
        fields = {"name": "가상 보관 용지", "code": code, "format": "lantern", "paper": "a4-landscape"}
        location = self.submit("/spirits/presets", fields, "memorial-print-preset-saved")
        self.get(location, '<option value="a4-landscape" selected>')
        preset_id = location.split("?")[0].rsplit("/", 1)[-1]
        status, _, preview = self.request("/spirits/print", fields | {"preset_id": preset_id})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("memorial-paper-lantern", preview)
        self.assertIn("paper=a4-landscape", preview)

    def test_dues_print_counts_each_active_registration_with_exact_spirit_links_once(self):
        with closing(db.connect(self.db_path)) as conn:
            household = svc.create_household(conn, "가상 대주 비공개", road_addr="가상 비공개길",
                                             mobile="010-0000-9711")
            foreign = svc.create_household(conn, "가상 다른 세대")
            first = svc.save_spirit(conn, household, name="가상회비대상 01", jesa_month=3, jesa_day=4)
            second = svc.save_spirit(conn, household, name="가상회비대상 02", jesa_month=3, jesa_day=5)
            third = svc.save_spirit(conn, household, name="가상회비 제외", jesa_month=3, jesa_day=5)
            foreign_spirit = svc.save_spirit(conn, foreign, name="가상회비대상 다른 달", jesa_month=4, jesa_day=6)
            event = svc.save_event(conn, year=2026, category="영가행사", name="가상 추모 회비", amount=20000)
            other_event = svc.save_event(conn, year=2026, category="영가행사", name="가상 범위 밖 행사", amount=90000)
            shared = svc.create_registration(conn, event, household, spirit_ids=(first, second), initial_amount=4000)
            direct = svc.create_registration(conn, event, household, spirit_ids=(second,), pledged=10000,
                                             initial_amount=3000)
            removed_payment = svc.add_payment(conn, direct, 2000)
            conn.execute("DELETE FROM registration_participant WHERE registration_id=?", (direct,))
            conn.execute("UPDATE ledger SET status='삭제' WHERE id=(SELECT ledger_id FROM payment WHERE id=?)",
                         (removed_payment,))
            deceased_outside = svc.create_registration(conn, event, household, spirit_ids=(third,), pledged=88000)
            head = svc.get_household(conn, household)["head_member_id"]
            family_only = svc.create_registration(conn, event, household, member_ids=(head,), pledged=77000)
            cancel = svc.create_registration(conn, event, household, spirit_ids=(first,), pledged=60000)
            conn.execute("UPDATE registration SET status='취소' WHERE id=?", (cancel,))
            wrong_house = svc.create_registration(conn, event, foreign, spirit_ids=(foreign_spirit,), pledged=99000)
            conn.execute("INSERT INTO registration_participant (registration_id, spirit_id) VALUES (?, ?)",
                         (wrong_house, first))
            svc.create_registration(conn, other_event, household, spirit_ids=(second,))
            snapshots = [tuple(row) for row in conn.execute("SELECT * FROM registration ORDER BY id")]

        scope = {"event": event, "q": "가상회비대상", "month": 3, "sort": "memorial"}
        directory_path = "/spirits?" + urlencode(scope)
        directory = self.get(directory_path, "회비현황 인쇄")
        self.assertIn('<form action="/spirits/dues" method="post">', directory)
        status, _, viewer_page = self.request(directory_path, headers=self.as_user("viewer"))
        self.assertEqual(status, HTTPStatus.OK)
        self.assertNotIn("회비현황 인쇄", viewer_page)
        self.assertEqual(self.request("/spirits/dues", scope, self.as_user("viewer"))[0], HTTPStatus.FORBIDDEN)
        self.assertEqual(self.request("/spirits/dues", scope, anonymous=True)[0], HTTPStatus.UNAUTHORIZED)
        status, headers, preview = self.request("/spirits/dues", scope, self.as_user("clerk"))
        self.assertEqual(status, HTTPStatus.OK)
        self.assertNotIn("Location", headers)
        article = preview.split("<article", 1)[1].split("</article>", 1)[0]
        for expected in ("가상 추모 회비", "2명", "2건", "30,000원", "7,000원", "23,000원",
                         "20,000원", "4,000원", "16,000원", "10,000원", "3,000원"):
            self.assertIn(expected, article)
        for excluded in ("가상 대주", "가상 비공개길", "010-0000-9711", "가상회비대상", "가상 범위 밖 행사",
                         "88,000원", "77,000원", "60,000원", "99,000원", "2,000원"):
            self.assertNotIn(excluded, article)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT * FROM registration ORDER BY id")], snapshots)

    def test_dues_empty_preview_and_back_keep_saved_search_and_format_preferences(self):
        with closing(db.connect(self.db_path)) as conn:
            spirit = svc.spirits(conn, 1)[0]
        location = self.submit("/spirits/presets", {
            "name": "가상 회비 인쇄 설정", "format": "lantern", "size": "large", "code": spirit["public_code"],
        }, "memorial-print-preset-saved")
        preset_id = location.split("?")[0].rsplit("/", 1)[-1]
        params = {"code": spirit["public_code"], "preset_id": preset_id, "q": spirit["name"], "sort": "name"}
        status, _, empty = self.request("/spirits/dues", params)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("선택한 영가에 연결된 유효한 접수가 없습니다.", empty)
        self.assertIn("data-print-button autofocus disabled", empty)
        self.assertIn('data-back-link', empty)
        status, _, restored = self.request("/spirits/dues", params | {"stage": "directory"})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("가상 회비 인쇄 설정", restored)
        self.assertIn('<option value="large" selected>', restored)
        self.assertIn(spirit["public_code"], restored)
