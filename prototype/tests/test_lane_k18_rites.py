"""K18 생전예수재·생전위패 HTTP regressions and walkthrough labels."""

from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
import json
import re
from urllib.parse import urlencode
import unittest

from test_round3 import FormHTML
from test_web import PROTOTYPE, WebFixture, auth, db, svc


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
        return self.submit(self.new_path, self.save_fields(self.new_path, **overrides), "rite-saved").split("?")[0]

    def record(self, path):
        with self.connection() as conn:
            return conn.execute("SELECT * FROM living_rite WHERE id = ?", (int(path.rsplit("/", 1)[1]),)).fetchone()

    def review_fields(self, path, *, action="cancel", headers=None):
        status, _, body = self.request(path, headers=headers)
        self.assertEqual(status, 200)
        prefix = {
            "save": r'<form action="[^"]+"[^>]*class="form-grid"[^>]*>',
            "cancel": r'name="intent" value="cancel"[^>]*>',
            "delete": r'<form action="[^"]+/delete"[^>]*>',
        }[action]
        match = re.search(prefix + r'<input name="review_token" value="([0-9a-f]{64})"', body)
        self.assertIsNotNone(match)
        result = {"review_token": match[1]}
        return {**result, "intent": "cancel"} if action == "cancel" else result

    def save_fields(self, path, *, headers=None, **overrides):
        return {**self.review_fields(path, action="save", headers=headers), **self.fields(**overrides)}

    def audit_count(self):
        with self.connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]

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
                status, _, body = self.request(self.new_path, self.save_fields(self.new_path, memo="가상 확인 자료", **changes))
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
        status, headers, _ = self.request(self.new_path, self.save_fields(self.new_path, headers=clerk), headers=clerk)
        self.assertEqual(status, 303)
        path = headers["Location"].split("?")[0]
        rite_id = self.record(path)["id"]
        edit = self.save_fields(path, headers=clerk, rite_d=13, memo="가상 비공개 비고")
        status, _, _ = self.request(path, edit, headers=clerk)
        self.assertEqual(status, 303)
        self.assertEqual((self.record(path)["rite_d"], self.record(path)["memo"]), (13, "가상 비공개 비고"))
        self.assertEqual(self.request(path, {"intent": "cancel"}, headers=clerk)[0], 422)
        self.assertEqual(self.record(path)["status"], "접수")
        self.assertEqual(self.request(path, self.review_fields(path, headers=clerk), headers=clerk)[0], 303)
        self.assertEqual(self.record(path)["status"], "취소")
        self.assertEqual(self.request(path, {**edit, "rite_d": 14}, headers=clerk)[0], 409)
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

    def test_k18_patron_change_keeps_custom_inscription(self):
        custom = "가상 연꽃 추원 문구"
        path = self.create_rite(tablet_text=custom)
        self.submit(path, self.save_fields(path, member_id=self.head_id, tablet_text=custom), "rite-saved")
        saved = self.record(path)
        self.assertEqual((saved["member_id"], saved["patron_name"], saved["tablet_text"]),
                         (self.head_id, "가상서연등", custom))
        self.get(path + "/print", custom)

        self.submit(path, self.save_fields(path, member_id=self.family_id, tablet_text=""), "rite-saved")
        generated = "가상하늘등 생전예수재"
        self.assertEqual(self.record(path)["tablet_text"], generated)
        self.submit(path, self.save_fields(path, member_id=self.head_id, kind="생전위패",
                                           tablet_text=generated), "rite-saved")
        self.assertEqual(self.record(path)["tablet_text"], "가상서연등 생전위패")

    def test_k18_stale_cancel_confirmation_rejected_after_rite_edit(self):
        path = self.create_rite()
        clerk = self.as_user("clerk")
        reviewed = self.review_fields(path, headers=clerk)
        self.submit(path, self.save_fields(path, rite_d=13, memo="가상 정정"), "rite-saved")
        before_audit = self.audit_count()
        before_record = dict(self.record(path))
        status, _, body = self.request(path, reviewed, headers=clerk)
        self.assertEqual(status, 409)
        self.assertIn("현재 기록을 다시 확인해 주세요.", body)
        self.assertIn("음력 윤달 2025년 6월 13일", body)
        self.assertEqual(dict(self.record(path)), before_record)
        self.assertEqual(self.audit_count(), before_audit)
        updated_review = self.review_fields(path, headers=clerk)
        self.assertNotEqual(reviewed, updated_review)
        self.assertEqual(self.request(path, updated_review, headers=clerk)[0], 303)
        self.assertEqual(self.record(path)["status"], "취소")
        self.assertEqual(self.audit_count(), before_audit + 1)

    def test_k18_stale_rite_confirmation_rejected_after_household_change(self):
        path = self.create_rite()
        clerk = self.as_user("clerk")
        cases = (
            (self.new_path, self.save_fields(self.new_path, headers=clerk), clerk),
            (path, self.save_fields(path, headers=clerk, rite_d=13), clerk),
            (path, self.review_fields(path, headers=clerk), clerk),
            (path + "/delete", self.review_fields(path, action="delete"), None),
        )
        self.submit(f"/chukwon/{self.household_id}", {
            "head_name": "가상서연등", "kind": "신도", "road_addr": "가상시 새연꽃로 18",
        }, "household-saved")
        before_record = dict(self.record(path))
        before_audit = self.audit_count()
        for target, reviewed, headers in cases:
            with self.subTest(target=target, intent=reviewed.get("intent")):
                status, _, body = self.request(target, reviewed, headers=headers)
                self.assertEqual(status, 409)
                self.assertIn("현재 기록을 다시 확인해 주세요.", body)
        self.assertEqual(dict(self.record(path)), before_record)
        self.assertEqual(self.audit_count(), before_audit)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM living_rite").fetchone()[0], 1)
        updated = self.save_fields(path, headers=clerk, rite_d=13)
        self.assertEqual(self.request(path, updated, headers=clerk)[0], 303)
        self.assertEqual(self.record(path)["rite_d"], 13)

    def test_k18_cancelled_rites_excluded_from_active_list_and_print(self):
        canceled = self.create_rite()
        active = self.create_rite(member_id=self.head_id)
        self.submit(canceled, self.review_fields(canceled), "rite-saved")
        for query in ("", "?" + urlencode({"status": "접수", "kind": "생전예수재", "year": 2025})):
            listing = self.get("/rites" + query, "기록 목록")
            self.assertIn(f'href="{active}"', listing)
            self.assertIn(f'href="{active}/print"', listing)
            self.assertNotIn(f'href="{canceled}"', listing)
            self.assertNotIn(f'href="{canceled}/print"', listing)
        history = self.get("/rites?" + urlencode({"status": "취소"}), "기록 목록")
        self.assertIn(f'href="{canceled}"', history)
        self.assertNotIn(f'href="{canceled}/print"', history)
        self.assertNotIn(f'href="{active}"', history)
        self.get(canceled, "가상하늘등")
        preview = self.get(canceled + "/print", 'class="print-stack no-print"')
        self.assertRegex(preview, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")
        for text in ("가상하늘등", "생전예수재 접수표", "(직인)"):
            self.assertNotIn(text, preview)
        self.get(active + "/print", "가상서연등 생전예수재")

    def test_k18_household_delete_blocked_while_rite_exists(self):
        path = self.create_rite(kind="생전위패")
        household_path = f"/chukwon/{self.household_id}"
        self.assertIn(f'href="{household_path}">축원 보기</a>', self.get(path, "축원 보기"))
        for rite_status in ("접수", "취소"):
            with self.subTest(rite_status=rite_status):
                if rite_status == "취소":
                    self.submit(path, self.review_fields(path), "rite-saved")
                before_record = dict(self.record(path))
                before_audit = self.audit_count()
                status, _, body = self.request(household_path + "/delete", {})
                self.assertEqual(status, 422)
                self.assertIn("생전예수재·위패 기록이 있는 축원은 삭제할 수 없습니다.", body)
                self.assertEqual(dict(self.record(path)), before_record)
                self.assertEqual(self.audit_count(), before_audit)
                self.get(household_path, "가상서연등")
        self.submit(path + "/delete", self.review_fields(path, action="delete"), "rite-deleted")
        self.submit(household_path + "/delete", {}, "household-deleted")
        self.assertEqual(self.request(household_path)[0], 404)

    def test_rite_delete_admin_only(self):
        path = self.create_rite()
        rite_id = self.record(path)["id"]
        reviewed = self.review_fields(path, action="delete")
        viewer = self.as_user("viewer")
        status, _, body = self.request(path, headers=viewer)
        self.assertEqual(status, 200)
        self.assertNotIn("기록 삭제", body)
        self.assertNotIn("기록 취소", body)
        self.assertEqual(self.request(path, self.fields(), headers=viewer)[0], 403)
        for user in ("clerk", "viewer"):
            self.assertEqual(self.request(path + "/delete", reviewed, headers=self.as_user(user))[0], 403)
        self.assertEqual(self.request(path + "/delete", {})[0], 422)
        self.submit(path, self.save_fields(path, memo="가상 정정"), "rite-saved")
        before_record = dict(self.record(path))
        before_audit = self.audit_count()
        self.assertEqual(self.request(path + "/delete", reviewed)[0], 409)
        self.assertEqual(dict(self.record(path)), before_record)
        self.assertEqual(self.audit_count(), before_audit)
        self.assertEqual(self.submit(path + "/delete", self.review_fields(path, action="delete"), "rite-deleted"),
                         "/rites?notice=rite-deleted")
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
                    status, _, body = self.request(target, self.save_fields(target, **changes))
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
        self.submit(path, self.review_fields(path), "rite-saved")
        canceled = self.get(path + "/print", '<strong class="void-watermark">취소</strong>')
        self.assertRegex(canceled, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")
        tablet = self.create_rite(kind="생전위패")
        self.get(tablet + "/print", "생전위패 기재표")

    def test_rite_preserves_patron_when_family_link_is_removed(self):
        path = self.create_rite()
        with self.connection() as conn:
            svc.save_member(conn, self.household_id, self.family_id, name="가상바다등")
        self.get(path + "/print", "가상하늘등 생전예수재")
        self.submit(path, self.save_fields(path, tablet_text=self.record(path)["tablet_text"]), "rite-saved")
        self.assertEqual(self.record(path)["tablet_text"], "가상바다등 생전예수재")
        with self.connection() as conn:
            svc.delete_member(conn, self.household_id, self.family_id)
        for target, label in ((self.new_path, "대상 가족 선택"), (path, "가상바다등 (가족 연결 없음)")):
            self.assertNotIn(f'<option value="{self.family_id}"', self.get(target, label))
            status, _, body = self.request(target, self.save_fields(target))
            self.assertEqual(status, 422)
            self.assertIn("이 축원에 속한 대상 가족을 선택해 주세요.", body)
        self.submit(path, self.save_fields(path, member_id="", rite_d=13), "rite-saved")
        row = self.record(path)
        self.assertIsNone(row["member_id"])
        self.assertEqual((row["patron_name"], row["rite_d"]), ("가상바다등", 13))
        self.submit(path, self.save_fields(path, member_id=self.head_id, tablet_text=row["tablet_text"]), "rite-saved")
        self.assertEqual(self.record(path)["tablet_text"], "가상서연등 생전예수재")

    def test_k18_removed_member_excluded_from_rite_lookup_and_tablet(self):
        inscription = "가상하늘등 님 생전위패"
        path = self.create_rite(kind="생전위패", tablet_text=inscription)
        self.get(path + "/print", inscription)
        active = self.create_rite(member_id=self.head_id, kind="생전위패")
        self.submit(f"/chukwon/{self.household_id}/member/{self.family_id}/delete", {}, "member-deleted")

        for target in (self.new_path, path):
            with self.subTest(target=target):
                lookup = FormHTML(self.get(target, "대상 가족"))
                self.assertNotIn("가상하늘등 · 배우자", lookup.elements["option"])
                self.assertIn("가상서연등 · 본인", lookup.elements["option"])
                status, _, body = self.request(target, self.save_fields(target, kind="생전위패"))
                self.assertEqual(status, 422)
                self.assertIn("이 축원에 속한 대상 가족을 선택해 주세요.", body)
        listing = self.get("/rites", "기록 목록")
        self.assertIn(f'href="{active}/print"', listing)
        self.assertNotIn(f'href="{path}"', listing)
        history = self.get("/rites?" + urlencode({"status": "가족 연결 없음"}), "기록 목록")
        self.assertIn(f'href="{path}"', history)
        self.assertNotIn(f'href="{path}/print"', history)
        self.assertEqual(self.record(path)["tablet_text"], inscription)
        preview = self.get(path + "/print", "대상 가족을 선택한 뒤 인쇄해 주세요.")
        self.assertNotIn("가상하늘등", preview)
        self.assertNotIn("생전위패 기재표", preview)
        self.assertRegex(preview, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")

        self.submit(path, self.save_fields(path, member_id=self.head_id, kind="생전위패",
                                          tablet_text=""), "rite-saved")
        preview = self.get(path + "/print", "가상서연등 생전위패")
        self.assertNotIn("가상하늘등", preview)

    def test_k18_walkthrough_labels_exist(self):
        scenario_path = PROTOTYPE.parent / "walkthroughs/scenarios/k18_rites.py"
        spec = spec_from_file_location("k18_rites", scenario_path)
        scenario = module_from_spec(spec)
        spec.loader.exec_module(scenario)

        path = self.create_rite()
        fixture = {"household": self.household_id, "rite": path.rsplit("/", 1)[1]}
        self.assertTrue(scenario.LABELS)
        rendered = {}
        for template, label, role in scenario.LABELS:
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
