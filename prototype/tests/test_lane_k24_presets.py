"""개인 회계 출력 조건의 저장, 권한, 범위, 복원을 검증한다."""

from contextlib import closing
from html import unescape
import json
import re
from urllib.parse import urlencode

from test_web import WebFixture, db, svc
from kumgang import maintenance


PRESETS = "/accounting/presets"
FIELDS = {"label": "가상 월 계표", "report": "계표", "kind": "월", "period": "2030-02"}
REMOVED = "계정과목이 삭제되어 이 조건을 사용할 수 없습니다."
REOPEN = "저장한 보고서 조건 목록을 다시 열어 선택해 주세요."


class AccountingReportPresetHTTP(WebFixture):
    in_process = True

    def account(self, name):
        with closing(db.connect(self.db_path)) as conn:
            return next(row["id"] for row in svc.accounts(conn) if row["name"] == name and row["level"] == "목")

    def save(self, fields, user="admin"):
        status, response, body = self.request(PRESETS, FIELDS | fields, self.as_user(user))
        self.assertEqual(status, 303, body)
        self.assertEqual(response["Location"], PRESETS + "?notice=accounting-report-preset-saved")
        with closing(db.connect(self.db_path)) as conn:
            preset_id = conn.execute("""
                SELECT id FROM accounting_report_preset WHERE owner_id = ? ORDER BY id DESC LIMIT 1
            """, (self.user_ids[user],)).fetchone()[0]
        return f"{PRESETS}/{preset_id}"

    def preset_actions(self, path, user="admin"):
        status, _, page = self.request(PRESETS, headers=self.as_user(user))
        self.assertEqual(status, 200)
        reference = re.escape(path)
        preview = unescape(re.search(rf'href="({reference}\?review_token=[0-9a-f]{{64}})"', page)[1])
        remove = re.search(rf'action="{reference}/remove"[^>]*><input name="review_token" value="([0-9a-f]{{64}})"',
                           page)[1]
        return preview, {"review_token": remove}

    def assert_stale(self, result):
        status, _, body = result
        self.assertEqual(status, 409)
        self.assertIn(REOPEN, body)
        self.assertIn(f'href="{PRESETS}"', body)
        self.assertNotIn("print-stack", body)

    def insert_account(self, name, *, account_id=None):
        with closing(db.connect(self.db_path)) as conn:
            parent = next(row["parent_id"] for row in svc.accounts(conn) if row["name"] == "시주금")
            return conn.execute("""
                INSERT INTO account (id, parent_id, level, name, direction) VALUES (?, ?, '목', ?, '수입')
            """, (account_id, parent, name)).lastrowid

    def test_exact_reports_keep_fixed_period_and_format_options(self):
        account_id = self.insert_account("가상 비교 수입")
        other_id = self.account("기도")
        with closing(db.connect(self.db_path)) as conn:
            for day, aid, amount, memo in (
                ("2030-01-30", account_id, 1600, "가상 이전 기간"),
                ("2030-02-06", account_id, 4200, "가상 선택 거래"),
                ("2030-02-06", other_id, 9200, "가상 다른 과목"),
                ("2030-03-01", account_id, 8800, "가상 다음 기간"),
            ):
                svc.add_ledger(conn, tx_date=day, amount=amount, account_id=aid, direction="수입", memo=memo)

        schedule = self.save({"direction": "수입", "account_id": account_id,
                              "payment_date": "2030-02-07", "show_balance": "1", "include_balance": "1"})
        scope = "2030-02-01 ~ 2030-02-28 · 수입"
        page = self.get(self.preset_actions(schedule)[0] + "&kind=%EB%85%84&period=2026", scope)
        self.assertIn("계표 미리보기", page)
        self.assertIn("결제일자 2030-02-07", page)
        self.assertIn("5,800원", page)
        self.assertNotIn("9,200원", page)
        self.assertNotIn("8,800원", page)
        self.assertIn(f'href="{PRESETS}"', page)

        resolution = self.save({"label": "가상 결의서", "report": "결의서", "kind": "일", "period": "2030-02-06",
                                "direction": "수입", "account_id": account_id, "include_balance": "forged"})
        page = self.get(self.preset_actions(resolution)[0], "수입결의서")
        self.assertIn("2030-02-06 ~ 2030-02-06 · 수입", page)
        self.assertIn("결제일자 2030-02-06", page)
        self.assertIn("가상 선택 거래", page)
        self.assertNotIn("가상 다른 과목", page)
        self.assertNotIn("기간 전 장부잔액", page)

        ledger = self.save({"label": "가상 원장", "report": "총계정원장", "kind": "년", "period": "2030",
                            "account_id": account_id, "payment_date": "forged"})
        page = self.get(self.preset_actions(ledger)[0], "총계정원장 미리보기")
        self.assertIn("2030-01-01 ~ 2030-12-31", page)
        self.assertIn("가상 다음 기간", page)
        self.assertNotIn("가상 다른 과목", page)
        self.assertNotIn("결제일자", page)
        with closing(db.connect(self.db_path)) as conn:
            data = conn.execute("SELECT options_json FROM accounting_report_preset ORDER BY id").fetchall()
            self.assertEqual([json.loads(row[0]) for row in data],
                             [{"payment_date": "2030-02-07", "show_balance": "1", "include_balance": "1"},
                              {"payment_date": None}, {}])

    def test_ownership_viewer_and_remove_replays(self):
        admin = self.save({})
        clerk_headers = self.as_user("clerk")
        viewer_headers = self.as_user("viewer")
        self.assertNotIn(FIELDS["label"], self.request(PRESETS, None, clerk_headers)[2])
        self.assertEqual(self.request(admin, None, clerk_headers)[0], 404)
        self.assertEqual(self.request(admin + "/remove", {}, clerk_headers)[0], 404)
        self.assertEqual(self.request(PRESETS, None, viewer_headers)[0], 403)
        self.assertEqual(self.request(PRESETS, FIELDS, viewer_headers)[0], 403)
        self.assertEqual(self.request(admin, None, viewer_headers)[0], 403)
        self.assertNotIn("저장한 보고서 조건", self.request("/accounting", None, viewer_headers)[2])
        clerk = self.save({}, "clerk")
        self.assertEqual(self.request(clerk)[0], 404)
        clerk_preview, clerk_remove = self.preset_actions(clerk, "clerk")
        self.assertEqual(self.request(clerk_preview, None, clerk_headers)[0], 200)
        self.assertEqual(self.request(clerk + "/remove", clerk_remove)[0], 404)

        admin_preview, admin_remove = self.preset_actions(admin)
        self.assert_stale(self.request(admin))
        self.assert_stale(self.request(admin + "/remove", {}))
        self.assert_stale(self.request(admin + "/remove", {"review_token": "임의"}))
        self.assert_stale(self.request(admin + "/remove", {"review_token": admin_preview.rsplit("=", 1)[1]}))
        self.assert_stale(self.request(admin + "?review_token=" + admin_remove["review_token"]))
        self.submit(admin + "/remove", admin_remove, "accounting-report-preset-removed")
        self.assertEqual(self.request(admin + "/remove", {})[0], 404)
        self.assertEqual(self.request(admin)[0], 404)
        new = self.save({})
        self.assertNotEqual(new, admin)
        self.assertEqual(self.request(admin + "/remove", {})[0], 404)
        self.assertEqual(self.request(self.preset_actions(new)[0])[0], 200)
        with closing(db.connect(self.db_path)) as conn:
            rows = conn.execute("""
                SELECT actor_id, action FROM audit_log WHERE entity = 'accounting_report_preset' ORDER BY id
            """).fetchall()
            admin_id, clerk_id = self.user_ids["admin"], self.user_ids["clerk"]
            self.assertEqual([tuple(row) for row in rows], [
                (admin_id, "report_presets.index"), (clerk_id, "report_presets.index"),
                (admin_id, "report_presets.remove"), (admin_id, "report_presets.index"),
            ])

    def test_renamed_removed_and_reused_account(self):
        account_id = self.insert_account("가상 기존 과목")
        path = self.save({"direction": "수입", "account_id": account_id})
        self.submit(f"/accounting/accounts/{account_id}",
                    {"original_name": "가상 기존 과목", "name": "가상 이름 정정"}, "account-renamed")
        preview, delete_review = self.preset_actions(path)
        self.assertIn("가상 이름 정정", self.get(preview, "계표 미리보기"))
        with closing(db.connect(self.db_path)) as conn:
            conn.execute("DELETE FROM account WHERE id = ?", (account_id,))
            row = conn.execute("SELECT account_id, account_scoped FROM accounting_report_preset").fetchone()
            self.assertEqual(tuple(row), (None, 1))

        self.insert_account("가상 새 과목", account_id=account_id)
        status, _, html = self.request(preview + f"&account_id={account_id}&direction=")
        self.assertEqual(status, 422)
        self.assertIn(REMOVED, html)
        self.assertNotIn("print-stack", html)
        self.assertNotIn("가상 새 과목", html)
        listed = self.get(PRESETS, REMOVED)
        self.assertNotIn(f'href="{path}?review_token=', listed)
        self.assertIn(f'action="{path}/remove"', listed)
        self.assert_stale(self.request(path + "/remove", delete_review))
        entire = self.save({"label": "가상 전체 계정"})
        self.assertIn("전체 계정", self.get(self.preset_actions(entire)[0], "계표 미리보기"))

    def test_never_passes_person_filters_or_forged_site_and_owner(self):
        sensitive = {"name": "가상민감이름", "payer_name": "가상입금자", "chukwon_no": "9999999",
                     "phone": "010-0000-8888", "household_id": "12345", "site_id": "1024",
                     "owner_id": self.user_ids["clerk"], "from_date": "2050-01-01", "memo": "가상민감본문"}
        page = self.get("/accounting?" + urlencode(sensitive), "저장한 보고서 조건")
        link = unescape(re.search(r'href="(/accounting/presets[^"]*)"', page).group(1))
        for field in sensitive:
            self.assertNotIn(field + "=", link)
        listed = self.get(link, "보고서 조건 추가")
        for field in sensitive:
            self.assertNotIn(f'name="{field}"', listed)
        path = self.save(sensitive | {"label": "가상 <설정>"})
        self.assertIn("가상 &lt;설정&gt;", self.get(PRESETS, "내 보고서 조건"))
        preview, _ = self.preset_actions(path)
        self.assertIn("2030-02-01 ~ 2030-02-28", self.get(preview + "&" + urlencode(sensitive), "계표 미리보기"))
        with closing(db.connect(self.db_path)) as conn:
            saved = dict(conn.execute("SELECT * FROM accounting_report_preset").fetchone())
            self.assertEqual(saved["owner_id"], self.user_ids["admin"])
            detail = conn.execute("""
                SELECT detail_json FROM audit_log WHERE entity = 'accounting_report_preset'
            """).fetchone()[0]
            for field in sensitive.keys() - {"owner_id"}:
                self.assertNotIn(f'"{field}"', json.dumps(saved))
                self.assertNotIn(f'"{field}"', detail)
            self.assertNotIn("가상 <설정>", detail)

    def test_scope_requires_an_explicit_valid_period_and_account(self):
        for changes in (
            {"kind": "월", "period": ""}, {"kind": "이번 달", "period": "2030-02"}, {"period": "2030-02-30"},
            {"report": "임의 보고서"}, {"account_id": "99999"}, {"account_id": self.account("시주금"), "direction": "지출"},
            {"payment_date": "2030-02-30"}, {"show_balance": "임의"},
        ):
            with self.subTest(changes=changes):
                status, _, page = self.request(PRESETS, FIELDS | changes)
                self.assertEqual(status, 422)
                self.assertIn("보고서 조건 추가", page)
        invalid_account = self.get(PRESETS + "?account_id=99999", "사용할 수 없는 계정과목")
        self.assertRegex(invalid_account, r'<option value="99999" selected(?:="selected")?>')
        self.assertEqual(self.request(PRESETS, FIELDS | {"account_id": "99999"})[0], 422)
        self.save({})
        self.assertEqual(self.request(PRESETS, FIELDS)[0], 422)
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM accounting_report_preset").fetchone()[0], 1)

    def test_native_restore_reads_legacy_and_keeps_current_personal_scope(self):
        backup, legacy = (self.db_path.with_name(name) for name in ("backup-v23.db", "restored-v24.db"))
        with closing(db.connect(self.db_path)) as conn:
            original_household = tuple(conn.execute("SELECT * FROM household ORDER BY id LIMIT 1").fetchone())
            conn.execute("DROP TABLE accounting_report_preset")
            conn.execute("PRAGMA user_version = 23")
        original = self.db_path.read_bytes()
        maintenance.backup_database(self.db_path, backup)
        retained_backup = backup.read_bytes()
        maintenance.restore_database(legacy, backup, "admin", self.passwords["admin"])
        self.assertEqual(self.db_path.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), retained_backup)
        self.db_path = self.server.db_path = legacy
        self.cookies["admin"] = self.login_as("admin")

        with closing(db.connect(legacy)) as conn:
            self.assertEqual(db.check_schema_version(conn), db.SCHEMA_VERSION)
            self.assertEqual(tuple(conn.execute("SELECT * FROM household ORDER BY id LIMIT 1").fetchone()),
                             original_household)
            self.assertEqual(conn.execute("SELECT count(*) FROM accounting_report_preset").fetchone()[0], 0)
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())

        path = self.save({"account_id": self.account("시주금")})
        backup, current = (legacy.with_name(name) for name in ("backup-v24.db", "recovered-v24.db"))
        maintenance.backup_database(legacy, backup)
        maintenance.restore_database(current, backup, "admin", self.passwords["admin"])
        self.db_path = self.server.db_path = current
        self.cookies["admin"] = self.login_as("admin")
        self.assertIn("시주금", self.get(self.preset_actions(path)[0], "계표 미리보기"))

    def test_stale_tab_cannot_open_or_delete_preset_after_older_restore_reuses_id(self):
        backup = self.db_path.with_name("before-preset.db")
        maintenance.backup_database(self.db_path, backup)
        old_path = self.save({"label": "가상 이전 계표", "account_id": self.account("시주금")})
        old_preview, old_remove = self.preset_actions(old_path)
        self.get(old_preview, "2030-02-01 ~ 2030-02-28")
        old_cookie = self.cookies["admin"]

        maintenance.restore_database(self.db_path, backup, "admin", self.passwords["admin"])
        self.assertEqual(self.request(PRESETS)[0], 303)
        self.cookies["admin"] = self.login_as("admin")
        self.assertNotEqual(self.cookies["admin"], old_cookie)
        replacement = self.save({"label": "가상 복원 이후 계표", "period": "2030-03"})
        self.assertEqual(replacement, old_path)

        self.assert_stale(self.request(old_preview))
        self.assert_stale(self.request(old_path + "/remove", old_remove))
        preview, remove = self.preset_actions(replacement)
        self.assertIn("전체 계정", self.get(preview, "2030-03-01 ~ 2030-03-31"))
        self.submit(replacement + "/remove", remove, "accounting-report-preset-removed")
        with closing(db.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM accounting_report_preset").fetchone()[0], 0)
            count = conn.execute("SELECT count(*) FROM audit_log WHERE action = 'report_presets.remove'").fetchone()[0]
            self.assertEqual(count, 1)
