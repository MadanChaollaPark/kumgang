from contextlib import closing
from http import HTTPStatus
from urllib.parse import urlencode

from test_web import WebFixture, db, svc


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
