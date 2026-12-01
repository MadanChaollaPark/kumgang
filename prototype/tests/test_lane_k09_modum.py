"""K09 group settings, live saved searches, confirmation, and export."""

from contextlib import closing
import json
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from kumgang import maintenance, transfer
from test_web import WebFixture, db, svc


class ModumMigrationTests(unittest.TestCase):
    def test_existing_group_can_gain_a_saved_filter_without_changing_identity(self):
        with closing(db.connect(":memory:")) as conn:
            conn.executescript(db.SCHEMA)
            conn.execute("INSERT INTO modum (id, name) VALUES (23, '가상 기존 모듬')")
            conn.execute("PRAGMA user_version = 7")
            db.init(conn)
            group = svc.get_modum(conn, 23)
            self.assertEqual((group["name"], group["filter_json"]), ("가상 기존 모듬", ""))
            svc.save_modum_filters(conn, 23, {"address": "known"})
            self.assertEqual(svc.saved_modum_filters(conn, 23)["address"], "known")
        required = maintenance.required_columns()
        self.assertNotIn("filter_json", maintenance.snapshot_structure(14, required)[1]["modum"])
        self.assertIn("filter_json", maintenance.snapshot_structure(db.SCHEMA_VERSION, required)[1]["modum"])


class ModumHTTP(WebFixture):
    in_process = True

    def create_group(self, name):
        location = self.submit("/modum/settings/new", {"name": name}, "modum-saved")
        return int(parse_qs(urlsplit(location).query)["modum"][0])

    def preview(self, path, fields, headers=None):
        status, _, page = self.request(path, fields, headers)
        self.assertEqual(status, 200)
        self.assertIn("모듬 소속 변경 확인", page)
        token = page.split('name="review_token" value="', 1)[1].split('"', 1)[0]
        return {**fields, "review_token": token}, page

    def test_modum_create_rename_count_and_clear_are_group_scoped(self):
        group_id = self.create_group("가상 접수 모듬")
        group_path = f"/modum?modum={group_id}"
        metadata_path = f"/modum/settings/{group_id}"
        with closing(db.connect(self.db_path)) as conn, conn:
            households = conn.execute("SELECT id FROM household WHERE id IN (1, 2, 3) ORDER BY id").fetchall()
            self.assertEqual(len(households), 3)
            conn.executemany("UPDATE household SET road_addr = ?, addr_unknown = ? WHERE id = ?",
                             (("가상 우편 주소", 0, 1), ("가상 미확인 주소", 1, 2), ("", 0, 3)))
            other_before = svc.modum_household_ids(conn, 1)
            household_count = conn.execute("SELECT count(*) FROM household").fetchone()[0]
        self.get(metadata_path, "모듬 이름 바꾸기")
        rename = {"name": "가상 새 모듬명", "original_name": "가상 접수 모듬"}
        self.assertEqual(self.request(metadata_path, rename, self.as_user("clerk"))[0], 403)
        self.assertEqual(self.request(metadata_path, {**rename, "name": "공양 봉사"})[0], 422)
        self.get(self.submit(metadata_path, rename, "modum-saved"), "가상 새 모듬명")
        self.assertEqual(self.request(metadata_path, {**rename, "name": "오래된 요청"})[0], 422)

        add = {"group": group_id, "action": "add", "household_ids": [1, 2, 3]}
        confirmed, _ = self.preview(group_path, add)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.modum_household_ids(conn, group_id), set())
        self.get(self.submit(group_path, confirmed, "modum-changed"), "3세대의 모듬 소속을 변경했습니다.")
        with closing(db.connect(self.db_path)) as conn:
            stats = next(group for group in svc.modum_groups(conn) if group["id"] == group_id)
            self.assertEqual((stats["name"], stats["count"], stats["mailing_count"]), ("가상 새 모듬명", 3, 1))
        body = self.get(group_path, "우편물수")
        self.assertIn("<td>3세대</td><td>1건</td>", body)

        filtered = group_path + "&address=known"
        clear = {"group": group_id, "action": "clear"}
        confirmed, preview = self.preview(filtered, clear)
        self.assertIn("3세대", preview)
        self.assertEqual(self.request(filtered, confirmed, self.as_user("viewer"))[0], 403)
        self.get(self.submit(filtered, confirmed, "modum-changed"), "3세대의 모듬 소속을 변경했습니다.")
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.modum_household_ids(conn, group_id), set())
            self.assertEqual(svc.modum_household_ids(conn, 1), other_before)
            self.assertEqual(conn.execute("SELECT count(*) FROM household").fetchone()[0], household_count)

    def test_modum_saved_filters_requery_and_require_fresh_membership_review(self):
        group_id = self.create_group("가상 정기 주소 모듬")
        with closing(db.connect(self.db_path)) as conn, conn:
            conn.execute("""
                UPDATE member SET name = '가상반복검색' WHERE id IN (
                    SELECT head_member_id FROM household WHERE id IN (1, 2, 3, 4))
            """)
            conn.execute("UPDATE household SET kind = '비신도', road_addr = '가상 주소', addr_unknown = 0 WHERE id IN (1, 2, 3, 4)")
            conn.execute("UPDATE household SET addr_unknown = 1 WHERE id = 3")
            conn.execute("UPDATE household SET kind = '신도' WHERE id = 4")
        filters = {"q": "가상반복검색", "kind": "비신도", "address": "known"}
        search = "/modum?" + urlencode(filters)
        self.get(search, "검색 결과 · 2세대")
        saved = self.submit(search, {"action": "save-filter", "group": group_id}, "modum-filter-saved")
        self.get(saved, "검색 결과 · 2세대")
        self.get(f"/modum?preset={group_id}", "가상반복검색")

        fields = {"action": "add-matching", "group": group_id}
        first, _ = self.preview(search, fields)
        with closing(db.connect(self.db_path)) as conn, conn:
            conn.execute("UPDATE household SET addr_unknown = 0 WHERE id = 3")
        status, _, stale = self.request(search, first)
        self.assertEqual(status, 422)
        self.assertIn("다시 검토", stale)
        self.get(f"/modum?preset={group_id}", "검색 결과 · 3세대")
        confirmed, _ = self.preview(search, fields)
        self.submit(search, confirmed, "modum-changed")
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.modum_household_ids(conn, group_id), {1, 2, 3})
            audits = conn.execute("SELECT detail_json FROM audit_log WHERE entity = 'modum' AND entity_id = ?",
                                  (group_id,)).fetchall()
        self.assertTrue(any(json.loads(row[0]).get("related", {}).get("added") == [1, 2, 3] for row in audits))
        self.assertNotIn("가상반복검색", "".join(row[0] for row in audits))

    def test_modum_excel_is_group_only_and_uses_existing_contact_roles(self):
        group_id = self.create_group("가상 Excel 모듬")
        with closing(db.connect(self.db_path)) as conn:
            svc.set_modum_members(conn, group_id, [2, 3], "add")
            numbers = {row[0] for row in conn.execute("SELECT chukwon_no FROM household WHERE id IN (2, 3)")}
        path = f"/modum/{group_id}/export.xlsx"
        for role in ("admin", "clerk"):
            status, headers, payload = self.request_bytes(path, headers=self.as_user(role))
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], transfer.XLSX_TYPE)
            titles, *rows = transfer.read_xlsx(payload)
            id_col = titles.index("축원번호")
            self.assertEqual({row[id_col] for row in rows}, numbers)
            self.assertEqual(bool(transfer.MEMBER_CONTACT_HEADERS.intersection(titles)), role == "admin")
        self.assertEqual(self.request_bytes(path, headers=self.as_user("viewer"))[0], 403)
        self.assertEqual(self.request(f"/modum/{group_id + 9999}/export.xlsx")[0], 404)
        with closing(db.connect(self.db_path)) as conn:
            exports = conn.execute("SELECT entity_id FROM audit_log WHERE action = 'export.modum'").fetchall()
            self.assertEqual([row[0] for row in exports], [group_id, group_id])
