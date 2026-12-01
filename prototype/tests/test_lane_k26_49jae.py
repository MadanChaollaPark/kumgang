"""K26 날짜 계산과 영가별 일정의 저장, 정정, 출력 및 삭제를 검증한다."""

from contextlib import closing
from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
import json
import re
import unittest
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import PROTOTYPE, WebFixture, auth, db, svc

from kumgang import maintenance
from kumgang.domains import jae49


class WalkthroughHTML(FormHTML):
    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        name = dict(attrs).get("aria-label")
        if tag == "a" and name:
            self.elements["link"].append(name)


class CeremonyDatesTests(unittest.TestCase):
    def test_49jae_dates_count_death_day_as_day_one(self):
        self.assertEqual(jae49.ceremony_dates("2027-12-25"), (
            date(2027, 12, 31), date(2028, 1, 7), date(2028, 1, 14), date(2028, 1, 21),
            date(2028, 1, 28), date(2028, 2, 4), date(2028, 2, 11),
        ))
        self.assertEqual(jae49.ceremony_dates("2028-02-23")[0], date(2028, 2, 29))
        self.assertEqual(jae49.ceremony_dates("9999-11-13")[-1], date.max)


class MemorialPlanHTTPTests(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        with self.connection() as conn:
            self.household_id = svc.create_household(conn, "가상솔마루")
            self.spirit_id = svc.save_spirit(conn, self.household_id, name="가상달빛영가", death_date="2027-12-25")
        self.household_path = f"/chukwon/{self.household_id}"
        self.spirit_path = f"{self.household_path}/spirit/{self.spirit_id}"
        self.path = self.spirit_path + "/49jae"

    def connection(self):
        return closing(db.connect(self.db_path))

    def state(self):
        with self.connection() as conn:
            saved = jae49.saved_plan(conn, self.spirit_id)
            rows = conn.execute("SELECT * FROM schedule WHERE memorial_plan_id = ? ORDER BY memorial_seq",
                                (saved["id"],)).fetchall() if saved else []
            return (dict(saved) if saved else None), [dict(row) for row in rows]

    def audit_count(self):
        with self.connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]

    def reviewed_fields(self, day=None, *, user="admin"):
        query = self.path if day is None else f"{self.path}?death_date={day}"
        status, _, body = self.request(query, headers=self.as_user(user))
        self.assertEqual(status, 200, body)
        action = self.path + "/delete" if day is None else self.path
        form = re.search(rf'<form action="{re.escape(action)}" method="post"[^>]*>(.*?)</form>', body, re.DOTALL)
        self.assertIsNotNone(form, body)
        fields = dict(re.findall(r'<input name="([^"]+)" value="([^"]*)" type="hidden">', form[1]))
        self.assertRegex(fields["review_token"], r"^[0-9a-f]{64}$")
        return fields

    def save(self, day="2027-12-25"):
        return self.submit(self.path, self.reviewed_fields(day), "jae49-saved")

    def detail_fields(self, user="admin"):
        status, _, body = self.request(self.path, headers=self.as_user(user))
        self.assertEqual(status, 200, body)
        token = re.search(r'name="intent" value="details" type="hidden">'
                          r'<input name="review_token" value="([0-9a-f]{64})"', body)[1]
        return {"intent": "details", "review_token": token}

    def test_mourner_and_preparations_are_reviewed_escaped_and_keep_sequence_after_date_change(self):
        self.save()
        stored, schedules = self.state()
        first_id, last_id = schedules[0]["id"], schedules[-1]["id"]
        with self.connection() as conn:
            conn.execute("UPDATE schedule SET content = '가상 독립 메모', start_time = '09:30' WHERE id = ?", (first_id,))
        chief = "가상 상주 <확인>"
        preparation = "\n첫 줄 <표시> 🌿\n  둘째 줄"
        raw = {"chief_mourner": chief, "preparation_1": preparation.replace("\n", "\r\n"),
               "preparation_7": "가상 막재 준비"}
        viewer = self.as_user("viewer")
        self.assertNotIn("상주와 준비물 저장", self.request(self.path, headers=viewer)[2])
        self.assertEqual(self.request(self.path, {**self.detail_fields(), **raw}, viewer)[0], 403)
        clerk = self.as_user("clerk")
        review = self.detail_fields("clerk")
        self.assertEqual(self.request(self.path, {**review, **raw})[0], 409)
        bad = self.request(self.path, {**review, **raw, "preparation_1": "가" * 1001}, clerk)
        self.assertEqual(bad[0], 422)
        self.assertIn("각 재차의 준비물은 1,000자", bad[2])
        self.assertEqual(self.state()[0], stored)
        status, headers, _ = self.request(self.path, {**review, **raw}, clerk)
        self.assertEqual(status, 303)
        self.assertIn("notice=jae49-details-saved", headers["Location"])
        self.assertEqual(self.request(self.path, {**review, **raw}, clerk)[0], 409)
        plan, rows = self.state()
        self.assertEqual(plan["chief_mourner"], chief)
        self.assertEqual([row["memorial_preparation"] for row in rows], [preparation, "", "", "", "", "", "가상 막재 준비"])
        self.assertEqual((rows[0]["content"], rows[0]["start_time"]), ("가상 독립 메모", "09:30"))
        print_path = self.path + "/print"
        status, _, preview = self.request(print_path, headers=viewer)
        self.assertEqual(status, 200)
        self.assertIn("가상 상주 &lt;확인&gt;", preview)
        self.assertIn("\n첫 줄 &lt;표시&gt; 🌿\n  둘째 줄", preview)
        self.assertNotIn("가상 독립 메모", preview)
        self.assertNotIn("<표시>", preview)
        calendar = self.get("/schedule?month=2027-12", "가상 독립 메모")
        self.assertNotIn("첫 줄", calendar)
        self.assertNotIn("가상 상주", calendar)

        self.save("2028-02-23")
        moved, moved_rows = self.state()
        self.assertEqual(moved["chief_mourner"], chief)
        self.assertEqual((moved_rows[0]["id"], moved_rows[-1]["id"]), (first_id, last_id))
        self.assertEqual((moved_rows[0]["date"], moved_rows[-1]["date"]), ("2028-02-29", "2028-04-11"))
        self.assertEqual([row["memorial_preparation"] for row in moved_rows],
                         [row["memorial_preparation"] for row in rows])
        self.assertEqual(moved_rows[0]["content"], "가상 독립 메모")
        with self.connection() as conn:
            audit, = conn.execute("SELECT detail_json FROM audit_log WHERE detail_json LIKE '%chief_mourner%'").fetchall()
            self.assertNotIn(chief, audit[0])
            self.assertNotIn("첫 줄", audit[0])
            self.assertIn("schedule.memorial_preparation", json.loads(audit[0])["fields"])

    def test_restore_schema_24_preserves_existing_plan_calendar_memo_and_backup(self):
        self.save()
        plan, schedule = self.state()
        original = self.db_path.parent / "schema-24.db"
        restored = self.db_path.parent / "restored-plan.db"
        with self.connection() as source, closing(db.connect(original)) as snapshot:
            source.backup(snapshot)
            snapshot.execute("UPDATE schedule SET content = '가상 기존 메모', start_time = '11:30' WHERE id = ?",
                             (schedule[0]["id"],))
            snapshot.execute("ALTER TABLE schedule DROP COLUMN memorial_preparation")
            snapshot.execute("ALTER TABLE memorial_plan DROP COLUMN chief_mourner")
            snapshot.execute("PRAGMA user_version = 24")
            self.assertEqual(maintenance.validate_snapshot(snapshot), 24)
        original_bytes = original.read_bytes()
        maintenance.restore_database(restored, original, "admin", self.passwords["admin"])
        self.assertEqual(original.read_bytes(), original_bytes)
        with maintenance.open_readonly(restored) as conn:
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            restored_plan = jae49.saved_plan(conn, self.spirit_id)
            self.assertEqual((restored_plan["id"], restored_plan["death_date"], restored_plan["chief_mourner"]),
                             (plan["id"], plan["death_date"], ""))
            rows = jae49.linked_schedules(conn, plan["id"])
            self.assertEqual([(row["id"], row["date"]) for row in rows],
                             [(row["id"], row["date"]) for row in schedule])
            self.assertEqual([row["memorial_preparation"] for row in rows], [""] * 7)
            self.assertEqual((rows[0]["content"], rows[0]["start_time"]), ("가상 기존 메모", "11:30"))
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_49jae_preview_requires_confirmation_then_saves_seven_linked_schedules(self):
        with self.connection() as conn:
            conn.execute("UPDATE spirit SET death_date = NULL WHERE id = ?", (self.spirit_id,))
        self.get(self.path, 'name="death_date" value=""')
        preview = self.get(f"{self.path}?death_date=2027-12-25", "일곱 날짜 미리보기")
        self.assertIn('name="death_date" value="2027-12-25"', preview)
        self.assertIn("2027-12-31", preview)
        self.assertIn("2028-02-11", preview)
        self.assertEqual(self.request(self.path, {"death_date": "2027-12-25"})[0], 422)
        self.assertEqual(self.request(self.path, {"death_date": "2027-12-25", "confirm": "1"})[0], 409)
        self.assertEqual(self.request(self.path + "/print")[0], 404)
        self.assertEqual(self.state(), (None, []))
        with self.connection() as conn:
            self.assertIsNone(svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"])
        before_audit = self.audit_count()
        fields = self.reviewed_fields("2027-12-25")
        self.assertEqual(self.request(self.path, {**fields, "death_date": "2027-12-26"})[0], 409)
        self.assertEqual(self.request(self.path, {**fields, "review_token": "가상"})[0], 409)
        self.assertEqual(self.state(), (None, []))
        self.assertEqual(self.audit_count(), before_audit)
        self.get(self.save(), "49재 일정을 저장했습니다.")
        plan, rows = self.state()
        self.assertEqual((plan["death_date"], plan["rule"]), ("2027-12-25", jae49.RULE))
        self.assertEqual([row["memorial_seq"] for row in rows], list(range(1, 8)))
        self.assertEqual({row["memorial_plan_id"] for row in rows}, {plan["id"]})
        self.assertEqual({row["category"] for row in rows}, {"49재"})
        self.assertEqual([row["date"] for row in rows],
                         ["2027-12-31", "2028-01-07", "2028-01-14", "2028-01-21", "2028-01-28",
                          "2028-02-04", "2028-02-11"])
        self.assertEqual(rows[0]["title"], "가상달빛영가 영가 초재")
        self.assertEqual(rows[-1]["title"], "가상달빛영가 영가 칠칠재(49재)")
        self.get("/schedule?month=2028-02", rows[-1]["title"])
        self.get("/schedule/print?month=2028-02&day=2028-02-11&preset=week&ritual=1", rows[-1]["title"])
        self.assertEqual(self.state(), (plan, rows))
        with self.connection() as conn:
            self.assertEqual(svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"], plan["death_date"])
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'jae49.plan'").fetchall()
            self.assertEqual((audit["actor_id"], audit["entity"], audit["entity_id"]),
                             (self.user_ids["admin"], "memorial_plan", plan["id"]))
            detail = json.loads(audit["detail_json"])
            self.assertEqual(detail["related"],
                             {"household": self.household_id, "schedule_count": 7, "spirit": self.spirit_id})
            self.assertIn("spirit.death_date", detail["fields"])
            self.assertNotIn(plan["death_date"], audit["detail_json"])

    def test_49jae_regenerate_after_death_date_change_keeps_one_plan(self):
        self.save()
        plan, rows = self.state()
        with self.connection() as conn:
            conn.execute("UPDATE schedule SET start_time = '10:00', content = '가상 준비 메모' WHERE id = ?",
                         (rows[0]["id"],))
        draft = self.get(f"{self.path}?death_date=2028-02-23", "정정 저장")
        self.assertIn("2028-02-29", draft)
        self.assertIn("2027-12-31", self.get(self.path + "/print", "49재 일정표"))
        reviewed = self.reviewed_fields("2028-02-23")
        self.submit(self.path, reviewed, "jae49-saved")
        new_plan, new_rows = self.state()
        before_audit = self.audit_count()
        self.assertEqual(self.request(self.path, reviewed)[0], 409)
        self.assertEqual(self.state(), (new_plan, new_rows))
        self.assertEqual(self.audit_count(), before_audit)
        self.assertEqual(new_plan["id"], plan["id"])
        self.assertEqual(new_plan["created_at"], plan["created_at"])
        self.assertEqual(new_plan["death_date"], "2028-02-23")
        self.assertEqual([row["id"] for row in new_rows], [row["id"] for row in rows])
        self.assertEqual(new_rows[0]["date"], "2028-02-29")
        self.assertEqual(new_rows[-1]["date"], "2028-04-11")
        self.assertEqual((new_rows[0]["start_time"], new_rows[0]["content"]), ("10:00", "가상 준비 메모"))
        self.assertNotIn(rows[0]["title"], self.get("/schedule?month=2027-12", "일정관리"))
        with self.connection() as conn:
            self.assertEqual(svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"], new_plan["death_date"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM memorial_plan").fetchone()[0], 1)

    def test_49jae_delete_removes_linked_schedules_and_is_audited(self):
        self.save()
        plan, rows = self.state()
        with self.connection() as conn:
            other = svc.save_schedule(conn, date=rows[0]["date"], category="기타", title="가상 별도 일정")
        self.assertEqual(self.request(self.path + "/delete", {})[0], 422)
        self.assertEqual(len(self.state()[1]), 7)
        self.get(self.submit(self.path + "/delete", self.reviewed_fields(), "jae49-deleted"),
                 "49재 일정을 삭제했습니다.")
        self.assertEqual(self.state(), (None, []))
        self.assertEqual(self.request(self.path + "/print")[0], 404)
        with self.connection() as conn:
            ids = {row["id"] for row in svc.schedules(conn, "2027-12-31", "2028-02-11")}
            self.assertTrue(ids.isdisjoint({row["id"] for row in rows}))
            self.assertIn(other, ids)
            self.assertEqual(svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"], plan["death_date"])
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'jae49.remove'").fetchall()
            self.assertEqual((audit["actor_id"], audit["entity"], audit["entity_id"]),
                             (self.user_ids["admin"], "memorial_plan", plan["id"]))
            self.assertEqual(json.loads(audit["detail_json"])["related"]["schedule_count"], 7)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_49jae_rejects_spirit_of_other_household(self):
        self.save()
        mismatch = f"/chukwon/2/spirit/{self.spirit_id}/49jae"
        for path, fields in ((mismatch, None), (mismatch + "/print", None),
                             (mismatch, {"death_date": "2028-02-23", "confirm": "1"}),
                             (mismatch + "/delete", {"confirm": "1"})):
            with self.subTest(path=path, fields=fields):
                self.assertEqual(self.request(path, fields)[0], 404)
        self.assertEqual(len(self.state()[1]), 7)

    def test_49jae_rejects_invalid_dates_and_rolls_back_failed_audit(self):
        self.save()
        original = self.state()
        for day in ("", "2027-02-29", "9999-11-14", "2028-01-01' --"):
            with self.subTest(day=day):
                status, _, text = self.request(self.path, {"death_date": day, "confirm": "1"})
                self.assertEqual(status, 422)
                self.assertIn("별세일", text)
        reviewed = self.reviewed_fields("2028-02-23")
        with patch.object(auth, "audit", side_effect=svc.RuleError("가상 감사 기록 오류")):
            status, _, body = self.request(self.path, reviewed)
            self.assertEqual(status, 422)
            self.assertIn("가상 감사 기록 오류", body)
        self.assertEqual(self.state(), original)
        with self.connection() as conn:
            self.assertEqual(svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"], "2027-12-25")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'jae49.plan'").fetchone()[0], 1)

    def remove_schedule_outside_app(self, schedule_id):
        with self.connection() as conn, conn:
            conn.execute("DELETE FROM schedule WHERE id = ?", (schedule_id,))

    def test_49jae_reconfirms_after_core_spirit_edit_or_schedule_removal(self):
        self.save()
        self.submit(self.spirit_path, {"name": "가상달빛영가", "death_date": "2028-02-23"}, "spirit-saved")
        self.get(self.path, "정정 저장")
        self.assertEqual(self.request(self.path + "/print")[0], 422)
        self.save("2028-02-23")
        _, rows = self.state()
        # Round 10 contract: the calendar refuses to delete a plan-owned row.
        status, _, body = self.request(f'/schedule/{rows[0]["id"]}/delete', {})
        self.assertEqual(status, 422)
        self.assertIn("49재 일정 화면", body)
        self.assertEqual(self.state()[1], rows)
        # A row removed outside the app (legacy file or manual repair) still forces reconfirmation.
        self.remove_schedule_outside_app(rows[0]["id"])
        status, _, body = self.request(self.path + "/print")
        self.assertEqual(status, 422)
        button_html = body.split('data-print-button', 1)[1].split(">", 1)[0]
        self.assertIn("disabled", button_html)
        self.save("2028-02-23")
        self.get(self.path + "/print", "2028-02-29")
        self.assertEqual([row["id"] for row in self.state()[1][1:]], [row["id"] for row in rows[1:]])

    def test_k26_stale_plan_confirmation_rejected_after_death_date_change(self):
        self.save()
        original = self.state()
        reviewed = self.reviewed_fields("2028-02-23")
        self.submit(self.spirit_path, {"name": "가상달빛영가", "death_date": "2028-02-24"}, "spirit-saved")
        before_audit = self.audit_count()

        status, _, body = self.request(self.path, reviewed)
        self.assertEqual(status, 409, body)
        self.assertIn("49재 일정 다시 검토", body)
        self.assertEqual(self.state(), original)
        self.assertEqual(self.audit_count(), before_audit)
        with self.connection() as conn:
            self.assertEqual(svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"], "2028-02-24")

        self.save("2028-02-24")
        plan, rows = self.state()
        self.assertEqual(plan["id"], original[0]["id"])
        self.assertEqual(plan["death_date"], "2028-02-24")
        self.assertEqual((rows[0]["date"], rows[-1]["date"]), ("2028-03-01", "2028-04-12"))

    def test_k26_stale_delete_confirmation_rejected_after_schedule_change(self):
        self.save()
        reviewed = self.reviewed_fields()
        _, rows = self.state()
        first = rows[0]
        fields = {key: first[key] for key in ("date", "category", "title", "start_time")}
        self.submit(f'/schedule/{first["id"]}', {**fields, "content": "가상 새 메모"}, "schedule-saved")
        current = self.state()
        before_audit = self.audit_count()

        status, _, body = self.request(self.path + "/delete", reviewed)
        self.assertEqual(status, 409, body)
        self.assertIn("49재 일정 다시 검토", body)
        self.assertEqual(self.state(), current)
        self.assertEqual(self.audit_count(), before_audit)
        self.submit(self.path + "/delete", self.reviewed_fields(), "jae49-deleted")
        self.assertEqual(self.state(), (None, []))

    def test_k26_calendar_edit_keeps_49jae_category_and_print(self):
        self.save()
        plan, rows = self.state()
        first = rows[0]
        path = f'/schedule/{first["id"]}'
        fields = {"date": first["date"], "title": first["title"], "category": "49재",
                  "start_time": "09:30", "content": "가상 초재 준비 메모"}
        location = self.submit(path, fields, "schedule-saved")
        self.assertIn("month=2027-12", location)
        listing = FormHTML(self.get(location, "일정을 저장했습니다."))
        self.assertIn(fields["content"], listing.elements["cell"])
        self.assertIn("49재", listing.elements["cell"])
        edited = (plan, [{**first, "start_time": "09:30", "content": fields["content"]}, *rows[1:]])
        self.assertEqual(self.state(), edited)

        before_audit = self.audit_count()
        for key, value in (("category", "기타"), ("date", "2028-01-01"), ("title", "가상 바뀐 제목")):
            with self.subTest(locked_field=key):
                status, _, body = self.request(path, {**fields, key: value, "content": "가상 덮어쓰기"})
                self.assertEqual(status, 422, body)
                self.assertIn("49재 일정 화면", body)
        status, _, body = self.request(path + "/delete", {})
        self.assertEqual(status, 422, body)
        self.assertIn("49재 일정 화면", body)
        self.assertEqual(self.state(), edited)
        self.assertEqual(self.audit_count(), before_audit)
        with self.connection() as conn:
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'schedule_editor'").fetchall()
            self.assertEqual((audit["actor_id"], audit["entity"], audit["entity_id"]),
                             (self.user_ids["admin"], "schedule", first["id"]))
            self.assertEqual(json.loads(audit["detail_json"])["fields"], ["content", "start_time"])
            self.assertIsNone(auth.verify_audit_chain(conn))

        printed = FormHTML(self.get(self.path + "/print", "49재 일정표"))
        self.assertIn("인쇄", printed.elements["button"])
        self.assertEqual(printed.elements["cell"][1::4],
                         ["2027-12-31", "2028-01-07", "2028-01-14", "2028-01-21", "2028-01-28",
                          "2028-02-04", "2028-02-11"])

    def test_k26_spirit_and_household_delete_blocked_while_plan_exists(self):
        self.save()
        original = self.state()
        before_audit = self.audit_count()
        for path, record in ((self.spirit_path, "영가는"), (self.household_path, "축원은")):
            with self.subTest(path=path):
                status, _, body = self.request(path + "/delete", {"confirm": "1"})
                self.assertEqual(status, 422, body)
                self.assertIn(f"49재 일정이 있는 {record} 삭제할 수 없습니다.", body)
                self.assertEqual(self.state(), original)
                self.assertEqual(self.audit_count(), before_audit)
                self.get(path, "가상달빛영가")

        self.submit(self.path + "/delete", self.reviewed_fields(), "jae49-deleted")
        self.submit(self.spirit_path + "/delete", {"confirm": "1"}, "spirit-deleted")
        self.submit(self.household_path + "/delete", {"confirm": "1"}, "household-deleted")
        self.assertEqual(self.request(self.household_path)[0], 404)

    def test_49jae_allows_clerk_save_and_viewer_print_and_escapes_name(self):
        with self.connection() as conn:
            conn.execute("UPDATE spirit SET name = ? WHERE id = ?", ("가상 <img src=x>", self.spirit_id))
        fields = self.reviewed_fields("2027-12-25", user="clerk")
        self.assertEqual(self.request(self.path, fields, headers=self.as_user("clerk"))[0], 303)
        viewer = self.as_user("viewer")
        status, _, body = self.request(self.path, headers=viewer)
        self.assertEqual(status, 200)
        self.assertNotIn("49재 일정 삭제", body)
        status, _, printed = self.request(self.path + "/print", headers=viewer)
        self.assertEqual(status, 200)
        self.assertIn("가상 &lt;img src=x&gt;", printed)
        self.assertNotIn("<img src=x>", printed)
        self.assertEqual(self.request(self.path, fields, headers=viewer)[0], 403)
        self.assertEqual(self.request(self.path + "/delete", {"confirm": "1"}, headers=viewer)[0], 403)
        with self.connection() as conn:
            audits = conn.execute("""
                SELECT action, actor_id FROM audit_log WHERE action IN ('jae49.plan', 'access.denied') ORDER BY id
            """).fetchall()
            self.assertEqual([tuple(row) for row in audits], [("jae49.plan", self.user_ids["clerk"]),
                             ("access.denied", self.user_ids["viewer"]), ("access.denied", self.user_ids["viewer"])])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_k26_walkthrough_labels_exist(self):
        source = PROTOTYPE.parent / "walkthroughs/scenarios/k26_49jae.py"
        spec = spec_from_file_location("k26_49jae", source)
        scenario = module_from_spec(spec)
        spec.loader.exec_module(scenario)
        initial = WalkthroughHTML(self.get(self.path, "49재 일정"))
        self.save()
        _, rows = self.state()
        edits = {"household": self.household_id, "spirit": self.spirit_id, "name": "가상달빛영가",
                 "schedule": rows[0]["id"]}
        pages = {self.path + "#preview": initial}
        for path, label, role in scenario.LABELS:
            path, label = path.format(**edits), label.format(**edits)
            with self.subTest(path=path, label=label):
                if path not in pages:
                    pages[path] = WalkthroughHTML(self.get(path, "<main"))
                page = pages[path]
                if role:
                    self.assertIn(label, page.elements[role])
                else:
                    controls = [control for control in page.controls if page.labels[control.get("id")] == [label]]
                    self.assertEqual(len(controls), 1)


if __name__ == "__main__":
    unittest.main()
