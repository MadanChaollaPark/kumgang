"""K11 staff-authored readings, route permissions and browser labels."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import re
import secrets
from threading import Barrier
import unittest

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc
from kumgang import maintenance


class SinsuTests(WebFixture):
    in_process = True
    name = "가상연꽃"
    original = "한 해를 돌아보며 고마웠던 일을 적습니다.\n마음에 남은 순간을 정리합니다."
    stale_draft = "가상 초안\n<em>제출한 문구</em>"
    reference_heading = "<h3>전통 연도 참고</h3>"
    member_fields = ("name", "relation", "calendar", "birth_y", "birth_m", "birth_d", "birth_hour", "mobile", "ord")

    def setUp(self):
        super().setUp()
        with self.connection() as conn:
            self.household_id = svc.create_household(conn, "가상연꽃대주")
            self.member_id = svc.save_member(conn, self.household_id, name=self.name, relation="자녀",
                                             calendar="음", birth_y=1992, birth_m=4, birth_d=18, birth_hour="오전 9시")
        self.new_path = f"/sinsu/new?member={self.member_id}"

    def connection(self):
        return closing(db.connect(self.db_path))

    def fields(self, **overrides):
        return {"kind": "년신수", "reading_year": 2027, "gender": "여", "leap_month": 1, "text": self.original,
                **overrides}

    def protection_fields(self, body):
        return dict(re.findall(r'<input name="(revision|submission_key)" value="([^"]+)" type="hidden">', body))

    def reviewed_fields(self, path, fields, headers=None):
        status, _, body = self.request(path, headers=headers)
        self.assertEqual(status, 200)
        protection = self.protection_fields(body)
        self.assertTrue(protection)
        return {**protection, **fields}

    def save(self, path=None, **overrides):
        path = path or self.new_path
        return self.submit(path, self.reviewed_fields(path, self.fields(**overrides)), "sinsu-saved").split("?")[0]

    def record(self, path):
        with self.connection() as conn:
            return conn.execute("SELECT * FROM sinsu_reading WHERE id = ?", (path.rsplit("/", 1)[1],)).fetchone()

    def result(self, path):
        return json.loads(self.record(path)["result_json"])

    def assert_new_draft_conflict(self, fields, headers, *, message="가족 정보가 변경되었습니다."):
        status, _, body = self.request(self.new_path, fields, headers)
        self.assertEqual(status, 409)
        self.assertIn(message, body)
        self.assertIn('aria-label="제출한 초안 내용"', body)
        self.assertIn("가상 초안\n&lt;em&gt;제출한 문구&lt;/em&gt;</textarea>", body)
        self.assertIn('href="/chukwon"', body)
        self.assertIn("축원에서 대상 선택", body)
        self.assertNotIn(self.new_path, body)
        self.assertFalse(self.protection_fields(body))
        return body

    def assert_creation_count(self, count):
        with self.connection() as conn:
            for query in ("SELECT COUNT(*) FROM sinsu_reading", "SELECT COUNT(*) FROM sinsu_submission",
                          "SELECT COUNT(*) FROM audit_log WHERE action = 'sinsu.editor'"):
                self.assertEqual(conn.execute(query).fetchone()[0], count)

    def test_sinsu_prefills_stored_birth_data_and_asks_only_missing(self):
        family = self.get(f"/chukwon/{self.household_id}", f'aria-label="{self.name} 신수 입력"')
        self.assertIn(f'href="{self.new_path}"', family)
        body = self.get(self.new_path, f'<form action="{self.new_path}"')
        controls = {control["name"]: control for control in FormHTML(body).controls}
        values = {"name": self.name, "calendar": "음력", "birth_y": "1992", "birth_m": "4", "birth_d": "18",
                  "birth_hour": "오전 9시"}
        for key, value in values.items():
            self.assertEqual(controls[key]["value"], value)
            self.assertIn("readonly", controls[key])
        self.assertEqual(controls["reading_year"]["value"], str(db.today().year))
        self.assertIn("autofocus", controls["reading_year"])
        self.assertIn('<option value="" selected>미입력</option>', body)
        self.assertIn('<option value="" selected>확인 필요</option>', body)
        self.assertIn(f'href="/chukwon/{self.household_id}#family"', body)
        self.assertIn(self.reference_heading, body)
        self.assertIn(f"조회 연도 {db.today().year}년", body)

        with self.connection() as conn:
            missing = svc.save_member(conn, self.household_id, name="가상생년미입력", relation="자녀")
        missing_path = f"/sinsu/new?member={missing}"
        body = self.get(missing_path, 'id="field-birth_y-hint" class="hint">미입력')
        self.assertNotIn(self.reference_heading, body)
        controls = {control["name"]: control for control in FormHTML(body).controls}
        for key in ("birth_y", "birth_m", "birth_d", "birth_hour"):
            self.assertNotIn("readonly", controls[key])
        self.assertIn("required", controls["birth_y"])
        self.assertNotIn("leap_month", controls)
        self.assertEqual(self.request(missing_path, self.reviewed_fields(missing_path, self.fields(leap_month=0)))[0], 422)
        partial = self.record(self.save(missing_path, birth_y=1980, leap_month=0, gender=""))
        self.assertEqual((partial["birth_y"], partial["birth_m"], partial["birth_d"], partial["birth_hour"],
                          partial["gender"]), (1980, None, None, "", ""))
        self.get("/sinsu/new", "대상 가족 선택")
        self.assertEqual(self.request("/sinsu/new", self.fields(member_id=self.member_id))[0], 422)
        self.assertEqual(self.request("/sinsu/new?member=999999")[0], 404)
        self.assertEqual(self.request("/sinsu/new?member=bad")[0], 422)

    def test_sinsu_saves_result_with_zodiac_and_ages(self):
        path = self.save(name="가상 위조", household_id=1, member_id=1, calendar="양", birth_y=2000,
                         zodiac="보낸 띠", korean_age=99, age=98, year_reference='{"version":999}',
                         result_json='{"text":"가상 위조 결과"}')
        row = self.record(path)
        self.assertEqual(json.loads(row["result_json"]), {"text": self.original, "year_reference": {
            "version": 1, "birth_year": 1992, "reading_year": 2027, "zodiac": "원숭이", "counting_age": 36,
            "samjae": None, "solar_age": None, "solar_age_as_of": None,
        }})
        self.assertEqual((row["household_id"], row["member_id"], row["name"], row["calendar"], row["birth_y"],
                          row["kind"], row["reading_year"]), (self.household_id, self.member_id, self.name,
                                                              "음", 1992, "년신수", 2027))
        listing = self.get("/sinsu", "2027년 년신수")
        self.assertIn(f'href="{path}"', listing)
        self.assertIn(f'href="{path}/print"', listing)
        annual = self.get(path + "/print", "2027년 년신수")
        for html in (self.get(path, self.reference_heading), annual):
            self.assertIn("띠 · 원숭이띠 / 세는나이 · 36세 / 삼재 · 해당 없음", html)
            self.assertIn("음력 설이나 입춘 기준의 출생 경계는 판단할 수 없습니다.", html)
            self.assertNotIn("만 나이", html)
        lifetime = self.save(kind="평생신수", reading_year=2029, text="가상 평생 기록")
        lifetime_html = self.get(lifetime + "/print", "<h2>평생신수</h2>")
        self.assertIn("가상 평생 기록", lifetime_html)
        self.assertIn("조회 연도 2029년", lifetime_html)
        self.assertNotIn(self.original.splitlines()[0], lifetime_html)
        self.assertNotIn("가상 평생 기록", annual)
        self.assertEqual(lifetime_html.count('class="print-paper receipt-sheet"'), 1)

    def test_sinsu_samjae_years_for_each_zodiac_group(self):
        groups = (
            (2019, ((1989, "뱀"), (1993, "닭"), (1997, "소"))),
            (2022, ((1992, "원숭이"), (1996, "쥐"), (2000, "용"))),
            (2025, ((1995, "돼지"), (1999, "토끼"), (1991, "양"))),
            (2028, ((1998, "호랑이"), (1990, "말"), (1994, "개"))),
        )
        for start, members in groups:
            for birth_year, zodiac in members:
                with self.connection() as conn:
                    member = svc.save_member(conn, self.household_id, name=f"가상신수{birth_year}", relation="자녀",
                                             birth_y=birth_year)
                target = f"/sinsu/new?member={member}"
                for offset, phase in ((-1, None), (0, "들삼재"), (1, "누울삼재"), (2, "날삼재"),
                                      (3, None), (12, "들삼재")):
                    with self.subTest(zodiac=zodiac, reading_year=start + offset):
                        saved = self.save(target, reading_year=start + offset, leap_month=0, samjae="보낸 삼재")
                        result = self.result(saved)
                        self.assertEqual(result["text"], self.original)
                        self.assertEqual((result["year_reference"]["zodiac"], result["year_reference"]["samjae"]),
                                         (zodiac, phase))
                        self.get(saved + "/print", f"삼재 · {phase or '해당 없음'}")
        rejected = self.request(self.new_path, self.reviewed_fields(self.new_path, self.fields(text="  ")))
        self.assertEqual(rejected[0], 422)
        self.assertIn("신수 내용을(를) 입력해 주세요.", rejected[2])

    def test_sinsu_solar_age_uses_selected_year_january_first(self):
        cases = (
            (1992, 1, 1, 2027, 35, 36),
            (1992, 1, 2, 2027, 34, 36),
            (1988, 2, 29, 2027, 38, 40),
            (2027, 1, 1, 2027, 0, 1),
            (2027, 1, 2, 2027, None, 1),
            (1992, 1, None, 2027, None, 36),
            (1992, None, 1, 2027, None, 36),
        )
        for birth_year, month, day, selected_year, solar_age, counting_age in cases:
            with self.subTest(birth_year=birth_year, month=month, day=day):
                with self.connection() as conn:
                    member = svc.save_member(conn, self.household_id, name="가상 양력", relation="자녀",
                                             birth_y=birth_year, birth_m=month, birth_d=day)
                path = self.save(f"/sinsu/new?member={member}", reading_year=selected_year, leap_month=0)
                reference = self.result(path)["year_reference"]
                as_of = f"{selected_year}-01-01" if solar_age is not None else None
                self.assertEqual((reference["counting_age"], reference["solar_age"], reference["solar_age_as_of"]),
                                 (counting_age, solar_age, as_of))
                for target in (path, path + "/print"):
                    body = self.get(target, f"세는나이 · {counting_age}세")
                    if solar_age is not None:
                        self.assertIn(f"만 나이 · {solar_age}세 (양력 {as_of} 기준)", body)
                    else:
                        self.assertNotIn("만 나이", body)

    def test_sinsu_hides_reference_for_inconsistent_inputs_or_unknown_versions(self):
        path = self.save(reading_year=1991)
        self.assertEqual(self.result(path), {"text": self.original, "year_reference": None})
        for route in (path, path + "/print"):
            self.assertNotIn(self.reference_heading, self.get(route, self.original.splitlines()[0]))
        for changes in ({"version": 2}, {"reading_year": 2026}, {"counting_age": 99},
                        {"solar_age": 35, "solar_age_as_of": "2027-01-01"}):
            with self.subTest(changes=changes):
                self.save(path)
                result = self.result(path)
                result["year_reference"].update(changes)
                raw = json.dumps(result)
                with self.connection() as conn:
                    conn.execute("UPDATE sinsu_reading SET result_json = ? WHERE id = ?", (raw, path.rsplit("/", 1)[1]))
                for route in (path, path + "/print"):
                    self.assertNotIn(self.reference_heading, self.get(route, self.original.splitlines()[0]))
                self.assertEqual(self.record(path)["result_json"], raw)

    def test_sinsu_leap_month_requires_lunar(self):
        with self.connection() as conn:
            solar = svc.save_member(conn, self.household_id, name="가상양력", relation="자녀", birth_y=1992)
        solar_path = f"/sinsu/new?member={solar}"
        status, _, body = self.request(solar_path, self.reviewed_fields(solar_path, self.fields(calendar="음")))
        self.assertEqual(status, 422)
        self.assertIn("윤달은 음력 날짜에만 선택할 수 있습니다.", body)
        self.assertIn(self.original, body)
        for path, fields in ((self.new_path, self.fields(leap_month="")), (solar_path, self.fields(leap_month=2)),
                             (solar_path, self.fields(leap_month=0, birth_m=4, birth_d=31)),
                             (solar_path, self.fields(leap_month=0, kind="기타")),
                             (solar_path, self.fields(leap_month=0, reading_year=2101)),
                             (solar_path, self.fields(leap_month=0, gender="기타")),
                             (solar_path, self.fields(leap_month=0, text="가" * 2001))):
            with self.subTest(path=path, fields=tuple(fields)):
                self.assertEqual(self.request(path, self.reviewed_fields(path, fields))[0], 422)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sinsu_reading").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'sinsu.editor'").fetchone()[0], 0)
        self.assertEqual(self.record(self.save())["leap_month"], 1)
        default_solar = self.fields()
        del default_solar["leap_month"]
        saved = self.submit(solar_path, self.reviewed_fields(solar_path, default_solar), "sinsu-saved").split("?")[0]
        self.assertEqual(self.record(saved)["leap_month"], 0)
        self.assertEqual(self.request(saved, self.reviewed_fields(saved, self.fields()))[0], 422)

    def test_sinsu_edit_regenerates_and_delete_is_admin_only_and_audited(self):
        clerk, viewer = self.as_user("clerk"), self.as_user("viewer")
        creation = self.reviewed_fields(self.new_path, self.fields(), clerk)
        status, headers, _ = self.request(self.new_path, creation, headers=clerk)
        self.assertEqual(status, 303)
        path = headers["Location"].split("?")[0]
        prior = self.record(path)
        self.assertEqual(self.request(self.new_path, self.fields(), headers=viewer)[0], 403)
        self.assertEqual(self.request(path, self.fields(), headers=viewer)[0], 403)
        for route in (path, path + "/print", "/sinsu"):
            status, _, body = self.request(route, headers=viewer)
            self.assertEqual(status, 200)
            self.assertNotIn(">저장</button>", body)
            self.assertNotIn(">신수 삭제</button>", body)

        replacement = "가상 비공개 정정 내용"
        update = self.reviewed_fields(path, self.fields(kind="평생신수", reading_year=2022, text=replacement), clerk)
        status, headers, _ = self.request(path, update, headers=clerk)
        self.assertEqual((status, headers["Location"]), (303, path + "?notice=sinsu-saved"))
        current = self.record(path)
        self.assertEqual((current["id"], current["created_at"]), (prior["id"], prior["created_at"]))
        result = json.loads(current["result_json"])
        self.assertEqual(result["text"], replacement)
        self.assertEqual(result["year_reference"]["samjae"], "들삼재")
        self.assertEqual(result["year_reference"]["counting_age"], 31)
        self.get(path + "/print", "삼재 · 들삼재")
        self.assertEqual(self.request(path, self.reviewed_fields(path, self.fields(text=""), clerk), clerk)[0], 422)
        self.assertEqual(self.record(path)["result_json"], current["result_json"])
        for headers in (clerk, viewer):
            self.assertEqual(self.request(path + "/delete", {"confirm": "1"}, headers=headers)[0], 403)
        self.get(path, 'data-confirm="이 신수 자료를 삭제하시겠습니까?"')
        self.assertEqual(self.request(path + "/delete", {})[0], 422)
        deletion = self.reviewed_fields(path, {"confirm": "1"})
        self.assertEqual(self.submit(path + "/delete", deletion, "sinsu-deleted"), "/sinsu?notice=sinsu-deleted")
        self.assertIsNone(self.record(path))
        self.assertNotEqual(self.save(), path)
        self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request(path + "/print")[0], 404)
        with self.connection() as conn:
            entries = conn.execute("SELECT * FROM audit_log WHERE entity = 'sinsu_reading' AND entity_id = ? ORDER BY id",
                                   (prior["id"],)).fetchall()
            self.assertEqual([row["action"] for row in entries], ["sinsu.editor", "sinsu.editor", "sinsu.remove"])
            self.assertEqual([row["actor_id"] for row in entries], [self.user_ids["clerk"], self.user_ids["clerk"],
                                                                   self.user_ids["admin"]])
            details = [json.loads(row["detail_json"]) for row in entries]
            self.assertEqual(details[1]["before"], {"kind": "년신수", "reading_year": 2027})
            self.assertEqual(details[1]["after"], {"kind": "평생신수", "reading_year": 2022})
            self.assertIn("result_json", details[1]["fields"])
            self.assertEqual(details[2]["related"], {"household": self.household_id, "member": self.member_id})
            serialized = " ".join(row["detail_json"] for row in entries)
            for private in (self.name, "고마웠던", replacement, "오전 9시", "1992"):
                self.assertNotIn(private, serialized)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'access.denied'").fetchone()[0], 4)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_sinsu_print_escapes_name(self):
        name = '가상 <img src=x> "별" & 달'
        with self.connection() as conn:
            svc.save_member(conn, self.household_id, self.member_id, name=name)
        entered = "</textarea><script>alert(1)</script>\n<b>가상 기록</b> & 달"
        path = self.save(text=entered)
        for target in (self.new_path, path, path + "/print", "/sinsu"):
            body = self.get(target, '가상 &lt;img src=x&gt; &quot;별&quot; &amp; 달')
            self.assertNotIn("<img src=x>", body)
            self.assertNotIn("<script>alert(1)</script>", body)
        preview = self.get(path + "/print", "&lt;/textarea&gt;&lt;script&gt;alert(1)&lt;/script&gt;<br>")
        self.assertIn("&lt;b&gt;가상 기록&lt;/b&gt; &amp; 달", preview)
        self.assertIn("(직인)", preview)
        status, _, rejected = self.request(path, self.reviewed_fields(path, self.fields(text=entered, kind="기타")))
        self.assertEqual(status, 422)
        self.assertIn("&lt;/textarea&gt;&lt;script&gt;alert(1)&lt;/script&gt;", rejected)
        self.assertNotIn("<script>alert(1)</script>", rejected)

    def test_sinsu_stale_edit_and_delete_show_current_and_preserve_draft(self):
        path = self.save()
        draft_text = "가상 초안\n<em>제출한 문구</em>"
        clerk = self.as_user("clerk")
        draft = self.reviewed_fields(path, self.fields(reading_year=2029, text=draft_text), clerk)
        deletion = self.reviewed_fields(path, {"confirm": "1"})
        current_text = "가상 최신 문구"
        self.save(path, kind="평생신수", text=current_text)
        current = dict(self.record(path))

        status, _, body = self.request(path, draft, clerk)
        self.assertEqual(status, 409)
        self.assertIn("기록과 초안 비교", body)
        self.assertIn(f"{current_text}</textarea>", body)
        self.assertIn("가상 초안\n&lt;em&gt;제출한 문구&lt;/em&gt;</textarea>", body)
        self.assertIn('name="reading_year" value="2029"', body)
        self.assertIn("비교 후 다시 저장", body)
        revised = self.protection_fields(body)
        self.assertNotEqual(revised["revision"], draft["revision"])

        status, _, body = self.request(path + "/delete", deletion)
        self.assertEqual(status, 409)
        self.assertIn(f"{current_text}</textarea>", body)
        self.assertEqual(self.protection_fields(body), revised)
        self.assertEqual(self.request(path, self.fields(), clerk)[0], 409)
        self.assertEqual(self.request(path + "/delete", {"confirm": "1"})[0], 409)
        self.assertEqual(dict(self.record(path)), current)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE entity = 'sinsu_reading'").fetchone()[0], 2)

        reviewed_draft = {**draft, **revised}
        self.assertEqual(self.request(path, reviewed_draft, clerk)[0], 303)
        self.assertEqual(self.result(path)["text"], draft_text)
        self.assertEqual(self.request(path, reviewed_draft, clerk)[0], 409)
        self.assertEqual(self.request(path + "/delete", {**deletion, **revised})[0], 409)
        deletion = self.reviewed_fields(path, {"confirm": "1"})
        self.assertEqual(self.request(path + "/delete", deletion)[0], 303)
        self.assertEqual(self.request(path + "/delete", deletion)[0], 404)
        status, _, body = self.request(path, draft, clerk)
        self.assertEqual(status, 409)
        self.assertIn("신수 기록이 삭제되었습니다.", body)
        self.assertIn("&lt;em&gt;제출한 문구&lt;/em&gt;", body)
        self.assertNotIn("비교 후 다시 저장", body)
        with self.connection() as conn:
            entries = conn.execute("SELECT action FROM audit_log WHERE entity = 'sinsu_reading' ORDER BY id")
            self.assertEqual([row[0] for row in entries], ["sinsu.editor"] * 3 + ["sinsu.remove"])
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_sinsu_new_form_replays_once_and_fresh_form_can_create_a_separate_record(self):
        fields = self.reviewed_fields(self.new_path, self.fields())
        barrier = Barrier(2)

        def submit_together():
            barrier.wait(timeout=5)
            return self.request(self.new_path, fields)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(submit_together) for _ in range(2)]
            responses = [future.result(timeout=10) for future in futures]
        locations = [headers.get("Location") for _, headers, _ in responses]
        self.assertEqual([status for status, _, _ in responses], [303, 303])
        self.assertEqual(locations[0], locations[1])
        path = locations[0].split("?")[0]
        self.get(path + "/print", self.original.splitlines()[0])

        status, _, body = self.request(self.new_path, {**fields, "text": "가상 별도 초안"})
        self.assertEqual(status, 409)
        self.assertIn("가상 별도 초안", body)
        self.assertIn("새 신수 양식 열기", body)
        self.assertIn(self.original, body)
        separate = self.save()
        self.assertNotEqual(separate, path)
        self.assertEqual(self.result(separate), self.result(path))
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sinsu_reading").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'sinsu.editor'").fetchone()[0], 2)

        self.submit(path + "/delete", self.reviewed_fields(path, {"confirm": "1"}), "sinsu-deleted")
        self.assertEqual(self.request(self.new_path, fields)[0], 409)
        self.assertIsNone(self.record(path))
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sinsu_reading").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'sinsu.editor'").fetchone()[0], 2)

    def test_sinsu_invalid_creation_can_be_corrected_with_same_key(self):
        fields = self.reviewed_fields(self.new_path, self.fields(kind="기타"))
        status, _, body = self.request(self.new_path, fields)
        self.assertEqual(status, 422)
        self.assertEqual(self.protection_fields(body), {"submission_key": fields["submission_key"]})
        self.assertIn(self.original, body)
        fields["kind"] = "년신수"
        location = self.submit(self.new_path, fields, "sinsu-saved")
        self.assertEqual(self.submit(self.new_path, fields, "sinsu-saved"), location)

    def test_sinsu_stale_creation_cannot_follow_reused_id_to_another_household(self):
        clerk = self.as_user("clerk")
        draft = self.reviewed_fields(self.new_path, self.fields(text=self.stale_draft), clerk)
        committed = self.reviewed_fields(self.new_path, self.fields(), clerk)
        status, headers, _ = self.request(self.new_path, committed, clerk)
        self.assertEqual(status, 303)
        location = headers["Location"]

        self.submit(f"/chukwon/{self.household_id}/member/{self.member_id}/delete", {}, "member-deleted")
        with self.connection() as conn:
            household = svc.create_household(conn, "가상 대체 세대")
            self.assertEqual(svc.get_household(conn, household)["head_member_id"], self.member_id)
        body = self.assert_new_draft_conflict(draft, clerk)
        self.assertNotIn("가상 대체 세대", body)
        self.assertNotIn(f'href="/chukwon/{household}#family"', body)
        self.assertEqual(self.request(self.new_path, committed, clerk)[1]["Location"], location)
        changed_retry = {**committed, "text": draft["text"]}
        self.assert_new_draft_conflict(changed_retry, clerk, message="이 양식으로 저장한 신수 기록이 이미 있습니다.")
        saved = self.record(location.split("?")[0])
        self.assertEqual((saved["household_id"], saved["member_id"], saved["name"]),
                         (self.household_id, None, self.name))
        self.assertEqual(json.loads(saved["result_json"])["text"], self.original)
        self.assert_creation_count(1)

    def test_sinsu_stale_creation_rejects_identical_replacement_in_same_household(self):
        clerk = self.as_user("clerk")
        draft = self.reviewed_fields(self.new_path, self.fields(text=self.stale_draft), clerk)
        with self.connection() as conn:
            original = svc.get_member(conn, self.household_id, self.member_id)
            details = {key: original[key] for key in self.member_fields}
            svc.delete_member(conn, self.household_id, self.member_id)
            replacement_id = svc.save_member(conn, self.household_id, **details)
            self.assertEqual(replacement_id, self.member_id)
            replacement = svc.get_member(conn, self.household_id, replacement_id)
            self.assertEqual({key: replacement[key] for key in self.member_fields}, details)

        self.assert_new_draft_conflict(draft, clerk)
        self.assertNotEqual(replacement["reading_identity"], original["reading_identity"])
        self.assert_creation_count(0)
        fresh = self.save()
        self.assertEqual(self.record(fresh)["member_id"], replacement_id)

    def test_sinsu_stale_creation_preserves_the_draft_when_reviewed_details_change(self):
        clerk = self.as_user("clerk")
        changes = {"name": "가상 정정 성명", "birth_y": 1993, "birth_m": 5, "birth_d": 19,
                   "birth_hour": "오후 3시", "calendar": "양"}
        for key, value in changes.items():
            with self.subTest(key=key):
                with self.connection() as conn:
                    source = svc.get_member(conn, self.household_id, self.member_id)
                draft = self.reviewed_fields(self.new_path, self.fields(text=self.stale_draft, **{
                    field: source[field] for field in changes
                }), clerk)
                member_form = {field: source[field] for field in self.member_fields}
                self.assertEqual(self.request(f"/chukwon/{self.household_id}/member/{self.member_id}",
                                              {**member_form, key: value})[0], 303)
                body = self.assert_new_draft_conflict(draft, clerk)
                self.assertIn(source["name"], body)
                self.assertIn(source["birth_hour"], body)
                self.assert_creation_count(0)

        # Changes unrelated to the reading source do not invalidate a reviewed form.
        reviewed = self.reviewed_fields(self.new_path, self.fields(leap_month=0), clerk)
        with self.connection() as conn:
            svc.save_member(conn, self.household_id, self.member_id, mobile="010-0000-9911")
        status, headers, _ = self.request(self.new_path, reviewed, clerk)
        self.assertEqual(status, 303)
        row = self.record(headers["Location"].split("?")[0])
        self.assertEqual({key: row[key] for key in changes}, changes)
        self.assert_creation_count(1)

    def test_sinsu_unbound_and_tampered_forms_preserve_draft_without_minting_a_new_key(self):
        clerk = self.as_user("clerk")
        draft = self.reviewed_fields(self.new_path, self.fields(text=self.stale_draft), clerk)
        nonce, review, signature = draft["submission_key"].split(".")
        with self.connection() as conn:
            legacy_signature = db.signed_review(conn, "sinsu.new", [self.user_ids["clerk"], self.member_id, nonce])
        for key in ("", f"{nonce}.{legacy_signature}", f"{nonce}.{review[::-1]}.{signature}"):
            with self.subTest(key=key):
                self.assert_new_draft_conflict({**draft, "submission_key": key}, clerk,
                                               message="신수 입력 양식을 다시 열어")
        self.assert_creation_count(0)

    def test_sinsu_schema8_backup_preserves_records_links_and_committed_legacy_retries(self):
        fields = self.reviewed_fields(self.new_path, self.fields())
        location = self.submit(self.new_path, fields, "sinsu-saved")
        record_path = location.split("?")[0]
        original = dict(self.record(record_path))
        nonce = fields["submission_key"].split(".")[0]
        with self.connection() as conn:
            signature = db.signed_review(conn, "sinsu.new", [self.user_ids["admin"], self.member_id, nonce])
            conn.execute("DROP TRIGGER member_reading_identity_insert")
            conn.execute("DROP INDEX member_reading_identity")
            conn.execute("ALTER TABLE member DROP COLUMN reading_identity")
            conn.execute("PRAGMA user_version = 8")
        original_bytes = self.db_path.read_bytes()
        backup = self.db_path.with_name("backup.db")
        restored = self.db_path.with_name("restored.db")
        maintenance.backup_database(self.db_path, backup)
        backup_bytes = backup.read_bytes()
        maintenance.restore_database(restored, backup, "admin", self.passwords["admin"])
        self.assertEqual(self.db_path.read_bytes(), original_bytes)
        self.assertEqual(backup.read_bytes(), backup_bytes)

        self.db_path = self.server.db_path = restored
        self.cookies["admin"] = self.login_as("admin")
        self.assertEqual(dict(self.record(record_path)), original)
        with self.connection() as conn:
            identity = svc.get_member(conn, self.household_id, self.member_id)["reading_identity"]
            self.assertRegex(identity, r"^[0-9a-f]{32}$")
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            db.init(conn)
            self.assertEqual(svc.get_member(conn, self.household_id, self.member_id)["reading_identity"], identity)
            self.assertIsNone(auth.verify_audit_chain(conn))
        self.assertEqual(self.submit(self.new_path, {**fields, "submission_key": f"{nonce}.{signature}"},
                                     "sinsu-saved"), location)
        self.assert_creation_count(1)

    def test_sinsu_reads_and_updates_existing_snapshots(self):
        legacy_text = "가상 기존 수기 자료 <em>기록</em>"
        legacy_result = json.dumps({"text": legacy_text, "zodiac": "가상 옛 구조", "age": 29})
        with self.connection() as conn:
            stamp = db.now().isoformat()
            reading = conn.execute("""
                INSERT INTO sinsu_reading (name, calendar, birth_y, birth_m, birth_d, reading_year, result_json,
                                           created_at, updated_at)
                VALUES ('가상 기존 신수', '음', 1980, 12, 31, 2009, ?, ?, ?)
            """, (legacy_result, stamp, stamp)).lastrowid
        target = f"/sinsu/{reading}"
        self.get("/sinsu", "가상 기존 신수")
        for path in (target, target + "/print"):
            body = self.get(path, "가상 기존 수기 자료 &lt;em&gt;기록&lt;/em&gt;")
            self.assertNotIn("가상 옛 구조", body)
            self.assertNotIn(self.reference_heading, body)
            self.assertNotIn("가족사항 보기", body)
        self.assertEqual(self.record(target)["result_json"], legacy_result)
        self.save(target, kind="평생신수", text="가상 새 수기 자료", leap_month=0)
        row = self.record(target)
        self.assertEqual((row["birth_d"], row["household_id"], row["member_id"]), (31, None, None))
        self.assertEqual(json.loads(row["result_json"]), {"text": "가상 새 수기 자료", "year_reference": None})
        self.assertNotIn(self.reference_heading, self.get(target + "/print", "가상 새 수기 자료"))

        linked = self.save()
        with self.connection() as conn:
            svc.save_member(conn, self.household_id, self.member_id, name="가상 이름 변경", birth_y=1991)
            conn.execute("UPDATE sinsu_reading SET result_json = ? WHERE id = ?",
                         (json.dumps(legacy_text), linked.rsplit("/", 1)[1]))
            svc.delete_member(conn, self.household_id, self.member_id)
        body = self.get(linked, "가상 기존 수기 자료 &lt;em&gt;기록&lt;/em&gt;")
        self.assertIn('value="1992"', body)
        self.assertIn(f'value="{self.name}"', body)
        self.assertIsNone(self.record(linked)["member_id"])
        self.assertEqual(self.result(linked), legacy_text)
        self.assertNotIn(self.reference_heading, self.get(linked + "/print", "가상 기존 수기 자료"))
        self.save(linked, reading_year=2022, text=legacy_text)
        self.assertEqual(self.result(linked)["text"], legacy_text)
        self.get(linked + "/print", "띠 · 원숭이띠 / 세는나이 · 31세 / 삼재 · 들삼재")
        with self.connection() as conn:
            conn.execute("UPDATE sinsu_reading SET result_json = ? WHERE id = ?", ("{bad", reading))
        preview = self.get(target + "/print", "저장된 신수 내용이 없습니다.")
        self.assertRegex(preview, r"<button[^>]*data-print-button[^>]*disabled[^>]*>인쇄</button>")
        self.get(target, "신수 기록")

    def test_k11_walkthrough_labels_exist(self):
        from walkthroughs.scenarios.k11_sinsu import LABELS

        path = self.save()
        fixtures = {"member": self.member_id, "household": self.household_id, "reading": path.rsplit("/", 1)[1],
                    "name": self.name}
        rendered = {}
        self.assertTrue(LABELS)
        for template, label_template, role in LABELS:
            target, label = template.format(**fixtures), label_template.format(**fixtures)
            with self.subTest(path=target, label=label):
                if target not in rendered:
                    rendered[target] = FormHTML(self.get(target, "<!doctype html>"))
                parsed = rendered[target]
                if role:
                    self.assertIn(label, parsed.elements[role])
                else:
                    matches = [control for control in parsed.controls if parsed.labels[control.get("id")] == [label]]
                    self.assertEqual(len(matches), 1)

if __name__ == "__main__":
    unittest.main()
