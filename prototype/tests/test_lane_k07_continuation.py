"""Workplace and family-note search plus reviewed household continuation."""

from contextlib import closing
import json
import re
from urllib.parse import urlencode, urlsplit

from test_round3 import FormHTML
from test_web import WebFixture, db, svc


class HouseholdContinuationHTTP(WebFixture):
    in_process = True

    def test_household_search_matches_workplace_and_family_note_without_changing_other_fields(self):
        with closing(db.connect(self.db_path)) as conn:
            first = svc.create_household(conn, "가상 직장 검색 대상", workplace="가상 연꽃 회관",
                                         workplace_address="가상 열린길 7")
            second = svc.create_household(conn, "가상 메모 검색 대상", memo="가상 연꽃 회관")
            svc.save_member(conn, first, name="가상 다른 가족", relation="자녀", family_note="확인 · 연꽃 모임")
            svc.save_member(conn, second, name="가상 다른 가족", relation="자녀", family_note="다른 안내")

            for phrase in ("가상 연꽃", "가상 열린길"):
                self.assertEqual([row["id"] for row in svc.search_households(conn, phrase, "직장")], [first])
            self.assertEqual(svc.search_households(conn, "연꽃 모임", "가족 비고"), [])
        workplace = "/chukwon?" + urlencode({"q": "가상 연꽃", "field": "직장"})
        notes = "/chukwon?" + urlencode({"q": "연꽃 모임", "field": "가족 비고", "partial": 1})
        for path in (workplace, notes):
            page = self.get(path, "가상 직장 검색 대상")
            self.assertNotIn("가상 메모 검색 대상", page)
            self.assertNotIn("확인 · 연꽃 모임", page)

    def prepare_source(self):
        with closing(db.connect(self.db_path)) as conn:
            paid = conn.execute("SELECT * FROM payment WHERE household_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
            self.assertIsNotNone(paid)
            household = paid["household_id"]
            svc.update_household(conn, household, workplace="가상 기존 근무처", road_addr="가상 기존 주소",
                                 area_code="031", sms_ok=1)
            family = svc.save_member(conn, household, name="가상 새 세대 기준 가족", relation="자녀",
                                     mobile="010-0000-7001", family_note="가상 가족 내부 비고")
            return household, family

    def draft(self, household, member):
        fields = {"source_household": household, "source_member": member}
        path = "/chukwon/new?" + urlencode(fields)
        member_page = self.get(f"/chukwon/{household}/member/{member}", "새 축원 초안")
        self.assertIn(path.replace("&", "&amp;"), member_page)
        draft = self.get(path, "별도 축원 저장")
        for key in ("continuation_nonce", "continuation_review"):
            fields[key] = re.search(rf'name="{key}" value="([0-9a-f]+)"', draft)[1]
        return {**fields, "head_name": "가상 새 세대 기준 가족", "mobile": "010-0000-7001", "kind": "신도"}, draft

    @staticmethod
    def linked_records(conn):
        return {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")]
                for table in ("registration", "payment", "ledger", "receipt")}

    def test_reviewed_household_continuation_creates_once_and_preserves_source_records(self):
        household, member = self.prepare_source()
        with closing(db.connect(self.db_path)) as conn:
            original = dict(svc.get_household(conn, household))
            family = dict(svc.get_member(conn, household, member))
            links = self.linked_records(conn)
            count_before = conn.execute("SELECT count(*) FROM household").fetchone()[0]

        fields, draft = self.draft(household, member)
        controls = {control["name"]: control for control in FormHTML(draft).controls if "name" in control}
        self.assertEqual((controls["head_name"]["value"], controls["mobile"]["value"]), (family["name"], family["mobile"]))
        self.assertNotIn("checked", controls["sms_ok"])
        for key in ("road_addr", "area_code", "workplace"):
            self.assertFalse(controls[key].get("value"))
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM household").fetchone()[0], count_before)

        destination = self.submit("/chukwon/new", {**fields, "road_addr": "가상 새 주소"}, "household-saved")
        new_id = int(urlsplit(destination).path.rsplit("/", 1)[1])
        self.assertNotEqual(new_id, household)
        status, _, retry = self.request("/chukwon/new", fields)
        self.assertEqual(status, 422)
        self.assertIn("이미 저장했습니다", retry)
        with closing(db.connect(self.db_path)) as conn:
            record = svc.get_household(conn, new_id)
            self.assertEqual((record["head_name"], record["road_addr"], record["mobile"], record["sms_ok"]),
                             (family["name"], "가상 새 주소", family["mobile"], 0))
            self.assertNotEqual(record["head_member_id"], member)
            self.assertEqual(svc.get_member(conn, new_id, record["head_member_id"])["family_note"], "")
            self.assertEqual(dict(svc.get_household(conn, household)), original)
            self.assertEqual(dict(svc.get_member(conn, household, member)), family)
            self.assertEqual(self.linked_records(conn), links)
            self.assertEqual(conn.execute("SELECT count(*) FROM household").fetchone()[0], count_before + 1)
            details = conn.execute("SELECT detail_json FROM audit_log WHERE action = 'household_new' AND entity_id = ?",
                                   (new_id,)).fetchone()
            related = json.loads(details[0])["related"]
            self.assertEqual((related["source_household"], related["source_member"]), (household, member))

    def test_household_continuation_rejects_stale_review_wrong_household_and_viewer(self):
        household, member = self.prepare_source()
        fields, _ = self.draft(household, member)
        with closing(db.connect(self.db_path)) as conn:
            other = conn.execute("SELECT id FROM household WHERE id <> ? LIMIT 1", (household,)).fetchone()[0]
            svc.save_member(conn, household, member, mobile="010-0000-7002")
            before = conn.execute("SELECT count(*) FROM household").fetchone()[0]
        status, _, response = self.request("/chukwon/new", fields)
        self.assertEqual(status, 422)
        self.assertIn("기준 가족 정보가 바뀌었습니다", response)
        self.assertEqual(self.request("/chukwon/new", {**fields, "source_household": other})[0], 404)
        viewer = self.as_user("viewer")
        self.assertNotIn("새 축원 초안", self.request(f"/chukwon/{household}/member/{member}", headers=viewer)[2])
        self.assertEqual(self.request("/chukwon/new", fields, viewer)[0], 403)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM household").fetchone()[0], before)
