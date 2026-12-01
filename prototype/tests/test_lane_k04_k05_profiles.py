"""Household workplace and family names/notes through existing entry points."""

from contextlib import closing
import unittest
from urllib.parse import urlsplit

from kumgang import maintenance, transfer
from test_web import WebFixture, db, svc


class ProfileMigrationTests(unittest.TestCase):
    def test_profile_upgrade_preserves_old_household_and_family_and_restore_contract(self):
        with closing(db.connect(":memory:")) as conn:
            conn.executescript(db.SCHEMA)
            conn.execute("""
                INSERT INTO household (id, chukwon_no, kind, memo, created_on)
                VALUES (11, '000321', '신도', '가상 종전 비고', '2025-12-31')
            """)
            conn.execute("""
                INSERT INTO member (id, household_id, name, relation, calendar, ord)
                VALUES (33, 11, '가상 대주', '본인', '양', 1)
            """)
            conn.execute("UPDATE household SET head_member_id = 33 WHERE id = 11")
            conn.execute("PRAGMA user_version = 7")
            db.init(conn)
            record = svc.get_household(conn, 11)
            person = svc.get_member(conn, 11, 33)
            self.assertEqual((record["head_member_id"], record["memo"], person["name"]),
                             (33, "가상 종전 비고", "가상 대주"))
            self.assertTrue(all(record[key] == "" for key in db.PROFILE_COLUMNS["household"]))
            self.assertTrue(all(person[key] == "" for key in db.PROFILE_COLUMNS["member"]))
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        required = maintenance.required_columns()
        older = maintenance.snapshot_structure(16, required)[1]
        modern = maintenance.snapshot_structure(db.SCHEMA_VERSION, required)[1]
        for table, columns in db.PROFILE_COLUMNS.items():
            self.assertTrue(set(columns).isdisjoint(older[table]))
            self.assertTrue(set(columns).issubset(modern[table]))


class ProfileFieldsHTTP(WebFixture):
    in_process = True

    def test_optional_profile_fields_save_on_existing_household_and_family_forms(self):
        legacy_household = {"kind": "신도", "phone": "02-000-1000", "mobile": "010-0000-1000"}
        extra = {"area_code": "02", "workplace": "가상 <안내실>", "workplace_address": "가상 직장길 12"}
        self.get("/chukwon/new", "지역번호")
        destination = self.submit("/chukwon/new", {**legacy_household, "head_name": "가상 대주", **extra},
                                  "household-saved")
        household_path = urlsplit(destination).path
        household_id = int(household_path.rsplit("/", 1)[1])
        self.get(destination, "가상 &lt;안내실&gt;")
        self.submit(household_path, legacy_household, "household-saved")
        with closing(db.connect(self.db_path)) as conn:
            record = svc.get_household(conn, household_id)
            self.assertEqual({key: record[key] for key in extra}, extra)
        self.submit(household_path, {**legacy_household, "workplace_address": ""}, "household-saved")

        legacy_family = {"name": "가상 가족", "relation": "자녀", "calendar": "양", "ord": 2}
        extras = {"dharma_name": "가상 <선명>", "family_note": "가상 <인수 메모>\n다음 줄"}
        self.get(f"{household_path}/member/new", "법명(불명)")
        self.submit(f"{household_path}/member/new", {**legacy_family, **extras}, "member-saved")
        self.get(household_path, "가상 &lt;선명&gt;")
        with closing(db.connect(self.db_path)) as conn:
            person = next(row for row in svc.members(conn, household_id) if row["name"] == legacy_family["name"])
        member_path = f'{household_path}/member/{person["id"]}'
        self.get(member_path, "가상 &lt;인수 메모&gt;")
        self.submit(member_path, legacy_family, "member-saved")
        with closing(db.connect(self.db_path)) as conn:
            person = svc.get_member(conn, household_id, person["id"])
            self.assertEqual({key: person[key] for key in extras}, extras)
            self.assertEqual(svc.get_household(conn, household_id)["workplace_address"], "")
        self.submit(member_path, {**legacy_family, "family_note": ""}, "member-saved")
        with closing(db.connect(self.db_path)) as conn:
            person = svc.get_member(conn, household_id, person["id"])
            self.assertEqual((person["dharma_name"], person["family_note"]), (extras["dharma_name"], ""))
            details = conn.execute("SELECT detail_json FROM audit_log WHERE entity_id = ? AND entity = 'member'",
                                   (person["id"],)).fetchall()
            self.assertFalse(any("인수 메모" in row[0] for row in details))

    def import_rows(self, conn, filename, matrix):
        writer = transfer.write_xlsx if filename.endswith(".xlsx") else transfer.write_csv
        data = writer(matrix)
        actor = conn.execute("SELECT * FROM app_user WHERE id = ?", (self.user_ids["admin"],)).fetchone()
        preview = transfer.dry_run(conn, filename, data)
        self.assertTrue(preview.ready, preview.results)
        token = transfer.review_token(conn, preview, {}, actor)
        return transfer.commit_import(conn, filename, data, {}, actor, token)

    def test_profile_exchange_accepts_local_name_alias_and_preserves_omitted_columns(self):
        with closing(db.connect(self.db_path)) as conn:
            for extension, alias in (("csv", "불명"), ("xlsx", "법명(불명)")):
                with self.subTest(extension=extension):
                    name = f"가상 대주 {extension}"
                    household_id = svc.create_household(conn, name, mobile="010-0000-9317")
                    record = svc.get_household(conn, household_id)
                    head_id = record["head_member_id"]
                    headers = ("축원번호", "대주", "성명", "가족번호", "휴대전화", "신도 구분")
                    basis = (record["chukwon_no"], name, name, head_id, record["mobile"], "신도")
                    fields = ("지역번호", "직장", "직장주소", alias, "가족 비고")
                    values = ("02", "가상 업무실", "가상 업무길 5", "가상 법명", "=직접 입력한 가상 메모")
                    self.import_rows(conn, f"with-profile.{extension}", [(*headers, *fields), (*basis, *values)])
                    self.import_rows(conn, f"legacy.{extension}", [headers, (*basis[:-1], "비신도")])
                    updated = svc.get_household(conn, household_id)
                    person = svc.get_member(conn, household_id, head_id)
                    self.assertEqual(updated["kind"], "비신도")
                    self.assertEqual(tuple(updated[key] for key in ("area_code", "workplace", "workplace_address")),
                                     values[:3])
                    self.assertEqual((person["dharma_name"], person["family_note"]), values[3:])
                    exported = list(transfer.member_export_rows(conn, contacts=True))
                    titles = exported[0]
                    self.assertEqual(titles.index("가족번호"), 18)
                    target = next(row for row in exported[1:] if row[0] == record["chukwon_no"])
                    self.assertEqual(tuple(target[titles.index(key)] for key in transfer.PROFILE_HEADERS), values)
                    protected = next(transfer.member_export_rows(conn, contacts=False))
                    self.assertTrue(set(transfer.PROFILE_HEADERS).isdisjoint(protected))
                    clearing = (*headers, "법명", "가족 비고"), (*basis[:-1], "비신도", "", "")
                    self.import_rows(conn, f"clear-profile.{extension}", clearing)
                    changed = svc.get_member(conn, household_id, head_id)
                    self.assertEqual((changed["dharma_name"], changed["family_note"]), ("", ""))

    def test_profile_exchange_rejects_duplicate_aliases_for_same_field(self):
        duplicate = transfer.write_csv([("대주", "법명", "불명"), ("가상 대주", "가상 이름 A", "가상 이름 B")])
        with self.assertRaisesRegex(svc.RuleError, "열 이름"):
            transfer.parsed_groups("duplicate.csv", duplicate)
