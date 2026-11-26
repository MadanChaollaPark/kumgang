"""K26 49재 날짜 계산과 HTTP 업무 흐름."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from html import escape
import json
import re
from threading import Barrier
import unittest
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc
from kumgang import maintenance
from kumgang.domains import jae49


DEATH_DATE = "2027-12-26"
DATES = ("2028-01-01", "2028-01-08", "2028-01-15", "2028-01-22", "2028-01-29", "2028-02-05", "2028-02-12")
REVISED_DATE = "2027-12-28"
REVISED_DATES = ("2028-01-03", "2028-01-10", "2028-01-17", "2028-01-24", "2028-01-31", "2028-02-07", "2028-02-14")
SPIRIT_NAME = "가상솔연꽃"


class MemorialDatesTests(unittest.TestCase):
    def test_49jae_dates_count_death_day_as_day_one(self):
        self.assertEqual(jae49.memorial_dates(DEATH_DATE), DATES)
        self.assertEqual(jae49.memorial_dates("2028-02-23"),
                         ("2028-02-29", "2028-03-07", "2028-03-14", "2028-03-21",
                          "2028-03-28", "2028-04-04", "2028-04-11"))
        self.assertEqual(jae49.memorial_dates("9999-11-13")[-1], "9999-12-31")


class MemorialPlanTests(WebFixture):
    in_process = True

    def setUp(self):
        super().setUp()
        with self.connection() as conn:
            self.household_id = svc.create_household(conn, "가상한연꽃")
            self.spirit_id = svc.save_spirit(conn, self.household_id, name=SPIRIT_NAME)
        self.household = f"/chukwon/{self.household_id}"
        self.editor = f"{self.household}/spirit/{self.spirit_id}"
        self.path = self.editor + "/49jae"

    def connection(self):
        return closing(db.connect(self.db_path))

    def state(self):
        with self.connection() as conn:
            plan = conn.execute("SELECT * FROM memorial_plan WHERE spirit_id = ?", (self.spirit_id,)).fetchone()
            rows = conn.execute("SELECT * FROM schedule WHERE memorial_plan_id = ? ORDER BY memorial_seq",
                                (plan["id"] if plan else None,)).fetchall()
            return (dict(plan) if plan else None, [dict(row) for row in rows])

    def spirit_death_date(self):
        with self.connection() as conn:
            return svc.get_spirit(conn, self.household_id, self.spirit_id)["death_date"]

    def stored_state(self):
        with self.connection() as conn:
            spirit = dict(svc.get_spirit(conn, self.household_id, self.spirit_id))
        return self.state(), spirit, self.lane_audits()

    def lane_audits(self):
        with self.connection() as conn:
            self.assertIsNone(auth.verify_audit_chain(conn))
            return conn.execute("SELECT * FROM audit_log WHERE action LIKE 'jae49.%' ORDER BY id").fetchall()

    def save(self, day=DEATH_DATE):
        return self.submit(self.path, self.preview_fields(day), "jae49-saved")

    def post_fields(self, body, path):
        match = re.search(fr'<form action="{re.escape(path)}" method="post"[^>]*>(.*?)</form>', body, re.S)
        self.assertIsNotNone(match)
        return dict(re.findall(r'<input name="([^"]+)" value="([^"]*)" type="hidden">', match[1]))

    def preview_fields(self, day=DEATH_DATE, *, headers=None):
        status, _, body = self.request(self.path + f"?death_date={day}", headers=headers)
        self.assertEqual(status, 200)
        return self.post_fields(body, self.path)

    def cancel_fields(self):
        body = self.get(self.path, "49재 일정 취소")
        return self.post_fields(body, self.path + "/delete")

    def test_49jae_preview_requires_confirmation_then_saves_seven_linked_schedules(self):
        self.get(self.path, "영가 기록의 별세일 미등록")
        preview = self.get(self.path + f"?death_date={DEATH_DATE}", "저장 전 일정 미리보기")
        self.assertIn("현지 운영 가정", preview)
        self.assertNotIn("저장된 확정 일정", preview)
        for day in DATES:
            self.assertIn(day, preview)
        self.assertEqual(self.request(self.path, {"death_date": DEATH_DATE})[0], 422)
        self.assertEqual(self.state(), (None, []))
        self.assertIsNone(self.spirit_death_date())
        self.assertEqual(self.lane_audits(), [])

        clerk = self.as_user("clerk")
        fields = self.preview_fields(headers=clerk)
        status, headers, _ = self.request(self.path, fields, headers=clerk)
        self.assertEqual((status, headers["Location"]), (303, self.path + "?notice=jae49-saved"))
        plan, rows = self.state()
        self.assertEqual((plan["death_date"], plan["rule"], self.spirit_death_date()),
                         (DEATH_DATE, jae49.RULE, DEATH_DATE))
        titles = [f"{SPIRIT_NAME} 영가 {rite}" for rite in
                  ("초재", "이재", "삼재", "사재", "오재", "육재", "칠칠재(49재)")]
        self.assertEqual([(r["memorial_plan_id"], r["memorial_seq"], r["category"], r["date"], r["title"])
                          for r in rows],
                         [(plan["id"], seq, "49재", day, title)
                          for seq, (day, title) in enumerate(zip(DATES, titles), 1)])
        body = self.get(self.path, "저장된 확정 일정")
        self.assertNotIn("저장 전 일정 미리보기", body)
        self.get("/schedule?month=2028-01", titles[0])
        self.get("/schedule?month=2028-02", titles[-1])
        printed = self.get(self.path + "/print", "49재 일정표 미리보기")
        for item in (SPIRIT_NAME, "(직인)", "저장된 확정 일정", "현지 운영 가정", *DATES):
            self.assertIn(item, printed)
        audit, = self.lane_audits()
        self.assertEqual((audit["action"], audit["actor_id"], audit["entity_id"]),
                         ("jae49.plan", self.user_ids["clerk"], plan["id"]))
        detail = json.loads(audit["detail_json"])
        self.assertNotIn(SPIRIT_NAME, audit["detail_json"])
        self.assertEqual(detail["after"]["schedule_count"], 7)
        self.assertTrue(detail["after"]["spirit_death_date_filled"])

    def test_49jae_clerk_name_correction_updates_calendar_and_print_for_saved_plan(self):
        self.save()
        plan, rows = self.state()
        with self.connection() as conn:
            standalone = conn.execute("INSERT INTO schedule (date, category, title) VALUES (?, '49재', ?)",
                                      (DATES[0], rows[0]["title"])).lastrowid
        clerk = self.as_user("clerk")
        name = "가상 <정정> & 연꽃"
        status, headers, _ = self.request(self.editor, {"name": name, "death_date": DEATH_DATE}, headers=clerk)
        self.assertEqual((status, headers["Location"]), (303, self.household + "?notice=spirit-saved#spirits"))

        printed_name = escape(name) + " 영가"
        printed = self.get(self.path + "/print", f"<strong>{printed_name}</strong>")
        self.assertNotIn(SPIRIT_NAME, printed)
        calendars = {month: self.get(f"/schedule?month={month}", "전체일정") for month in ("2028-01", "2028-02")}
        for row, rite in zip(rows, jae49.RITES):
            self.assertIn(f'<td>{row["date"]}</td>', printed)
            self.assertIn(f'<a href="/schedule/{row["id"]}">{printed_name} {rite}</a>', calendars[row["date"][:7]])
        self.assertIn(f'<a href="/schedule/{standalone}">{rows[0]["title"]}</a>', calendars["2028-01"])
        self.assertEqual(sum(calendar.count(SPIRIT_NAME) for calendar in calendars.values()), 1)
        with patch.object(db, "today", return_value=date.fromisoformat(DATES[0])):
            self.get("/", f'<a href="/schedule/{rows[0]["id"]}">{printed_name} 초재</a>')
        self.assertEqual(self.state(), (plan, rows))
        self.assertEqual(len(self.lane_audits()), 1)

    def test_49jae_open_plan_save_and_spirit_name_correction_can_run_concurrently(self):
        self.save()
        draft = self.preview_fields(REVISED_DATE)
        clerk = self.as_user("clerk")
        name = "가상 정정연꽃"
        start = Barrier(2, timeout=5)

        def submit(request):
            path, fields, headers = request
            start.wait()
            return self.request(path, fields, headers=headers)[0]

        requests = ((self.path, draft, None), (self.editor, {"name": name, "death_date": DEATH_DATE}, clerk))
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(submit, requests)), [303, 303])

        before_retry = self.stored_state()
        self.assertEqual(self.request(self.path, draft)[0], 409)
        self.assertEqual(self.stored_state(), before_retry)
        self.get(self.path + "/print", f"<strong>{name} 영가</strong>")
        for month, rites in (("2028-01", jae49.RITES[:5]), ("2028-02", jae49.RITES[5:])):
            body = self.get(f"/schedule?month={month}", "전체일정")
            self.assertNotIn(SPIRIT_NAME, body)
            for rite in rites:
                self.assertIn(f"{name} 영가 {rite}", body)

    def test_49jae_regenerate_after_death_date_change_keeps_one_plan(self):
        with self.connection() as conn:
            svc.save_spirit(conn, self.household_id, self.spirit_id, death_date=DEATH_DATE)
        body = self.get(self.path, "저장 전 일정 미리보기")
        self.assertIn(f'value="{DEATH_DATE}"', body)
        self.save()
        first, old_rows = self.state()
        preview = self.get(self.path + f"?death_date={REVISED_DATE}", "저장된 확정 일정")
        self.assertIn("저장 전 일정 미리보기", preview)
        self.assertIn(DATES[0], preview)
        self.assertIn(REVISED_DATES[0], preview)
        self.assertNotIn(REVISED_DATES[0], self.get(self.path + "/print", "저장된 확정 일정"))

        for _ in range(2):
            self.save(REVISED_DATE)
            updated, new_rows = self.state()
            self.assertEqual((updated["id"], updated["created_at"], updated["death_date"]),
                             (first["id"], first["created_at"], REVISED_DATE))
            self.assertEqual([r["id"] for r in new_rows], [r["id"] for r in old_rows])
            self.assertEqual(tuple(r["date"] for r in new_rows), REVISED_DATES)
        self.assertEqual(self.spirit_death_date(), DEATH_DATE)
        self.assertNotIn(DATES[0], self.get(self.path + "/print", REVISED_DATES[0]))
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM memorial_plan").fetchone()[0], 1)
        creation, revision, same_dates = self.lane_audits()
        self.assertEqual({row["entity_id"] for row in (creation, revision, same_dates)}, {first["id"]})
        detail = json.loads(revision["detail_json"])
        self.assertEqual((detail["before"]["death_date"], detail["after"]["death_date"]), (DEATH_DATE, REVISED_DATE))
        self.assertFalse(detail["after"]["spirit_death_date_filled"])

    def test_49jae_delete_removes_linked_schedules_and_is_audited(self):
        self.save()
        plan, rows = self.state()
        with self.connection() as conn:
            standalone = conn.execute("INSERT INTO schedule (date, title, category) VALUES (?, ?, '49재')",
                                      (DATES[0], "가상 독립 49재 일정")).lastrowid
        self.assertEqual(self.request(self.path + "/delete", {})[0], 422)
        self.assertEqual(self.state(), (plan, rows))
        clerk = self.as_user("clerk")
        _, _, body = self.request(self.path, headers=clerk)
        fields = self.post_fields(body, self.path + "/delete")
        status, headers, _ = self.request(self.path + "/delete", fields, headers=clerk)
        self.assertEqual((status, headers["Location"]), (303, self.path + "?notice=jae49-deleted"))
        self.assertEqual(self.state(), (None, []))
        self.assertEqual(self.spirit_death_date(), DEATH_DATE)
        self.assertEqual(self.request(self.path + "/print")[0], 404)
        status, _, body = self.request(self.path + "/delete", fields, headers=clerk)
        self.assertEqual(status, 409)
        self.assertIn("저장된 49재 일정이 없습니다.", body)
        self.get(self.path, "저장된 49재 일정이 없습니다.")
        with self.connection() as conn:
            self.assertEqual(svc.get_schedule(conn, standalone)["title"], "가상 독립 49재 일정")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM schedule WHERE memorial_plan_id = ?",
                                          (plan["id"],)).fetchone()[0], 0)
        _, audit = self.lane_audits()
        self.assertEqual((audit["action"], audit["actor_id"], audit["entity_id"]),
                         ("jae49.remove", self.user_ids["clerk"], plan["id"]))
        detail = json.loads(audit["detail_json"])
        self.assertEqual(detail["before"]["schedule_count"], 7)
        self.assertEqual(detail["related"], {"household": self.household_id, "spirit": self.spirit_id})

    def test_49jae_rejects_spirit_of_other_household(self):
        self.save()
        before = self.state()
        other = f"/chukwon/1/spirit/{self.spirit_id}/49jae"
        for suffix, fields in (("", None), ("?death_date=" + REVISED_DATE, None), ("/print", None),
                               ("", {"death_date": REVISED_DATE, "confirm": "1"}), ("/delete", {"confirm": "1"})):
            with self.subTest(suffix=suffix, fields=fields):
                status, _, body = self.request(other + suffix, fields)
                self.assertEqual(status, 404)
                self.assertNotIn(SPIRIT_NAME, body)
        self.assertEqual(self.state(), before)
        self.assertEqual(len(self.lane_audits()), 1)

    def test_49jae_rejects_invalid_dates_without_writes(self):
        for day in ("", "2027-02-29", "2027-13-01", "9999-11-14", "<가상>"):
            with self.subTest(day=day):
                status, _, body = self.request(self.path, {"death_date": day, "confirm": "1"})
                self.assertEqual(status, 422)
                self.assertIn("별세일", body)
        status, _, body = self.request(self.path + "?death_date=2027-02-29")
        self.assertEqual(status, 422)
        self.assertIn("별세일 날짜를 확인해 주세요.", body)
        self.assertNotIn("확정 저장", body)
        self.assertEqual(self.state(), (None, []))
        self.assertEqual(self.lane_audits(), [])

    def test_49jae_rolls_back_create_revision_rename_and_cancel_if_audit_fails(self):
        def check_failure(path, fields, expected_action):
            before = self.stored_state()
            original_audit = auth.audit

            def fail_after_audit(conn, actor, action, *args):
                original_audit(conn, actor, action, *args)
                if action == expected_action:
                    raise svc.RuleError("가상 49재 저장 오류")

            with patch.object(auth, "audit", side_effect=fail_after_audit):
                status, _, body = self.request(path, fields)
            self.assertEqual(status, 422)
            self.assertIn("가상 49재 저장 오류", body)
            self.assertEqual(self.stored_state(), before)

        check_failure(self.path, self.preview_fields(), "jae49.plan")
        self.save()
        check_failure(self.path, self.preview_fields(REVISED_DATE), "jae49.plan")
        check_failure(self.editor, {"name": "가상 정정연꽃"}, "spirit_editor")
        check_failure(self.path + "/delete", self.cancel_fields(), "jae49.remove")

    def test_49jae_stale_save_and_cancel_show_current_plan_and_preserve_draft(self):
        self.save()
        stale_save = self.preview_fields("2027-12-30")
        stale_cancel = self.cancel_fields()
        self.save(REVISED_DATE)
        before = self.stored_state()

        status, _, body = self.request(self.path, stale_save)
        self.assertEqual(status, 409)
        for text in (jae49.CONFLICT, "저장된 확정 일정", *REVISED_DATES, "저장 전 일정 미리보기",
                     "미리보기 기준 별세일 2027-12-30", "2028-02-16"):
            self.assertIn(text, body)
        refreshed = self.post_fields(body, self.path)
        self.assertEqual(refreshed["death_date"], stale_save["death_date"])
        self.assertNotEqual(refreshed["review_token"], stale_save["review_token"])
        status, _, body = self.request(self.path + "/delete", stale_cancel)
        self.assertEqual(status, 409)
        self.assertIn(jae49.CONFLICT, body)
        for day in REVISED_DATES:
            self.assertIn(day, body)
        self.assertEqual(self.stored_state(), before)

        self.submit(self.path, refreshed, "jae49-saved")
        before_replay = self.stored_state()
        self.assertEqual(self.request(self.path, refreshed)[0], 409)
        self.assertEqual(self.stored_state(), before_replay)

    def test_49jae_rejects_forms_after_plan_values_or_identity_cycle_back(self):
        with self.connection() as conn:
            svc.save_spirit(conn, self.household_id, self.spirit_id, death_date=DEATH_DATE)
        absent = self.preview_fields()
        self.save()
        first, _ = self.state()
        stale_save = self.preview_fields(REVISED_DATE)
        stale_cancel = self.cancel_fields()

        self.save(REVISED_DATE)
        self.save()
        after_value_cycle = self.stored_state()
        self.assertEqual(self.request(self.path, stale_save)[0], 409)
        self.assertEqual(self.request(self.path + "/delete", stale_cancel)[0], 409)
        self.assertEqual(self.stored_state(), after_value_cycle)

        applied_cancel = self.cancel_fields()
        self.submit(self.path + "/delete", applied_cancel, "jae49-deleted")
        after_cancel = self.stored_state()
        status, _, body = self.request(self.path, absent)
        self.assertEqual(status, 409)
        self.assertIn("저장된 49재 일정이 없습니다.", body)
        self.assertEqual(self.stored_state(), after_cancel)

        self.save()
        after_recreate = self.stored_state()
        recreated, rows = after_recreate[0]
        self.assertEqual(recreated["id"], first["id"])
        self.assertEqual(len(rows), 7)
        self.assertEqual(self.request(self.path, stale_save)[0], 409)
        self.assertEqual(self.request(self.path + "/delete", applied_cancel)[0], 409)
        self.assertEqual(self.stored_state(), after_recreate)

    def test_49jae_concurrent_first_saves_allow_one_write(self):
        clerk = self.as_user("clerk")
        drafts = ((self.preview_fields(), None), (self.preview_fields(REVISED_DATE, headers=clerk), clerk))
        start = Barrier(2, timeout=5)

        def submit(draft):
            fields, headers = draft
            start.wait()
            return self.request(self.path, fields, headers=headers)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, drafts))
        self.assertEqual(sorted(result[0] for result in results), [303, 409])
        winner = next(fields["death_date"] for (fields, _), result in zip(drafts, results) if result[0] == 303)
        plan, rows = self.state()
        self.assertEqual(plan["death_date"], winner)
        self.assertEqual(self.spirit_death_date(), winner)
        self.assertEqual(tuple(r["date"] for r in rows), jae49.memorial_dates(winner))
        self.assertEqual(len(self.lane_audits()), 1)

    def test_49jae_rejects_confirmation_without_the_reviewed_action_and_date(self):
        self.save()
        draft = self.preview_fields(REVISED_DATE)
        cancel = self.cancel_fields()
        before = self.stored_state()
        for path, fields in ((self.path, {"confirm": "1", "death_date": REVISED_DATE}),
                             (self.path, {**draft, "death_date": DEATH_DATE}),
                             (self.path, {**cancel, "death_date": REVISED_DATE}),
                             (self.path + "/delete", draft),
                             (self.path + "/delete", {"confirm": "1", "review_token": "가상"})):
            self.assertEqual(self.request(path, fields)[0], 409)
        self.assertEqual(self.stored_state(), before)

    def test_49jae_upgrade_preserves_schema7_plans_and_schedules(self):
        self.save()
        prior = self.state()
        with self.connection() as conn:
            conn.execute("DROP TRIGGER spirit_memorial_revision_insert")
            conn.execute("ALTER TABLE spirit DROP COLUMN memorial_revision")
            conn.execute("PRAGMA user_version = 7")
            self.assertEqual(maintenance.validate_snapshot(conn), 7)
            db.init(conn)
            revision = svc.get_spirit(conn, self.household_id, self.spirit_id)["memorial_revision"]
            self.assertTrue(revision)
            db.init(conn)
            self.assertEqual(svc.get_spirit(conn, self.household_id, self.spirit_id)["memorial_revision"], revision)
        self.assertEqual(self.state(), prior)
        self.save(REVISED_DATE)
        updated, rows = self.state()
        self.assertEqual(updated["id"], prior[0]["id"])
        self.assertEqual([r["id"] for r in rows], [r["id"] for r in prior[1]])

    def test_49jae_viewer_reads_and_linked_rows_reject_individual_changes(self):
        self.assertEqual(self.request(self.path, anonymous=True)[0], 303)
        self.assertEqual(self.request(self.path, {"confirm": "1"}, anonymous=True)[0], 401)
        self.save()
        before = self.state()
        viewer = self.as_user("viewer")
        status, _, body = self.request(self.path, headers=viewer)
        self.assertEqual(status, 200)
        self.assertIn("인쇄 미리보기", body)
        for label in ("일정 미리보기</button>", "확정 저장", "49재 일정 취소"):
            self.assertNotIn(label, body)
        self.assertEqual(self.request(self.path + "/print", headers=viewer)[0], 200)
        for suffix in ("", "/delete"):
            self.assertEqual(self.request(self.path + suffix, {"confirm": "1"}, headers=viewer)[0], 403)
        row_path = f'/schedule/{before[1][0]["id"]}'
        status, headers, _ = self.request(row_path)
        self.assertEqual((status, headers["Location"]), (303, self.path))
        self.assertEqual(self.request(row_path, {"date": REVISED_DATE, "title": "가상 변경", "category": "기타"})[0], 422)
        self.assertEqual(self.request(row_path + "/delete", {"confirm": "1"})[0], 422)
        self.assertEqual(self.state(), before)
        with self.connection() as conn:
            self.assertEqual([row["entity"] for row in conn.execute("""
                SELECT entity FROM audit_log WHERE action = 'access.denied' ORDER BY id
            """)], ["jae49.plan", "jae49.remove"])
        self.assertEqual(len(self.lane_audits()), 1)

    def test_49jae_legacy_values_render_and_partial_plan_can_be_repaired(self):
        with self.connection() as conn:
            conn.execute("UPDATE spirit SET death_date = ?, name = ? WHERE id = ?",
                         ("가상 날짜 미상 <기록>", "가상 <영가>", self.spirit_id))
        body = self.get(self.path, "가상 날짜 미상 &lt;기록&gt;")
        self.assertNotIn("저장 전 일정 미리보기", body)
        self.assertNotIn("가상 <영가>", body)
        self.save()
        self.assertEqual(self.spirit_death_date(), "가상 날짜 미상 <기록>")
        self.get(self.path + "/print", "가상 &lt;영가&gt;")
        with self.connection() as conn:
            conn.execute("UPDATE memorial_plan SET rule = 'legacy' WHERE spirit_id = ?", (self.spirit_id,))
            conn.execute("DELETE FROM schedule WHERE memorial_seq = 7")
        plan, rows = self.state()
        self.get(self.path, "저장된 일정 · 확인 필요")
        printed = self.get(self.path + "/print", "저장된 일정의 계산 기준을 확인해 주세요.")
        self.assertIn("미등록", printed)
        self.assertRegex(printed, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")
        self.save(REVISED_DATE)
        updated, repaired = self.state()
        self.assertEqual(updated["id"], plan["id"])
        self.assertEqual([r["id"] for r in repaired[:6]], [r["id"] for r in rows])
        self.assertEqual(tuple(r["date"] for r in repaired), REVISED_DATES)

    def test_k26_walkthrough_labels_exist(self):
        from walkthroughs.scenarios.k26_49jae import LABELS

        self.save()
        fixture = {"household": self.household_id, "spirit": self.spirit_id,
                   "draft_date": REVISED_DATE, "month": "2028-01"}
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
                    self.assertEqual(sum(parsed.labels[control.get("id")] == [label]
                                         for control in parsed.controls), 1)

if __name__ == "__main__":
    unittest.main()
