"""K26 49재 날짜 계산과 HTTP 업무 흐름."""

from contextlib import closing
import json
import unittest
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc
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
        self.path = f"{self.household}/spirit/{self.spirit_id}/49jae"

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

    def lane_audits(self):
        with self.connection() as conn:
            self.assertIsNone(auth.verify_audit_chain(conn))
            return conn.execute("SELECT * FROM audit_log WHERE action LIKE 'jae49.%' ORDER BY id").fetchall()

    def save(self, day=DEATH_DATE):
        return self.submit(self.path, {"death_date": day, "confirm": "1"}, "jae49-saved")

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
        status, headers, _ = self.request(self.path, {"death_date": DEATH_DATE, "confirm": "1"}, headers=clerk)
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
        creation, revision, retry = self.lane_audits()
        self.assertEqual({row["entity_id"] for row in (creation, revision, retry)}, {first["id"]})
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
        status, headers, _ = self.request(self.path + "/delete", {"confirm": "1"}, headers=self.as_user("clerk"))
        self.assertEqual((status, headers["Location"]), (303, self.path + "?notice=jae49-deleted"))
        self.assertEqual(self.state(), (None, []))
        self.assertEqual(self.spirit_death_date(), DEATH_DATE)
        self.assertEqual(self.request(self.path + "/print")[0], 404)
        self.assertEqual(self.request(self.path + "/delete", {"confirm": "1"})[0], 404)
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

    def test_49jae_rolls_back_create_revision_and_cancel_if_audit_fails(self):
        def check_failure(path, fields):
            before = (self.state(), self.spirit_death_date(), self.lane_audits())
            original_audit = auth.audit

            def fail_after_audit(conn, actor, action, *args):
                original_audit(conn, actor, action, *args)
                if action.startswith("jae49."):
                    raise svc.RuleError("가상 49재 저장 오류")

            with patch.object(auth, "audit", side_effect=fail_after_audit):
                status, _, body = self.request(path, fields)
            self.assertEqual(status, 422)
            self.assertIn("가상 49재 저장 오류", body)
            self.assertEqual((self.state(), self.spirit_death_date(),
                              [dict(row) for row in self.lane_audits()]),
                             (before[0], before[1], [dict(row) for row in before[2]]))

        check_failure(self.path, {"death_date": DEATH_DATE, "confirm": "1"})
        self.save()
        check_failure(self.path, {"death_date": REVISED_DATE, "confirm": "1"})
        check_failure(self.path + "/delete", {"confirm": "1"})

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
