"""Local member transfer, backup validation, and transactional audit regressions."""

from base64 import urlsafe_b64encode
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3
from unittest.mock import patch

from test_round3 import FormHTML
from test_web import WebFixture, auth, db, svc
from kumgang import maintenance, transfer


class FoundationImportTests(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def family_fixture(self, conn):
        household_id = svc.create_household(conn, "가상연꽃", mobile="010-0000-6410",
                                            road_addr="가상시 연꽃로 10")
        household = svc.get_household(conn, household_id)
        member_id = svc.save_member(conn, household_id, name="가상솔잎", relation="자")
        spirit = svc.save_spirit(conn, household_id, name="가상봄빛 영가", bokwi_member_id=member_id)
        event = svc.events(conn, 2026, "일반행사")[0]
        registration = svc.create_registration(conn, event["id"], household_id, member_ids=(member_id,))
        prefix = (household["chukwon_no"], household["head_name"], household["mobile"], "가상시 연꽃로 11")
        rows = [("축원번호", "대주", "휴대전화", "도로명주소", "성명", "관계", "가족번호"),
                (*prefix, "가상연꽃", "본인", str(household["head_member_id"])),
                (*prefix, "가상해오름", "자", str(member_id))]
        return household_id, member_id, spirit, registration, rows

    def import_post(self, extension, data, stage, **fields):
        status, _, html = self.request("/admin/import", {
            "extension": f".{extension}", "payload": urlsafe_b64encode(data).decode(), "stage": stage, **fields,
        })
        self.assertEqual(status, 200, html)
        return html

    def confirm_skip(self, extension, data):
        choices = {"choice_family_3": "skip"}
        review = self.import_post(extension, data, "review", **choices)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        result = self.import_post(extension, data, "commit", review_token=token, **choices)
        return review, result

    def assert_family_links(self, conn, household_id, member_id, spirit, registration):
        self.assertEqual(svc.get_member(conn, household_id, member_id)["name"], "가상솔잎")
        self.assertEqual(svc.get_spirit(conn, household_id, spirit)["bokwi_member_id"], member_id)
        self.assertEqual([row["member_id"] for row in svc.participants(conn, registration)], [member_id])

    def check_skipped_family_replay(self, extension, writer):
        filename = f"fictional.{extension}"
        with self.connection() as conn:
            household_id, member_id, spirit, registration, rows = self.family_fixture(conn)
            before = transfer.table_counts(conn)
        data = writer(rows)
        self.confirm_skip(extension, data)
        status, _, html = self.upload(filename, data)
        self.assertEqual(status, 200, html)
        self.assertIn("<td>3</td><td>가상연꽃</td><td>건너뛰기</td><td>이전에 건너뛴 가족</td>", html)
        with self.connection() as conn:
            replay = transfer.dry_run(conn, filename, data)
            self.assertEqual(replay.counts, {transfer.NEW: 0, transfer.UPDATE: 0, transfer.SAME: 1,
                                             transfer.AMBIGUOUS: 0, transfer.ERROR: 0, transfer.SKIP: 1})
            self.assertTrue(replay.ready)
            outcomes = conn.execute("""
                SELECT row_number, outcome, applied_hash FROM import_row_outcome
                WHERE file_sha256 = ? ORDER BY row_number
            """, (replay.digest,)).fetchall()
            self.assertEqual([tuple(row) for row in outcomes],
                             [(2, "반영", replay.groups[0].rows[0].applied_hash),
                              (3, "건너뛰기", replay.groups[0].rows[1].applied_hash)])
            self.assertEqual(transfer.table_counts(conn), before)
            self.assertEqual(svc.get_household(conn, household_id)["road_addr"], "가상시 연꽃로 11")
            self.assert_family_links(conn, household_id, member_id, spirit, registration)
            self.assertFalse(any(row["name"] == "가상해오름" for row in svc.members(conn, household_id)))
            self.assertEqual([tuple(row) for row in conn.execute(
                "SELECT entity, entity_id, fields_json FROM import_change")],
                [("household", household_id, '["road_addr"]')])
        before_replay = self.db_path.read_bytes()
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', html)[1]
        self.import_post(extension, data, "commit", review_token=token)
        self.assertEqual(self.db_path.read_bytes(), before_replay)

    def test_import_replay_reports_skipped_family_row_csv(self):
        self.check_skipped_family_replay("csv", transfer.write_csv)

    def test_import_replay_reports_skipped_family_row_xlsx(self):
        self.check_skipped_family_replay("xlsx", transfer.write_xlsx)

    def test_import_replay_skipped_row_can_be_applied_later(self):
        for only_family_row in (False, True):
            with self.subTest(only_family_row=only_family_row), self.connection() as conn:
                household_id, member_id, spirit, registration, rows = self.family_fixture(conn)
                if only_family_row:
                    del rows[1]
                row_number = len(rows)
                data = transfer.write_csv(rows)
                filename = "fictional.csv"
                actor = auth.get_user(conn, self.user_ids["admin"])
                choice_key = f"family_{row_number}"
                initial = {choice_key: "skip"}
                review = transfer.dry_run(conn, filename, data, initial)
                token = transfer.review_token(conn, review, initial, actor)
                transfer.commit_import(conn, filename, data, initial, actor, token)
                self.assertEqual(transfer.dry_run(conn, filename, data).counts[transfer.SKIP], 1)

                # Local edits after the first import survive an explicit family-only retry.
                household = svc.get_household(conn, household_id)
                svc.update_household(conn, household_id, road_addr="가상시 정정로 12")
                svc.save_member(conn, household_id, household["head_member_id"], name="가상연꽃 정정")
                retry = {choice_key: "new"}
                review = transfer.dry_run(conn, filename, data, retry)
                self.assertEqual(review.counts[transfer.UPDATE], 1)
                self.assertEqual(review.counts[transfer.SAME], int(not only_family_row))
                token = transfer.review_token(conn, review, retry, actor)
                result = transfer.commit_import(conn, filename, data, retry, actor, token)
                self.assertEqual(result["actual"]["member"], result["before"]["member"] + 1)
                outcome = conn.execute("""
                    SELECT outcome, applied_hash FROM import_row_outcome WHERE file_sha256 = ? AND row_number = ?
                """, (review.digest, row_number)).fetchone()
                self.assertEqual(tuple(outcome), ("반영", review.groups[0].rows[-1].applied_hash))
                new_family, = [row for row in svc.members(conn, household_id) if row["name"] == "가상해오름"]
                member_match = conn.execute("""
                    SELECT member_id FROM import_member_match WHERE file_sha256 = ? AND row_number = ?
                """, (review.digest, row_number)).fetchone()[0]
                self.assertEqual(member_match, new_family["id"])
                replay = transfer.dry_run(conn, filename, data)
                self.assertEqual((replay.counts[transfer.SAME], replay.counts[transfer.SKIP]), (row_number - 1, 0))
                current = svc.get_household(conn, household_id)
                self.assertEqual((current["head_name"], current["road_addr"]), ("가상연꽃 정정", "가상시 정정로 12"))
                self.assert_family_links(conn, household_id, member_id, spirit, registration)

    def test_import_change_rows_cover_all_600_records(self):
        rows = [("축원번호", "대주"), *((str(i), f"가상연꽃{i}") for i in range(96001, 96301))]
        data = transfer.write_csv(rows)
        with self.connection() as conn:
            actor = auth.get_user(conn, self.user_ids["admin"])
            review = transfer.dry_run(conn, "fictional.csv", data)
            token = transfer.review_token(conn, review, {}, actor)
            result = transfer.commit_import(conn, "fictional.csv", data, {}, actor, token)
            audit, = conn.execute("SELECT * FROM audit_log WHERE action = 'import.commit'").fetchall()
            detail = json.loads(audit["detail_json"])
            self.assertEqual(audit["actor_id"], actor["id"])
            self.assertEqual(detail["sha256"], sha256(data).hexdigest())
            self.assertEqual(detail["counts"], result["counts"])
            self.assertEqual((detail["household_added"], detail["member_added"]), (300, 300))
            self.assertEqual(len(detail["households"]) + len(detail["members"]), 500)
            self.assertEqual(detail["truncated"], 100)
            self.assertIsNone(auth.verify_audit_chain(conn))
            expected_ids = {(entity, row[entity + "_id"])
                            for row in conn.execute("""
                                SELECT id AS household_id, head_member_id AS member_id FROM household
                                WHERE chukwon_no BETWEEN '096001' AND '096300'
                            """) for entity in ("household", "member")}
            changes = conn.execute("SELECT * FROM import_change").fetchall()
            self.assertEqual(len(changes), 600)
            self.assertEqual({row["audit_id"] for row in changes}, {audit["id"]})
            self.assertEqual({(row["entity"], row["entity_id"]) for row in changes}, expected_ids)
            for row in changes:
                fields = json.loads(row["fields_json"])
                self.assertIn("kind" if row["entity"] == "household" else "name", fields)
                self.assertTrue(all(field.isascii() for field in fields), fields)

    def test_import_change_rows_roll_back_with_failed_commit(self):
        tables = ("household", "member", "import_match", "import_member_match", "import_row_outcome",
                  "audit_log", "import_change")
        with self.connection() as conn:
            household_id, member_id, spirit, registration, rows = self.family_fixture(conn)
            rows.append(("97700", "가상노을", "", "", "", "", ""))
            data = transfer.write_csv(rows)
            filename = "fictional.csv"
            choices = {"family_3": "skip"}
            actor = auth.get_user(conn, self.user_ids["admin"])
            review = transfer.dry_run(conn, filename, data, choices)
            token = transfer.review_token(conn, review, choices, actor)
            before = {table: conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in tables}
            conn.execute("""
                CREATE TEMP TRIGGER reject_foundation_member_change BEFORE INSERT ON import_change
                WHEN NEW.entity = 'member'
                BEGIN SELECT RAISE(ABORT, '가상 변경 기록 실패'); END
            """)
            with self.assertRaisesRegex(sqlite3.IntegrityError, "가상 변경 기록 실패"):
                transfer.commit_import(conn, filename, data, choices, actor, token)
            for table, expected in before.items():
                self.assertEqual(conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall(), expected, table)
            self.assert_family_links(conn, household_id, member_id, spirit, registration)
            conn.execute("DROP TRIGGER reject_foundation_member_change")
            result = transfer.commit_import(conn, filename, data, choices, actor, token)
            self.assertEqual(result["counts"][transfer.SKIP], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM import_change").fetchone()[0], 3)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_foundation_round_trip_preserves_lunar_dates_and_status(self):
        birth = {"calendar": "음", "birth_y": 1990, "birth_m": 5, "birth_d": 30}
        with self.connection() as conn:
            household_id, member_id, spirit, active, _ = self.family_fixture(conn)
            svc.save_member(conn, household_id, member_id, **birth)
            event = svc.get_registration(conn, active)["event_id"]
            cancelled = svc.create_registration(conn, event, household_id, member_ids=(member_id,))
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (cancelled,))
            conn.execute("""
                INSERT INTO living_rite (household_id, member_id, registration_id, kind, patron_name, calendar,
                                         leap_month, rite_y, rite_m, rite_d, created_at, updated_at)
                VALUES (?, ?, ?, '생전예수재', '가상솔잎', '음', 1, 2025, 6, 12, ?, ?)
            """, (household_id, member_id, active, db.now().isoformat(), db.now().isoformat()))

        for extension in ("csv", "xlsx"):
            with self.subTest(format=extension):
                status, _, payload = self.request_bytes(f"/export/members.{extension}")
                self.assertEqual(status, 200)
                fresh = self.db_path.with_name(f"fresh-{extension}.db")
                with closing(db.connect(fresh)) as conn:
                    db.init(conn)
                    auth.create_user(conn, "admin", "가상 관리자", auth.ADMIN, self.passwords["admin"])
                    self.assertFalse(svc.search_households(conn))
                with patch.object(self.server, "db_path", fresh), patch.dict(self.cookies):
                    self.cookies["admin"] = self.login_as("admin")
                    status, _, html = self.upload(f"fictional.{extension}", payload)
                    self.assertEqual(status, 200, html)
                    token = re.search(r'name="review_token" value="([0-9a-f]{64})"', html)[1]
                    result = self.import_post(extension, payload, "commit", review_token=token)
                    self.assertIn("가져오기 대조 결과", result)
                with closing(db.connect(fresh)) as conn:
                    member, = conn.execute("SELECT * FROM member WHERE name = ?", ("가상솔잎",))
                    self.assertEqual({key: member[key] for key in birth}, birth)
                    self.assertEqual(svc.get_household(conn, member["household_id"])["head_name"], "가상연꽃")

        # SQLite recovery covers the linked records outside the member workbook format.
        backup = self.db_path.with_name("fictional-full-backup.db")
        recovered = self.db_path.with_name("fictional-recovered.db")
        maintenance.backup_database(self.db_path, backup)
        maintenance.restore_database(recovered, backup, "admin", self.passwords["admin"])
        with closing(db.connect(recovered)) as conn:
            member = svc.get_member(conn, household_id, member_id)
            self.assertEqual({key: member[key] for key in birth}, birth)
            self.assert_family_links(conn, household_id, member_id, spirit, active)
            self.assertEqual([svc.get_registration(conn, row_id)["status"] for row_id in (active, cancelled)],
                             ["접수", "취소"])
            rite, = conn.execute("""
                SELECT calendar, leap_month, rite_y, rite_m, rite_d, member_id, registration_id
                FROM living_rite WHERE household_id = ?
            """, (household_id,))
            self.assertEqual(tuple(rite), ("음", 1, 2025, 6, 12, member_id, active))

    def test_foundation_restore_checks_schema_before_replacing_data(self):
        snapshot = self.db_path.with_name("fictional-snapshot.db")
        maintenance.backup_database(self.db_path, snapshot)
        self.household("가상 백업 이후 대주")
        before = self.db_path.read_bytes()
        cases = (
            ("newer", f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}", "더 최신 버전"),
            ("missing-column", "ALTER TABLE schedule DROP COLUMN title", "백업에 필요한 열이 없습니다. schedule.title"),
        )
        for label, mutation, error in cases:
            with self.subTest(backup=label):
                incompatible = self.db_path.with_name(f"fictional-{label}.db")
                incompatible.write_bytes(snapshot.read_bytes())
                with closing(db.connect(incompatible)) as conn:
                    conn.execute(mutation)
                backup_before = incompatible.read_bytes()
                with self.assertRaisesRegex(ValueError, re.escape(error)):
                    maintenance.restore_database(self.db_path, incompatible, "admin", self.passwords["admin"])
                self.assertEqual(self.db_path.read_bytes(), before)
                self.assertEqual(incompatible.read_bytes(), backup_before)
                self.assertFalse(list(self.db_path.parent.glob("*.pre-restore-*")))

    def test_foundation_stale_import_confirmation_rejected_after_file_or_row_change(self):
        with self.connection() as conn:
            household_id, member_id, spirit, registration, rows = self.family_fixture(conn)
        payload = transfer.write_csv(rows)
        self.confirm_skip("csv", payload)
        choices = {"choice_family_3": "new"}
        review = self.import_post("csv", payload, "review", **choices)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        commit = {"stage": "commit", "extension": ".csv", "review_token": token, **choices}

        for change in ("file", "row"):
            with self.subTest(change=change):
                if change == "file":
                    modified = payload + b"\r\n"
                    self.assertEqual([row for row in transfer.read_csv(modified) if row], transfer.read_csv(payload))
                else:
                    modified = payload
                    with self.connection() as conn:
                        svc.save_member(conn, household_id, member_id, relation="손자")
                before = self.db_path.read_bytes()
                status, _, html = self.request("/admin/import", {
                    **commit, "payload": urlsafe_b64encode(modified).decode(),
                })
                self.assertEqual(status, 409, html)
                self.assertIn("다시 검토해 주세요.", html)
                self.assertEqual(self.db_path.read_bytes(), before)

        review = self.import_post("csv", payload, "review", **choices)
        current = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        self.assertNotEqual(token, current)
        result = self.import_post("csv", payload, "commit", review_token=current, **choices)
        self.assertIn("가져오기 대조 결과", result)
        with self.connection() as conn:
            self.assert_family_links(conn, household_id, member_id, spirit, registration)
            self.assertIn("가상해오름", {member["name"] for member in svc.members(conn, household_id)})

    def test_foundation_export_excludes_removed_members(self):
        with self.connection() as conn:
            household_id = svc.create_household(conn, "가상연꽃")
            removed_id = svc.save_member(conn, household_id, name="가상삭제가족", relation="자")
            kept_id = svc.save_member(conn, household_id, name="가상유지가족", relation="자")
        for extension, reader in (("csv", transfer.read_csv), ("xlsx", transfer.read_xlsx)):
            with self.subTest(format=extension):
                status, _, payload = self.request_bytes(f"/export/members.{extension}")
                self.assertEqual(status, 200)
                header, *rows = reader(payload)
                self.assertIn(str(removed_id), {row[header.index("가족번호")] for row in rows})
        self.submit(f"/chukwon/{household_id}/member/{removed_id}/delete", {}, "member-deleted")
        for extension, reader in (("csv", transfer.read_csv), ("xlsx", transfer.read_xlsx)):
            with self.subTest(format=extension):
                status, _, payload = self.request_bytes(f"/export/members.{extension}")
                self.assertEqual(status, 200)
                header, *rows = reader(payload)
                exported = {row[header.index("가족번호")]: row[header.index("성명")] for row in rows}
                self.assertNotIn(str(removed_id), exported)
                self.assertNotIn("가상삭제가족", exported.values())
                self.assertEqual(exported[str(kept_id)], "가상유지가족")

    def test_foundation_walkthrough_labels_exist(self):
        from walkthroughs.scenarios.foundation_import import LABELS

        with self.connection() as conn:
            *_, rows = self.family_fixture(conn)
        data = transfer.write_csv(rows)
        status, _, ambiguous = self.upload("fictional.csv", data)
        self.assertEqual(status, 200)
        review, result = self.confirm_skip("csv", data)
        status, _, replay = self.upload("fictional.csv", data)
        self.assertEqual(status, 200)
        rendered = {f"/admin/import#{stage}": FormHTML(html) for stage, html in
                    (("ambiguous", ambiguous), ("review", review), ("result", result), ("replay", replay))}
        rendered["/admin/import"] = FormHTML(self.get("/admin/import", "자료 가져오기"))
        for path, label, role in LABELS:
            with self.subTest(path=path, label=label):
                page = rendered[path]
                if role:
                    self.assertIn(label, page.elements[role])
                else:
                    controls = [control for control in page.controls if page.labels[control.get("id")] == [label]]
                    self.assertEqual(len(controls), 1)
