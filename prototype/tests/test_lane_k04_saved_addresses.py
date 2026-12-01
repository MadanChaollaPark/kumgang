"""Saved house addresses can be reused without exposing household details."""

from contextlib import closing
import re
from urllib.parse import urlencode

from test_web import WebFixture, db, svc


LOOKUP = "/chukwon/road-addresses"


class SavedRoadAddressHTTP(WebFixture):
    in_process = True

    def lookup(self, query, headers=None, *, anonymous=False):
        return self.request(f"{LOOKUP}?{urlencode({'q': query})}", headers=headers, anonymous=anonymous)

    def test_local_pairs_are_deduplicated_and_pending_addresses_require_confirmation(self):
        road = "가상 조회로 <별관> 100"
        unknown_road = "가상 조회로 200"
        pending_road = "가상 조회로 300"
        legacy_road = "가상 조회로 400"
        with closing(db.connect(self.db_path)) as conn, conn:
            for name in ("가상한가족", "가상두가족"):
                svc.create_household(conn, name, zipcode="01234", road_addr=road,
                                     addr_detail="가상 상세주소", mobile="010-0000-9731")
            svc.create_household(conn, "가상 주소불명", zipcode="01234", road_addr=unknown_road, addr_unknown=True)
            pending = svc.create_household(conn, "가상 검토대상", zipcode="01234", road_addr=pending_road)
            legacy = svc.create_household(conn, "가상 과거주소", road_addr=legacy_road)
            svc.create_household(conn, "가상 빈주소", zipcode="01234")
            conn.execute("UPDATE household SET flags_review = 1 WHERE id = ?", (pending,))
            conn.execute("UPDATE household SET zipcode = '1234' WHERE id = ?", (legacy,))

        for query in ("  가상 조회로  ", "01234"):
            with self.subTest(query=query):
                status, headers, body = self.lookup(query, self.as_user("clerk"))
                self.assertEqual(status, 200)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(body.count('data-road-result-zip="01234"'), 1)
                self.assertIn("가상 조회로 &lt;별관&gt; 100 · 01234", body)
                self.assertNotIn(road, body)
                for omitted in (unknown_road, pending_road, legacy_road, "가상 상세주소", "가상한가족",
                                "가상두가족", "010-0000-9731"):
                    self.assertNotIn(omitted, body)

        household = f"/chukwon/{pending}"
        detail = self.get(household, "검토")
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', detail)[1]
        self.submit(f"{household}/flags/confirm", {"review_token": token}, "flags-reviewed")
        _, _, reviewed_body = self.lookup("01234")
        self.assertEqual(reviewed_body.count('data-road-result-zip="01234"'), 2)
        self.assertIn(pending_road, reviewed_body)
        self.assertNotIn(unknown_road, reviewed_body)

    def test_search_does_not_match_other_fields_and_checks_permissions(self):
        text = "가상 전용검색"
        with closing(db.connect(self.db_path)) as conn, conn:
            svc.create_household(conn, text, zipcode="04567", road_addr="가상 도로명 123", addr_detail=text)
        self.assertIn("저장 주소 찾기", self.get("/chukwon/new", "축원입력"))
        status, _, body = self.lookup(text)
        self.assertEqual(status, 200)
        self.assertIn("해당하는 저장 주소가 없습니다.", body)
        self.assertNotIn("가상 도로명 123", body)
        self.assertIn("가상 도로명 123", self.lookup("04567")[2])
        for malformed in ("", "0456", "０４５６７", "가" * 201):
            with self.subTest(malformed=malformed):
                self.assertEqual(self.lookup(malformed)[0], 422)
        viewer = self.as_user("viewer")
        self.assertNotIn("저장 주소 찾기", self.request("/chukwon/1", headers=viewer)[2])
        self.assertEqual(self.lookup("04567", viewer)[0], 403)
        self.assertEqual(self.lookup("04567", anonymous=True)[0], 303)

    def test_large_results_are_bounded(self):
        with closing(db.connect(self.db_path)) as conn, conn:
            for number in range(svc.SAVED_ROAD_ADDRESS_LIMIT + 2):
                svc.create_household(conn, f"가상 가족 {number}", zipcode="03999", road_addr=f"가상 한길 {number:02}")
        status, _, body = self.lookup("가상 한길")
        self.assertEqual(status, 200)
        self.assertEqual(body.count('data-road-result-zip="03999"'), svc.SAVED_ROAD_ADDRESS_LIMIT)
        self.assertIn("도로명을 더 입력하세요", body)
        self.assertNotIn(f"가상 한길 {svc.SAVED_ROAD_ADDRESS_LIMIT}", body)
