"""K18 생전예수재·생전위패 HTTP regressions and walkthrough labels."""

from contextlib import closing
import json
from urllib.parse import urlencode
import unittest

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc


class LivingRiteTests(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        with self.connection() as conn:
            self.household_id = svc.create_household(conn, "가상서연등")
            self.head_id = svc.get_household(conn, self.household_id)["head_member_id"]
            self.family_id = svc.save_member(conn, self.household_id, name="가상하늘등", relation="배우자")
        self.new_path = f"/rites/new?household={self.household_id}"

    def connection(self):
        return closing(db.connect(self.db_path))

    def fields(self, **overrides):
        return {"member_id": self.family_id, "kind": "생전예수재", "calendar": "음", "leap_month": "1",
                "rite_y": 2025, "rite_m": 6, "rite_d": 12, "tablet_text": "", "memo": "", **overrides}

    def create_rite(self, **overrides):
        return self.submit(self.new_path, self.fields(**overrides), "rite-saved").split("?")[0]

    def record(self, path):
        with self.connection() as conn:
            return conn.execute("SELECT * FROM living_rite WHERE id = ?", (int(path.rsplit("/", 1)[1]),)).fetchone()

    def registration(self, conn, household_id, member_id):
        event = svc.events(conn, 2026, "일반행사")[0]
        return svc.create_registration(conn, event["id"], household_id, member_ids=[member_id])

    def test_rite_prefills_member_and_saves_both_kinds(self):
        with self.connection() as conn:
            registration_id = self.registration(conn, self.household_id, self.family_id)
        body = self.get(self.new_path, "생전예수재·위패 입력")
        self.assertIn(f'<option value="{self.head_id}" selected>가상서연등 · 본인</option>', body)
        self.assertIn(f'<option value="{self.family_id}">가상하늘등 · 배우자</option>', body)
        self.assertIn(f'<option value="{registration_id}">2026 · 정기 관음기도 · 접수', body)

        rite = self.create_rite(registration_id=registration_id)
        tablet = self.create_rite(member_id=self.head_id, kind="생전위패", calendar="양", leap_month=0, rite_y=2026)
        row = self.record(rite)
        self.assertEqual((row["household_id"], row["member_id"], row["registration_id"], row["patron_name"],
                          row["tablet_text"], row["status"]), (self.household_id, self.family_id, registration_id,
                                                               "가상하늘등", "가상하늘등 생전예수재", "접수"))
        self.assertIsNone(self.record(tablet)["registration_id"])
        self.assertEqual(self.record(tablet)["tablet_text"], "가상서연등 생전위패")
        for kind, year, included, excluded in (("생전예수재", 2025, rite, tablet), ("생전위패", 2026, tablet, rite)):
            body = self.get("/rites?" + urlencode({"kind": kind, "year": year}), "기록 목록")
            self.assertIn(f'href="{included}"', body)
            self.assertNotIn(f'href="{excluded}"', body)
        self.get("/rites?" + urlencode({"kind": "생전위패", "year": 2025}), "조건에 맞는 기록이 없습니다.")

    def test_rite_leap_month_only_for_lunar_and_date_validation(self):
        cases = (
            ({"calendar": "양"}, "윤달은 음력 날짜에만 선택할 수 있습니다."),
            ({"calendar": "양", "leap_month": 0, "rite_m": 2, "rite_d": 29}, "의식 날짜를 확인해 주세요."),
            ({"rite_d": 31}, "의식 일은(는) 1~30 범위로 입력해 주세요."),
            ({"leap_month": 2}, "윤달은(는) 0~1 범위로 입력해 주세요."),
            ({"rite_y": 2101}, "1,900~2,100 범위"),
        )
        for changes, error in cases:
            with self.subTest(changes=changes):
                status, _, body = self.request(self.new_path, self.fields(memo="가상 확인 자료", **changes))
                self.assertEqual(status, 422)
                self.assertIn(error, body)
                self.assertIn("가상 확인 자료", body)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM living_rite").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'rites.editor'").fetchone()[0], 0)
        solar = self.create_rite(calendar="양", leap_month=0, rite_y=2028, rite_m=2, rite_d=29)
        self.assertEqual(self.record(solar)["rite_d"], 29)
        lunar = self.create_rite()
        self.assertEqual((self.record(lunar)["calendar"], self.record(lunar)["leap_month"]), ("음", 1))

    def test_rite_edit_and_cancel_are_audited(self):
        clerk = self.as_user("clerk")
        status, headers, _ = self.request(self.new_path, self.fields(), headers=clerk)
        self.assertEqual(status, 303)
        path = headers["Location"].split("?")[0]
        rite_id = self.record(path)["id"]
        status, _, _ = self.request(path, self.fields(rite_d=13, memo="가상 비공개 비고"), headers=clerk)
        self.assertEqual(status, 303)
        self.assertEqual((self.record(path)["rite_d"], self.record(path)["memo"]), (13, "가상 비공개 비고"))
        self.assertEqual(self.request(path, {"intent": "cancel"}, headers=clerk)[0], 422)
        self.assertEqual(self.record(path)["status"], "접수")
        self.assertEqual(self.request(path, {"intent": "cancel", "confirm": "1"}, headers=clerk)[0], 303)
        self.assertEqual(self.record(path)["status"], "취소")
        self.assertEqual(self.request(path, self.fields(rite_d=14), headers=clerk)[0], 422)
        self.assertEqual(self.record(path)["rite_d"], 13)
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM audit_log WHERE action = 'rites.editor' AND entity_id = ? ORDER BY id",
                                (rite_id,)).fetchall()
            self.assertEqual([row["actor_id"] for row in rows], [self.user_ids["clerk"]] * 3)
            self.assertEqual([row["entity"] for row in rows], ["living_rite"] * 3)
            self.assertNotIn("가상", "".join(row["detail_json"] for row in rows))
            edit, cancel = (json.loads(row["detail_json"]) for row in rows[1:])
            self.assertEqual((edit["before"], edit["after"]), ({"rite_d": 12}, {"rite_d": 13}))
            self.assertEqual((cancel["before"], cancel["after"]), ({"status": "접수"}, {"status": "취소"}))
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_rite_delete_admin_only(self):
        path = self.create_rite()
        rite_id = self.record(path)["id"]
        viewer = self.as_user("viewer")
        status, _, body = self.request(path, headers=viewer)
        self.assertEqual(status, 200)
        self.assertNotIn("기록 삭제", body)
        self.assertNotIn("기록 취소", body)
        self.assertEqual(self.request(path, self.fields(), headers=viewer)[0], 403)
        for user in ("clerk", "viewer"):
            self.assertEqual(self.request(path + "/delete", {"confirm": "1"}, headers=self.as_user(user))[0], 403)
        self.assertEqual(self.request(path + "/delete", {})[0], 422)
        self.assertIsNotNone(self.record(path))
        self.assertEqual(self.submit(path + "/delete", {"confirm": "1"}, "rite-deleted"), "/rites?notice=rite-deleted")
        self.assertIsNone(self.record(path))
        self.assertEqual(self.request(path + "/print")[0], 404)
        self.assertNotEqual(self.create_rite(), path)
        self.assertEqual(self.request(path + "/print")[0], 404)
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM audit_log WHERE action = 'rites.remove' AND entity_id = ?",
                               (rite_id,)).fetchone()
            self.assertEqual(row["actor_id"], self.user_ids["admin"])
            self.assertEqual(json.loads(row["detail_json"])["before"]["status"], "접수")
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_rite_rejects_member_of_other_household(self):
        path = self.create_rite()
        with self.connection() as conn:
            other_id = svc.get_household(conn, 1)["head_member_id"]
            other_registration = self.registration(conn, 1, other_id)
        cases = (({"member_id": other_id}, "이 축원에 속한 대상 가족"),
                 ({"registration_id": other_registration}, "이 축원에 속한 행사 접수"))
        for target in (self.new_path, path):
            for changes, message in cases:
                with self.subTest(target=target, changes=changes):
                    status, _, body = self.request(target, self.fields(**changes))
                    self.assertEqual(status, 422)
                    self.assertIn(message, body)
        self.assertEqual(self.record(path)["member_id"], self.family_id)
        self.assertIsNone(self.record(path)["registration_id"])

    def test_rite_print_escapes_and_shows_seal_placeholder(self):
        with self.connection() as conn:
            member_id = svc.save_member(conn, self.household_id, name="가상 <img src=x>", relation="자녀")
        path = self.create_rite(member_id=member_id, tablet_text="<script>alert(1)</script>", memo="가상 비공개 비고")
        body = self.get(path + "/print", "생전예수재 접수표")
        for text in ("가상 &lt;img src=x&gt;", "&lt;script&gt;alert(1)&lt;/script&gt;",
                     "음력 윤달 2025년 6월 12일", "(직인)", 'class="print-stack"'):
            self.assertIn(text, body)
        for text in ("<img src=x>", "<script>alert(1)</script>", "가상 비공개 비고"):
            self.assertNotIn(text, body)
        self.submit(path, {"intent": "cancel", "confirm": "1"}, "rite-saved")
        canceled = self.get(path + "/print", '<strong class="void-watermark">취소</strong>')
        self.assertRegex(canceled, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")
        tablet = self.create_rite(kind="생전위패")
        self.get(tablet + "/print", "생전위패 기재표")

    def test_rite_preserves_patron_when_family_link_is_removed(self):
        path = self.create_rite()
        with self.connection() as conn:
            svc.save_member(conn, self.household_id, self.family_id, name="가상바다등")
        self.get(path + "/print", "가상하늘등 생전예수재")
        self.submit(path, self.fields(tablet_text=self.record(path)["tablet_text"]), "rite-saved")
        self.assertEqual(self.record(path)["tablet_text"], "가상바다등 생전예수재")
        with self.connection() as conn:
            svc.delete_member(conn, self.household_id, self.family_id)
        self.get(path, "가상바다등 (가족 연결 없음)")
        self.submit(path, self.fields(member_id="", rite_d=13), "rite-saved")
        row = self.record(path)
        self.assertIsNone(row["member_id"])
        self.assertEqual((row["patron_name"], row["rite_d"]), ("가상바다등", 13))
        self.submit(path, self.fields(member_id=self.head_id, tablet_text=row["tablet_text"]), "rite-saved")
        self.assertEqual(self.record(path)["tablet_text"], "가상서연등 생전예수재")

    def test_k18_walkthrough_labels_exist(self):
        from walkthroughs.scenarios.k18_rites import LABELS

        path = self.create_rite()
        fixture = {"household": self.household_id, "rite": path.rsplit("/", 1)[1]}
        self.assertTrue(LABELS)
        rendered = {}
        for template, label, role in LABELS:
            target = template.format(**fixture)
            with self.subTest(path=target, label=label):
                if target not in rendered:
                    status, _, body = self.request(target)
                    self.assertEqual(status, 200)
                    rendered[target] = FormHTML(body)
                parsed = rendered[target]
                if role:
                    self.assertIn(label, parsed.elements[role])
                else:
                    matches = [control for control in parsed.controls if parsed.labels[control.get("id")] == [label]]
                    self.assertEqual(len(matches), 1)


if __name__ == "__main__":
    unittest.main()
