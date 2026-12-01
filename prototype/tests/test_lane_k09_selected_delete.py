"""Selected Modum deletion rechecks identity, permissions, and related records."""

from contextlib import closing
import json
import re
from urllib.parse import urlencode

from test_web import WebFixture, auth, db, svc
from kumgang import modum_deletion


class SelectedModumDeleteHTTP(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        with closing(db.connect(self.db_path)) as conn:
            self.group = svc.save_modum(conn, "가상 삭제 범위")
            self.other_group = svc.save_modum(conn, "가상 별도 모듬")
            self.first = self.household_in(conn, "가상 선택 첫 축원")
            self.second = self.household_in(conn, "가상 선택 둘째 축원")
            self.unselected = self.household_in(conn, "가상 선택 미체크")
            self.in_other_group = self.household_in(conn, "가상 선택 다른 모듬", self.other_group)
            self.filtered = self.household_in(conn, "가상 조건 밖")
        query = urlencode({"modum": self.group, "q": "가상 선택"})
        self.path = f"{modum_deletion.PATH}?{query}"
        self.list_path = f"/modum?{query}"

    def household_in(self, conn, name, group=None):
        household = svc.create_household(conn, name, mobile="010-0000-7580")
        svc.set_modum_members(conn, group or self.group, [household], "add")
        return household

    def fields(self, *ids, stage="review"):
        return {"household_ids": list(ids), "stage": stage, "scope": "selected"}

    def preview(self, *ids):
        fields = self.fields(*ids)
        status, _, body = self.request(self.path, fields)
        self.assertEqual(status, 200, body)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', body)[1]
        return {**fields, "stage": "confirm", "review_token": token}, body

    def retained(self):
        with closing(db.connect(self.db_path)) as conn:
            return {row[0] for row in conn.execute("SELECT id FROM household")}

    def test_permissions_scope_selection_and_audit(self):
        initial = self.retained()
        controls = self.get(self.list_path, "지정축원 일괄삭제")
        self.assertIn(f'formaction="{self.path.replace("&", "&amp;")}"', controls)
        self.assertIn('for="modum-filter-group"', controls)
        self.assertIn('for="modum-change-group"', controls)
        self.assertEqual(self.request(self.path)[0], 405)
        for role in ("clerk", "viewer"):
            user = self.as_user(role)
            self.assertNotIn("지정축원 일괄삭제", self.request(self.list_path, headers=user)[2])
            self.assertEqual(self.request(self.path, self.fields(self.first), user)[0], 403)
        for invalid in (self.fields(), self.fields(self.first, self.in_other_group), self.fields(self.filtered),
                        {**self.fields(self.first), "scope": "all"}):
            self.assertEqual(self.request(self.path, invalid)[0], 422)
        self.assertEqual(self.request(self.path, self.fields(self.first, stage="confirm"))[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            svc.save_member(conn, self.first, name="가상 선택 가족", relation="자녀")
            svc.save_spirit(conn, self.first, name="가상 선택 미연결 영가")
        reviewed, preview = self.preview(self.second, self.first)
        self.assertIn("영구 삭제 확정", preview)
        self.assertIn("가상 선택 첫 축원", preview)
        self.assertIn("가상 선택 둘째 축원", preview)
        self.assertNotIn("가상 선택 미체크", preview)
        self.assertNotIn("가상 선택 다른 모듬", preview)
        self.assertEqual(initial, self.retained())
        different_session = {"Cookie": self.login_as("admin")}
        self.assertEqual(self.request(self.path, reviewed, different_session)[0], 409)
        self.assertEqual(self.request(self.path, {**reviewed, "household_ids": [self.first, self.unselected]})[0], 409)
        self.assertEqual(self.request(self.path + "&" + urlencode({"kind": "신도"}), reviewed)[0], 409)
        location = self.submit(self.path, reviewed, "modum-households-deleted")
        self.get(location, "선택한 축원 2세대를 삭제했습니다.")
        self.assertEqual(self.retained(), initial - {self.first, self.second})
        self.assertEqual(self.request(self.path, reviewed)[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            selected = conn.execute("SELECT * FROM audit_log WHERE action = 'modum_delete_households'").fetchall()
            self.assertEqual(len(selected), 1)
            detail = json.loads(selected[0]["detail_json"])
            self.assertEqual(detail, {"route": "modum_delete_households", "fields": ["deleted"],
                                      "related": {"deleted": [self.first, self.second]}})
            self.assertEqual(svc.modum_household_ids(conn, self.group), {self.unselected, self.filtered})
            self.assertEqual(svc.modum_household_ids(conn, self.other_group), {self.in_other_group})

    def test_changed_family_membership_and_late_registration_require_new_review(self):
        initial = self.retained()
        reviewed, _ = self.preview(self.first, self.second)
        with closing(db.connect(self.db_path)) as conn:
            svc.save_member(conn, self.first, name="가상 새 가족", relation="자녀")
        self.assertEqual(self.request(self.path, reviewed)[0], 409)
        reviewed, _ = self.preview(self.first, self.second)
        with closing(db.connect(self.db_path)) as conn:
            svc.set_modum_members(conn, self.other_group, [self.second], "add")
        self.assertEqual(self.request(self.path, reviewed)[0], 409)
        reviewed, _ = self.preview(self.first, self.second)
        with closing(db.connect(self.db_path)) as conn:
            event = svc.save_event(conn, year=2027, category="일반행사", name="가상 삭제 역사")
            head = svc.get_household(conn, self.second)["head_member_id"]
            reg = svc.create_registration(conn, event, self.second, member_ids=(head,))
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (reg,))
        self.assertEqual(self.request(self.path, reviewed)[0], 409)
        self.assertEqual(self.retained(), initial)
        status, _, preview = self.request(self.path, self.fields(self.first, self.second))
        self.assertEqual(status, 422)
        self.assertIn("취소를 포함한 행사 접수 이력", preview)
        self.assertNotIn("영구 삭제 확정", preview)

    def test_protected_current_and_cleared_source_history_blocks_whole_batch(self):
        with closing(db.connect(self.db_path)) as conn:
            protected = {kind: self.household_in(conn, f"가상 선택 {kind}") for kind in
                         ("paid", "ledger", "receipt", "rite", "plan", "unlink", "removed", "source", "historical",
                          "intake_history")}
            now = db.now().isoformat()
            event = svc.save_event(conn, year=2027, category="일반행사", name="가상 납부 보존", amount=1000)
            head = svc.get_household(conn, protected["paid"])["head_member_id"]
            registration = svc.create_registration(conn, event, protected["paid"], member_ids=(head,))
            svc.add_payment(conn, registration, 1000, paid_on="2027-05-03")
            svc.add_ledger(conn, household_id=protected["ledger"], tx_date="2027-05-03", direction="수입",
                           account_id=svc.account_for_payment(conn, "일반행사"), amount=3000)
            conn.execute("""
                INSERT INTO receipt (receipt_no, household_id, donor_name, issued_on, year, total, voided_at)
                VALUES ('fake-voided', ?, '가상 발급', '2027-05-03', 2027, 1000, ?)
            """, (protected["receipt"], now))
            conn.execute("""
                INSERT INTO living_rite (household_id, kind, patron_name, calendar, rite_y, rite_m, rite_d, created_at, updated_at)
                VALUES (?, '생전위패', '가상 의식', '양', 2027, 5, 3, ?, ?)
            """, (protected["rite"], now, now))
            spirit = svc.save_spirit(conn, protected["plan"], name="가상 49재 영가")
            conn.execute("""
                INSERT INTO memorial_plan (spirit_id, death_date, rule, created_at, updated_at)
                VALUES (?, '2027-05-03', 'solar_death_day_one', ?, ?)
            """, (spirit, now, now))
            source = "a" * 64
            conn.execute("INSERT INTO memorial_archive VALUES (?, 'fixture', 'fixture', 'fixture', ?, 1)", (source, now))
            conn.execute("INSERT INTO memorial_archive_row VALUES (?, 1, '{}')", (source,))
            actor = auth.get_user(conn, self.user_ids["admin"])
            for key in ("unlink", "removed"):
                spirit = svc.save_spirit(conn, protected[key], name="가상 기록 연결 영가")
                code = svc.get_spirit(conn, protected[key], spirit)["public_code"]
                link_id = conn.execute("""
                    INSERT INTO memorial_archive_link (digest, row_number, column_name, public_code, created_at, removed_at)
                    VALUES (?, 1, '가상 열', ?, ?, ?)
                """, (source, code, now, now)).lastrowid
                auth.audit(conn, actor, "memorial_archive.link", "memorial_archive_link", link_id, {"spirit_id": spirit})
                if key == "removed":
                    svc.delete_spirit(conn, protected[key], spirit)
                    auth.audit(conn, actor, "remove_spirit", "spirit", spirit, {"related": {"household": protected[key]}})
            auth.audit(conn, actor, "archive_household", "household", protected["source"],
                       {"related": {"digest": source, "row": 1}})
            auth.audit(conn, actor, "rites.remove", "living_rite", 90000,
                       {"related": {"household": protected["historical"]}})
            auth.audit(conn, actor, "intake", "registration", 90000,
                       {"related": {"household": protected["intake_history"]}})
        initial = self.retained()
        reasons = ("납부 기록", "납부 기록", "기부금영수증", "생전예수재", "49재 일정", "위패 연결", "위패 연결",
                   "원본 자료 이관", "위패 연결", "행사 접수 이력")
        for (kind, household), reason in zip(protected.items(), reasons):
            with self.subTest(kind=kind):
                status, _, page = self.request(self.path, self.fields(self.first, household))
                self.assertEqual(status, 422, page)
                self.assertIn(reason, page)
                self.assertNotIn("영구 삭제 확정", page)
        self.assertEqual(self.retained(), initial)

    def test_storage_failure_rolls_back_earlier_selected_household(self):
        initial = self.retained()
        reviewed, _ = self.preview(self.first, self.second)
        with closing(db.connect(self.db_path)) as conn:
            conn.execute(f"""
                CREATE TRIGGER fixture_deletion_failure BEFORE DELETE ON household
                WHEN OLD.id = {self.second} BEGIN SELECT RAISE(ABORT, 'fixture'); END
            """)
        status, _, page = self.request(self.path, reviewed)
        self.assertEqual(status, 409)
        self.assertIn("선택한 축원은 모두 유지됩니다", page)
        self.assertEqual(self.retained(), initial)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit_log WHERE action = 'modum_delete_households'").fetchone()[0], 0)
