"""Memorial anniversary calendar choices and non-mutating occurrence lookup."""

from contextlib import closing
from datetime import date
from importlib.util import find_spec
import re
import sys
import unittest
from unittest.mock import patch

from kumgang import maintenance
from test_web import WebFixture, db, svc


class MemorialCalendarTests(unittest.TestCase):
    def test_memorial_calendar_upgrade_preserves_unknown_legacy_day_and_sponsor(self):
        with closing(db.connect(":memory:")) as conn:
            conn.executescript(db.SCHEMA)
            conn.execute("""
                INSERT INTO household (id, chukwon_no, kind, created_on)
                VALUES (11, '000011', '신도', '2026-01-01')
            """)
            conn.execute("""
                INSERT INTO member (id, household_id, name, relation, calendar, ord)
                VALUES (21, 11, '가상 복위', '본인', '양', 1)
            """)
            conn.execute("""
                INSERT INTO spirit (id, household_id, name, bokwi_member_id, death_date, jesa_month, jesa_day, ord)
                VALUES (31, 11, '가상 과거 영가', 21, '2025-11-22', 2, 31, 1)
            """)
            conn.execute("PRAGMA user_version = 7")
            db.init(conn)
            svc.save_spirit(conn, 11, 31, bongwan="가상 본관 변경")
            row = svc.get_spirit(conn, 11, 31)
            self.assertEqual(tuple(row[key] for key in ("bokwi_member_id", "death_date", "jesa_month", "jesa_day",
                                                        "jesa_calendar", "jesa_leap_month")),
                             (21, "2025-11-22", 2, 31, "", 0))
            with self.assertRaisesRegex(svc.RuleError, "월과 일 범위"):
                svc.save_spirit(conn, 11, 31, jesa_calendar="양")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        required = maintenance.required_columns()
        self.assertTrue(set(db.JESA_COLUMNS).isdisjoint(maintenance.snapshot_structure(18, required)[1]["spirit"]))
        self.assertTrue(set(db.JESA_COLUMNS).issubset(maintenance.snapshot_structure(db.SCHEMA_VERSION, required)[1]["spirit"]))

    def test_memorial_calendar_unknown_and_missing_lunar_library_do_not_guess(self):
        result, message = svc.jesa_occurrence(2028, 2, 29, "")
        self.assertIsNone(result)
        self.assertIn("달력", message)
        with patch.dict(sys.modules, {"korean_lunar_calendar": None}):
            self.assertEqual(svc.jesa_occurrence(2028, 2, 29, "양"), (date(2028, 2, 29), ""))
            self.assertIsNone(svc.jesa_occurrence(2027, 2, 29, "양")[0])
            result, message = svc.jesa_occurrence(2023, 2, 1, "음", True)
            self.assertIsNone(result)
            self.assertIn("환산을 사용할 수 없습니다", message)

    @unittest.skipUnless(find_spec("korean_lunar_calendar"), "optional Korean calendar data are unavailable")
    def test_memorial_calendar_library_distinguishes_regular_and_leap_month_and_bounds(self):
        self.assertEqual(svc.jesa_occurrence(2023, 2, 1, "음", True), (date(2023, 3, 22), ""))
        self.assertEqual(svc.jesa_occurrence(2023, 2, 1, "음", False), (date(2023, 2, 20), ""))
        self.assertIsNone(svc.jesa_occurrence(2024, 2, 1, "음", True)[0])
        self.assertIn("범위", svc.jesa_occurrence(2051, 2, 1, "음")[1])


class MemorialCalendarHTTP(WebFixture):
    in_process = True

    def test_memorial_calendar_form_enforces_day_ranges_and_preserves_49jae_and_sponsor(self):
        with closing(db.connect(self.db_path)) as conn:
            sponsor = svc.get_household(conn, 1)["head_member_id"]
        common = {"name": "가상 제사 영가", "death_date": "2027-12-25", "bokwi_member_id": sponsor}
        new_path = "/chukwon/1/spirit/new"
        invalid = (
            {"jesa_calendar": "양", "jesa_month": 2, "jesa_day": 30},
            {"jesa_calendar": "음", "jesa_month": 3, "jesa_day": 31},
            {"jesa_calendar": "", "jesa_month": 4, "jesa_day": 31},
            {"jesa_calendar": "양", "jesa_month": 2, "jesa_day": 29, "jesa_leap_month": 1},
            {"jesa_calendar": "음", "jesa_month": 2, "jesa_day": ""},
        )
        for fields in invalid:
            with self.subTest(fields=fields):
                self.assertEqual(self.request(new_path, {**common, **fields})[0], 422)
        self.submit(new_path, {**common, "jesa_calendar": "양", "jesa_month": 2, "jesa_day": 29}, "spirit-saved")
        with closing(db.connect(self.db_path)) as conn:
            spirit = next(row for row in svc.spirits(conn, 1) if row["name"] == common["name"])
        spirit_id = spirit["id"]
        path = f"/chukwon/1/spirit/{spirit_id}"
        self.get("/chukwon/1", "양력 2월 29일")
        self.get(path + "?occurrence_year=2028", "양력 2028-02-29")
        self.get(path + "?occurrence_year=2027", "해당 연도에 이 양력 날짜가 없습니다.")
        plan = path + "/49jae"
        preview = self.get(plan + "?death_date=2027-12-25", "일곱 날짜 미리보기")
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', preview)[1]
        self.submit(plan, {"death_date": "2027-12-25", "confirm": 1, "review_token": token}, "jae49-saved")

        def linked(conn):
            plan_row = conn.execute("SELECT * FROM memorial_plan WHERE spirit_id = ?", (spirit_id,)).fetchone()
            schedules = conn.execute("SELECT * FROM schedule WHERE memorial_plan_id = ? ORDER BY memorial_seq",
                                     (plan_row["id"],)).fetchall()
            return tuple(plan_row), [tuple(row) for row in schedules]

        with closing(db.connect(self.db_path)) as conn:
            before = linked(conn)
        self.assertEqual(len(before[1]), 7)
        self.submit(path, {"jesa_calendar": "음", "jesa_month": 2, "jesa_day": 1, "jesa_leap_month": 1}, "spirit-saved")
        self.get("/chukwon/1", "음력 윤2월 1일")
        self.get(plan + "/print", "49재 일정표")
        with closing(db.connect(self.db_path)) as conn:
            after = svc.get_spirit(conn, 1, spirit_id)
            self.assertEqual((after["bokwi_member_id"], after["death_date"], after["jesa_calendar"], after["jesa_leap_month"]),
                             (sponsor, "2027-12-25", "음", 1))
            self.assertEqual(linked(conn), before)
