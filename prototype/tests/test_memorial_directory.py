from contextlib import closing
from http import HTTPStatus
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
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 22)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM memorial_print_preset").fetchone()[0], 0)
            self.assertEqual(dict(svc.spirits(conn, 1)[0]), spirit)
