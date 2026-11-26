"""Foundation import replay and transaction coverage using fictional records."""

from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3
import unittest

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc

from kumgang import transfer
from walkthroughs.scenarios import foundation_import as scenario


class FoundationImportTests(WebFixture):
    in_process = True

    def stage(self, filename, data, stage, **fields):
        extension = filename[filename.rindex("."):]
        return self.request(scenario.IMPORT_PATH, {
            **({"stage": stage} if stage is not None else {}),
            "extension": extension, "payload": urlsafe_b64encode(data).decode(), **fields,
        })

    def upload_review(self, filename, data):
        status, _, html = self.upload(filename, data)
        self.assertEqual(status, 200, html)
        return html

    def select(self, filename, data, **choices):
        status, _, html = self.stage(filename, data, "review", **choices)
        self.assertEqual(status, 200, html)
        return html

    def confirm(self, filename, data, review, **choices):
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        status, _, html = self.stage(filename, data, "commit", review_token=token, **choices)
        self.assertEqual(status, 200, html)
        return html

    def fixture(self):
        filename = "initial.csv"
        data = scenario.import_rows(scenario.HEAD_ROW, scenario.ORIGINAL_ROW)
        self.confirm(filename, data, self.upload_review(filename, data))
        with closing(db.connect(self.db_path)) as conn:
            household, = svc.search_households(conn, query=scenario.HEAD)
            member, = (row for row in svc.members(conn, household["id"]) if row["name"] == scenario.ORIGINAL)
        return household["id"], member["id"]

    def family_file(self, member_id, writer=transfer.write_csv, *, head_row=True, extra_rows=()):
        head = (scenario.HEAD_ROW,) if head_row else ()
        family = (*scenario.CORRECTED_ROW[:-1], str(member_id))
        return writer((scenario.HEADERS, *head, family, *extra_rows))

    def outcomes(self, conn, data):
        return {row["row_number"]: (row["outcome"], row["applied_hash"]) for row in conn.execute("""
            SELECT row_number, outcome, applied_hash FROM import_row_outcome WHERE file_sha256 = ?
        """, (sha256(data).hexdigest(),))}

    def skip(self, filename, data, *row_numbers):
        ambiguous = self.upload_review(filename, data)
        choices = {f"choice_family_{number}": "skip" for number in row_numbers}
        review = self.select(filename, data, **choices)
        return ambiguous, review, self.confirm(filename, data, review, **choices)

    def replace_member_through_routes(self, household_id, member_id):
        with closing(db.connect(self.db_path)) as conn:
            original = dict(svc.get_member(conn, household_id, member_id))
        base = f"/chukwon/{household_id}/member"
        self.assertEqual(self.request(f"{base}/{member_id}/delete", {})[0], 303)
        fields = ("name", "relation", "calendar", "birth_y", "birth_m", "birth_d", "birth_hour", "mobile", "ord")
        status, _, html = self.request(f"{base}/new", {key: original[key] for key in fields}, self.as_user("clerk"))
        self.assertEqual(status, 303, html)
        with closing(db.connect(self.db_path)) as conn:
            replacement = dict(svc.get_member(conn, household_id, member_id))
        self.assertNotEqual(replacement.pop("reading_identity"), original.pop("reading_identity"))
        self.assertEqual(replacement, original)

    def import_state(self):
        with closing(db.connect(self.db_path)) as conn:
            return {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                    for table in ("household", "member", "import_match", "import_member_match",
                                  "import_row_outcome", "import_change", "audit_log")}

    def assert_skip_replay(self, filename, writer):
        household_id, member_id = self.fixture()
        data = self.family_file(member_id, writer)
        ambiguous, _, _ = self.skip(filename, data, 3)
        self.assertIn("가족번호가 같은 다른 사람일 수 있습니다.", ambiguous)
        self.assertIn("<td>기존 가족 관계</td><td>배우자</td><td>외손녀</td>", ambiguous)
        before = self.db_path.read_bytes()
        html = self.upload_review(filename, data)
        self.assertIn(f"<td>건너뛰기</td><td>{scenario.REPLAY_NOTICE}</td>", html)
        self.assertEqual(self.db_path.read_bytes(), before)
        with closing(db.connect(self.db_path)) as conn:
            replay = transfer.dry_run(conn, filename, data)
            group, = replay.groups
            head, family = group.rows
            self.assertTrue(replay.ready)
            self.assertEqual(replay.counts, {transfer.NEW: 0, transfer.UPDATE: 0, transfer.SAME: 1,
                                             transfer.AMBIGUOUS: 0, transfer.ERROR: 0, transfer.SKIP: 1})
            self.assertEqual(self.outcomes(conn, data), {
                2: (transfer.APPLIED, head.applied_hash), 3: (transfer.SKIP, family.applied_hash),
            })
            self.assertEqual(len(svc.members(conn, household_id)), 2)
            self.assertEqual(svc.get_member(conn, household_id, member_id)["relation"], "배우자")
        self.confirm(filename, data, html)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM audit_log WHERE action = 'import.commit'").fetchone()[0], 2)

    def test_import_replay_reports_skipped_family_row_csv(self):
        self.assert_skip_replay("fictional.csv", transfer.write_csv)

    def test_import_replay_reports_skipped_family_row_xlsx(self):
        self.assert_skip_replay("fictional.xlsx", transfer.write_xlsx)

    def test_import_replay_skipped_row_can_be_applied_later(self):
        household_id, member_id = self.fixture()
        filename = "correction.csv"
        cases = [(number, self.family_file(member_id, head_row=(number == 3))) for number in (3, 2)]
        for row_number, data in cases:
            self.skip(filename, data, row_number)
        with closing(db.connect(self.db_path)) as conn:
            head_id = svc.get_household(conn, household_id)["head_member_id"]
            svc.update_household(conn, household_id, mobile="010-0000-8766")
            svc.save_member(conn, household_id, head_id, birth_y=1984)
            spirit_id = svc.save_spirit(conn, household_id, None, name="가상 연결 영가", bokwi_member_id=member_id)
        for expected_members, (row_number, data) in enumerate(cases, 1):
            with self.subTest(row=row_number):
                with closing(db.connect(self.db_path)) as conn:
                    prior = self.outcomes(conn, data)
                self.assertIn(scenario.REPLAY_NOTICE, self.upload_review(filename, data))
                choices = {f"choice_family_{row_number}": "new"}
                review = self.select(filename, data, **choices)
                self.confirm(filename, data, review, **choices)
                token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
                self.assertEqual(self.stage(filename, data, "commit", review_token=token, **choices)[0], 409)
                with closing(db.connect(self.db_path)) as conn:
                    self.assertEqual(self.outcomes(conn, data), {
                        **prior, row_number: (transfer.APPLIED, prior[row_number][1]),
                    })
                    self.assertEqual(svc.get_household(conn, household_id)["mobile"], "010-0000-8766")
                    self.assertEqual(svc.get_member(conn, household_id, head_id)["birth_y"], 1984)
                    self.assertEqual(svc.get_spirit(conn, household_id, spirit_id)["bokwi_member_id"], member_id)
                    family = [row for row in svc.members(conn, household_id) if row["name"] == scenario.CORRECTED]
                    self.assertEqual(len(family), expected_members)
                    saved = family[-1]
                    self.assertNotEqual(saved["id"], member_id)
                    self.assertEqual(tuple(saved[key] for key in ("relation", "calendar", "birth_y", "birth_m", "birth_d")),
                                     ("외손녀", "양", 2000, 2, 29))
                    replay = transfer.dry_run(conn, filename, data)
                    self.assertEqual(replay.counts[transfer.SAME], row_number - 1)
                    self.assertEqual(replay.counts[transfer.SKIP], 0)

    def test_import_corrected_upload_validates_and_matches_household(self):
        household_id, member_id = self.fixture()
        filename = "fictional.xlsx"
        source = self.family_file(member_id, transfer.write_xlsx)
        self.skip(filename, source, 3)
        head, family = scenario.HEAD_ROW, scenario.CORRECTED_ROW
        invalid = transfer.write_xlsx((scenario.HEADERS, head, (*family[:5], "2001-02-29", *family[6:]),
                                      (*family[:4], "", *family[5:])))
        html = self.upload_review(filename, invalid)
        self.assertIn("생년월일을 확인해 주세요.", html)
        self.assertIn("관계을(를) 입력해 주세요.", html)
        self.assertNotIn('name="review_token"', html)
        corrected = transfer.write_xlsx((scenario.HEADERS, head, family))
        self.confirm(filename, corrected, self.upload_review(filename, corrected))
        with closing(db.connect(self.db_path)) as conn:
            original = svc.get_member(conn, household_id, member_id)
            new, = (row for row in svc.members(conn, household_id) if row["name"] == scenario.CORRECTED)
            self.assertEqual(original["name"], scenario.ORIGINAL)
            self.assertEqual(tuple(new[key] for key in ("relation", "birth_y", "birth_m", "birth_d")),
                             ("외손녀", 2000, 2, 29))
            self.assertEqual(self.outcomes(conn, corrected)[3][0], transfer.APPLIED)
            self.assertEqual(self.outcomes(conn, source)[3][0], transfer.SKIP)
            self.assertEqual(transfer.dry_run(conn, filename, corrected).counts[transfer.SAME], 2)

    def test_single_row_retry_preserves_other_rows_and_later_edits(self):
        household_id, member_id = self.fixture()
        filename = "fictional.xlsx"
        original = (*scenario.ORIGINAL_ROW[:-1], str(member_id))
        family = (*scenario.CORRECTED_ROW[:-1], str(member_id))
        data = transfer.write_xlsx((scenario.HEADERS, scenario.HEAD_ROW, original, family, family))
        self.skip(filename, data, 4, 5)
        with closing(db.connect(self.db_path)) as conn:
            prior = self.outcomes(conn, data)
            head_id = svc.get_household(conn, household_id)["head_member_id"]
            svc.save_member(conn, household_id, head_id, birth_y=1984)
            svc.save_member(conn, household_id, member_id, birth_y=1988)
            svc.update_household(conn, household_id, mobile="010-0000-8766")
        replay = self.upload_review(filename, data)
        self.assertIn("4행 가족 다시 검토", replay)
        self.assertIn("5행 가족 다시 검토", replay)
        status, _, html = self.stage(filename, data, None, retry_row="4")
        self.assertEqual(status, 200)
        self.assertIn("4행 가족만 검토", html)
        self.assertNotIn("5행 가족", html)
        self.assertNotIn(f"기존 가족 #{member_id} 갱신", html)
        self.assertNotIn('name="review_token"', html)

        choice = {"retry_row": "4", "choice_family_4": "new"}
        review = self.select(filename, data, **choice)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        for changed in ({"retry_row": "5", "choice_family_5": "new"},
                        {**choice, "choice_family_5": "new"}, {"choice_family_4": "new"},
                        {**choice, "choice_family_4": str(member_id)}):
            with self.subTest(changed=changed):
                self.assertEqual(self.stage(filename, data, "commit", review_token=token, **changed)[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.outcomes(conn, data), prior)
        self.confirm(filename, data, review, **choice)
        self.assertEqual(self.stage(filename, data, "commit", review_token=token, **choice)[0], 409)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(self.outcomes(conn, data), {**prior, 4: (transfer.APPLIED, prior[4][1])})
            self.assertEqual(svc.get_member(conn, household_id, head_id)["birth_y"], 1984)
            self.assertEqual(svc.get_member(conn, household_id, member_id)["birth_y"], 1988)
            self.assertEqual(svc.get_household(conn, household_id)["mobile"], "010-0000-8766")
            saved, = (row for row in svc.members(conn, household_id) if row["name"] == scenario.CORRECTED)
            changes = conn.execute("""
                SELECT entity, entity_id FROM import_change WHERE audit_id = (SELECT MAX(id) FROM audit_log)
            """).fetchall()
            self.assertEqual([tuple(row) for row in changes], [("member", saved["id"])])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'import.commit'").fetchone()[0], 3)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_single_row_retry_rechecks_candidate_and_serializes_submissions(self):
        household_id, member_id = self.fixture()
        filename = "fictional.csv"
        data = self.family_file(member_id, head_row=False)
        self.skip(filename, data, 2)
        choice = {"retry_row": "2", "choice_family_2": str(member_id)}
        review = self.select(filename, data, **choice)
        old_token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        with closing(db.connect(self.db_path)) as conn:
            svc.save_member(conn, household_id, member_id, birth_y=1988)
        status, _, html = self.stage(filename, data, "commit", review_token=old_token, **choice)
        self.assertEqual(status, 409)
        self.assertIn("2행 가족만 검토", html)
        self.assertNotIn('name="review_token"', html)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_member(conn, household_id, member_id)["birth_y"], 1988)
            self.assertEqual(self.outcomes(conn, data)[2][0], transfer.SKIP)

        review = self.select(filename, data, **choice)
        self.assertIn("<td>생년</td><td>1988</td><td>2000</td>", review)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(self.stage, filename, data, "commit", review_token=token, **choice)
                        for _ in range(2)]
        self.assertEqual(sorted(request.result()[0] for request in requests), [200, 409])
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_member(conn, household_id, member_id)["birth_y"], 2000)
            self.assertEqual(len(svc.members(conn, household_id)), 2)
            self.assertEqual(self.outcomes(conn, data)[2][0], transfer.APPLIED)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'import.commit'").fetchone()[0], 3)

    def test_single_row_retry_requires_fresh_review_after_identical_member_replacement(self):
        household_id, member_id = self.fixture()
        filename = "correction.csv"
        data = self.family_file(member_id)
        self.skip(filename, data, 3)
        reviews = {}
        for selection in (str(member_id), "new"):
            choices = {"retry_row": "3", "choice_family_3": selection}
            review = self.select(filename, data, **choices)
            reviews[selection] = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]

        self.replace_member_through_routes(household_id, member_id)
        before = self.import_state()
        for selection, token in reviews.items():
            with self.subTest(selection=selection):
                status, _, html = self.stage(filename, data, "commit", review_token=token,
                                              retry_row="3", choice_family_3=selection)
                self.assertEqual(status, 409)
                self.assertIn(scenario.RETRY_HEADING, html)
                self.assertIn(f"기존 가족 #{member_id} 갱신", html)
                self.assertNotIn('name="review_token"', html)
                self.assertEqual(self.import_state(), before)

        choices = {"retry_row": "3", "choice_family_3": str(member_id)}
        review = self.select(filename, data, **choices)
        self.assertNotIn(reviews[str(member_id)], review)
        self.confirm(filename, data, review, **choices)
        with closing(db.connect(self.db_path)) as conn:
            member = svc.get_member(conn, household_id, member_id)
            self.assertEqual((member["name"], member["birth_y"]), (scenario.CORRECTED, 2000))
            self.assertEqual(self.outcomes(conn, data)[3][0], transfer.APPLIED)

    def test_full_import_rejects_identical_member_replacement_and_preserves_legacy_replay(self):
        household_id, member_id = self.fixture()
        filename = "correction.csv"
        explicit = self.family_file(member_id)
        automatic = scenario.import_rows(scenario.HEAD_ROW, (*scenario.ORIGINAL_ROW[:5], "2000-02-29", "양", ""))
        choice = {"choice_family_3": str(member_id)}
        reviews = [(automatic, {}, self.upload_review(filename, automatic)),
                   (explicit, choice, self.select(filename, explicit, **choice))]
        initial = scenario.import_rows(scenario.HEAD_ROW, scenario.ORIGINAL_ROW)
        digest = sha256(initial).hexdigest()
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("DELETE FROM import_row_outcome WHERE file_sha256 = ?", (digest,))
            conn.execute("UPDATE import_match SET applied_hash = ? WHERE file_sha256 = ?", (digest, digest))
            conn.execute("UPDATE import_member_match SET applied_hash = NULL WHERE file_sha256 = ?", (digest,))

        self.replace_member_through_routes(household_id, member_id)
        before = self.import_state()
        for data, choices, review in reviews:
            with self.subTest(choices=choices):
                token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
                status, _, fresh = self.stage(filename, data, "commit", review_token=token, **choices)
                self.assertEqual(status, 409)
                self.assertIn("다시 검토해 주세요.", fresh)
                self.assertNotIn(token, fresh)
                self.assertEqual(self.import_state(), before)

        replay = self.upload_review("initial.csv", initial)
        self.assertEqual(replay.count("이전에 반영된 행(이후 수정 유지)"), 2)
        self.confirm("initial.csv", initial, replay)
        self.assertEqual(self.import_state(), before)

        self.confirm(filename, explicit, self.select(filename, explicit, **choice), **choice)
        with closing(db.connect(self.db_path)) as conn:
            member = svc.get_member(conn, household_id, member_id)
            self.assertEqual((member["name"], member["birth_y"]), (scenario.CORRECTED, 2000))
            self.assertEqual(self.outcomes(conn, explicit)[3][0], transfer.APPLIED)

    def test_single_row_retry_rejects_deleted_household_and_edited_source(self):
        household_id, member_id = self.fixture()
        filename = "fictional.csv"
        data = self.family_file(member_id)
        self.skip(filename, data, 3)
        choice = {"retry_row": "3", "choice_family_3": "new"}
        review = self.select(filename, data, **choice)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        edited = scenario.import_rows(scenario.HEAD_ROW, scenario.CORRECTED_ROW)
        status, _, html = self.stage(filename, edited, "commit", review_token=token, **choice)
        self.assertEqual(status, 409)
        self.assertIn("현재 건너뛴 상태로 저장된 가족 행이 아닙니다.", html)
        self.assertNotIn('name="review_token"', html)

        with closing(db.connect(self.db_path)) as conn:
            svc.delete_household(conn, household_id)
            new_household = svc.create_household(conn, scenario.HEAD, chukwon_no=scenario.NUMBER)
        status, _, html = self.stage(filename, data, "commit", review_token=token, **choice)
        self.assertEqual(status, 409)
        self.assertIn("이 가족 행에 연결된 축원이 없습니다.", html)
        self.assertNotIn('name="review_token"', html)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(len(svc.members(conn, new_household)), 1)
            self.assertEqual(self.outcomes(conn, data)[3][0], transfer.SKIP)

    def test_single_row_retry_rolls_back_when_change_history_fails(self):
        household_id, member_id = self.fixture()
        filename = "fictional.csv"
        data = self.family_file(member_id)
        self.skip(filename, data, 3)
        choices = {"family_3": "new"}
        with closing(db.connect(self.db_path)) as conn:
            actor = auth.get_user(conn, self.user_ids["admin"])
            review = transfer.dry_run(conn, filename, data, choices, retry_row=3)
            token = transfer.review_token(conn, review, choices, actor)
            conn.execute("""
                CREATE TEMP TRIGGER reject_retry_history BEFORE INSERT ON import_change
                BEGIN SELECT RAISE(ABORT, '가상 변경 기록 실패'); END
            """)
            before = conn.serialize()
            with self.assertRaisesRegex(sqlite3.IntegrityError, "가상 변경 기록 실패"):
                transfer.commit_import(conn, filename, data, choices, actor, token, retry_row=3)
            self.assertEqual(conn.serialize(), before)
            conn.execute("DROP TRIGGER reject_retry_history")
            transfer.commit_import(conn, filename, data, choices, actor, token, retry_row=3)
            self.assertEqual(len(svc.members(conn, household_id)), 3)
            self.assertEqual(self.outcomes(conn, data)[3][0], transfer.APPLIED)

    def test_import_replay_preserves_accepted_and_rejected_household_choices(self):
        household_id, _ = self.fixture()
        headers = ("축원번호", "대주", "휴대전화", "도로명주소")
        row = (scenario.NUMBER, scenario.HEAD, "010-0000-8855", "가상시 이관로 2")
        filename = "fictional.csv"
        rejected = transfer.write_csv((headers, row))
        self.assertIn("축원번호가 같은 다른 세대일 수 있습니다.", self.upload_review(filename, rejected))
        self.confirm(filename, rejected, self.select(filename, rejected, choice_2="skip"), choice_2="skip")
        accepted = transfer.write_csv((headers, (*row[:3], "가상시 이관로 3")))
        choice = {"choice_2": str(household_id)}
        self.confirm(filename, accepted, self.select(filename, accepted, **choice), **choice)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(svc.get_household(conn, household_id)["mobile"], row[2])
            self.assertEqual(svc.get_household(conn, household_id)["road_addr"], "가상시 이관로 3")
            audit, = conn.execute("""
                SELECT id FROM audit_log WHERE action = 'import.commit' AND json_extract(detail_json, '$.sha256') = ?
            """, (sha256(accepted).hexdigest(),))
            change, = conn.execute("SELECT entity, entity_id, fields_json FROM import_change WHERE audit_id = ?",
                                   (audit["id"],))
            self.assertEqual((change["entity"], change["entity_id"], json.loads(change["fields_json"])),
                             ("household", household_id, ["mobile", "road_addr"]))
            svc.update_household(conn, household_id, road_addr="가상시 사후정정로 4")
            # Legacy matches remain authoritative when no row outcomes were stored.
            conn.execute("DELETE FROM import_row_outcome")
            self.assertEqual(transfer.dry_run(conn, filename, rejected).counts[transfer.SKIP], 1)
            self.assertEqual(transfer.dry_run(conn, filename, accepted).counts[transfer.SAME], 1)
            self.assertEqual(svc.get_household(conn, household_id)["road_addr"], "가상시 사후정정로 4")

    def test_import_change_rows_cover_all_600_records(self):
        filename = "fictional.csv"
        rows = [(f"{900000 + index}", f"가상 집계 대주 {index}") for index in range(300)]
        data = transfer.write_csv((("축원번호", "대주"), *rows))
        self.confirm(filename, data, self.upload_review(filename, data))
        with closing(db.connect(self.db_path)) as conn:
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'import.commit'")
            detail = json.loads(audit["detail_json"])
            self.assertEqual((detail["counts"][transfer.NEW], detail["household_added"], detail["member_added"]),
                             (300, 300, 300))
            self.assertEqual((len(detail["households"]) + len(detail["members"]), detail["truncated"]), (500, 100))
            records = {(row["entity"], row["entity_id"]): json.loads(row["fields_json"])
                       for row in conn.execute("SELECT * FROM import_change WHERE audit_id = ?", (audit["id"],))}
            households = conn.execute("""
                SELECT id, head_member_id FROM household WHERE chukwon_no BETWEEN '900000' AND '900299'
            """).fetchall()
            self.assertEqual(len(records), 600)
            self.assertEqual(set(records), {(entity, row[key]) for row in households
                                           for entity, key in (("household", "id"), ("member", "head_member_id"))})
            for row in households:
                self.assertIn("head_member_id", records["household", row["id"]])
                self.assertIn("name", records["member", row["head_member_id"]])
            self.assertEqual(transfer.dry_run(conn, filename, data).counts[transfer.SAME], 300)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_import_change_rows_roll_back_with_failed_commit(self):
        household_id, member_id = self.fixture()
        filename = "fictional.csv"
        other = (*scenario.CORRECTED_ROW[:3], "가상 두번째 가족", "자녀", "2004-02-29", "양", str(member_id))
        data = self.family_file(member_id, extra_rows=(other,))
        self.skip(filename, data, 3, 4)
        choices = {"family_3": "new", "family_4": "new"}
        with closing(db.connect(self.db_path)) as conn:
            actor = auth.get_user(conn, self.user_ids["admin"])
            review = transfer.dry_run(conn, filename, data, choices)
            self.assertTrue(review.ready)
            token = transfer.review_token(conn, review, choices, actor)
            conn.execute("""
                CREATE TEMP TRIGGER reject_second_change BEFORE INSERT ON import_change
                WHEN EXISTS (SELECT 1 FROM import_change WHERE audit_id = NEW.audit_id)
                BEGIN SELECT RAISE(ABORT, '가상 두번째 변경 기록 실패'); END
            """)
            before = conn.serialize()
            with self.assertRaisesRegex(sqlite3.IntegrityError, "가상 두번째 변경 기록 실패"):
                transfer.commit_import(conn, filename, data, choices, actor, token)
            self.assertEqual(conn.serialize(), before)
            self.assertEqual(len(svc.members(conn, household_id)), 2)
            self.assertEqual([self.outcomes(conn, data)[number][0] for number in (3, 4)], [transfer.SKIP] * 2)
            conn.execute("DROP TRIGGER reject_second_change")
            result = transfer.commit_import(conn, filename, data, choices, actor, token)
            self.assertEqual(result["expected"], result["actual"])
            self.assertEqual(len(svc.members(conn, household_id)), 4)
            self.assertEqual([self.outcomes(conn, data)[number][0] for number in (3, 4)], [transfer.APPLIED] * 2)
            self.assertEqual(conn.execute("""
                SELECT COUNT(*) FROM import_change WHERE audit_id = (SELECT MAX(id) FROM audit_log)
            """).fetchone()[0], 2)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_foundation_walkthrough_labels_exist(self):
        _, member_id = self.fixture()
        filename = "fictional.csv"
        data = self.family_file(member_id)
        path = scenario.IMPORT_PATH
        ambiguous, review, result = self.skip(filename, data, 3)
        pages = {path: self.get(path, scenario.FILE_LABEL), path + "#ambiguous": ambiguous,
                 path + "#review": review, path + "#result": result, path + "#replay": self.upload_review(filename, data),
                 path + "#retry": self.stage(filename, data, None, retry_row="3")[2],
                 path + "#retry-review": self.select(filename, data, retry_row="3", choice_family_3="new")}
        rendered = {url: FormHTML(html) for url, html in pages.items()}
        for url, label, role in scenario.LABELS:
            with self.subTest(url=url, label=label, role=role):
                page = rendered[url]
                if role is None:
                    matching = [control for control in page.controls if label in page.labels[control["id"]]]
                    self.assertEqual(len(matching), 1)
                else:
                    self.assertIn(label, page.elements[role])

if __name__ == "__main__":
    unittest.main()
