"""삭제 보호, 납부자 확인 및 로컬 접근 제어를 검증한다."""

from base64 import b64decode
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
from unittest.mock import patch

from test_round3 import donor_review
from test_web import PROTOTYPE, WebFixture, auth, db, seed, svc, web


class RoundFourHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def donation(self, payer_name):
        with self.connection() as conn:
            account = conn.execute("SELECT id FROM account WHERE level = '목' AND name = '시주금'").fetchone()[0]
            return svc.add_ledger(conn, tx_date="2026-04-01", direction="수입", account_id=account,
                                  amount=25_000, household_id=1, payer_name=payer_name)

    def receipt_fields(self, payer="가상입금인"):
        return {"household": 1, "year": 2026, "ledger_ids": [self.donation(payer)], "donor_name": "김하늘"}

    def review(self, fields, message="납부자와 기부자가 다른 내역을 확인해 주세요."):
        status, _, body = self.request("/receipts/new", fields)
        self.assertEqual(status, 422)
        self.assertIn(message, body)
        return donor_review(body)

    def assert_no_receipts(self):
        with self.connection() as conn:
            self.assertEqual(svc.receipts(conn), [])

    def test_delete_household_with_unpaid_registration_returns_422(self):
        path, household_id, _ = self.household("가상미수대주")
        event, slot, _ = self.intake_data()
        with self.connection() as conn:
            head_id = svc.get_household(conn, household_id)["head_member_id"]
            registration_id = svc.create_registration(conn, event["id"], household_id,
                                                       member_ids=[head_id], slot_id=slot["id"])
        status, headers, body = self.request(f"{path}/delete", {})
        self.assertEqual(status, 422)
        self.assertNotIn("Location", headers)
        self.assertIn('role="alert"', body)
        self.assertIn("진행 중인 행사 접수가 있는 축원은 삭제할 수 없습니다.", body)
        with self.connection() as conn:
            self.assertEqual(svc.get_household(conn, household_id)["head_name"], "가상미수대주")
            registration = svc.get_registration(conn, registration_id)
            self.assertEqual(registration["slot_id"], slot["id"])
            self.assertGreater(registration["outstanding"], 0)
            self.assertTrue(any(row["id"] == slot["id"] and row["registration_id"] == registration_id
                                for row in svc.lamp_slots(conn, event["id"])))

    def test_receipt_direct_post_with_bare_confirmation_is_rejected(self):
        self.review({**self.receipt_fields(), "donor_confirmed": "1"})
        self.assert_no_receipts()

    def test_receipt_confirmation_invalid_after_selection_change(self):
        fields = self.receipt_fields()
        token = self.review(fields)
        updated = {**fields, "ledger_ids": [self.donation("가상다른입금인")],
                   "donor_confirmed": "1", "donor_review": token}
        self.assertNotEqual(self.review(updated), token)
        self.assert_no_receipts()

    def test_receipt_confirmation_invalid_after_donor_change(self):
        fields = self.receipt_fields()
        token = self.review(fields)
        updated = {**fields, "donor_name": "가상새기부자", "donor_confirmed": "1", "donor_review": token}
        self.assertNotEqual(self.review(updated), token)
        self.assert_no_receipts()

        matching = {**updated, "donor_name": "가상입금인"}
        self.assertNotEqual(self.review(matching, "선택한 기부 내역과 기부자 정보를 다시 확인해 주세요."), token)
        self.assert_no_receipts()

    def test_receipt_blank_payer_requires_review(self):
        fields = self.receipt_fields("")
        self.review(fields, "입금자 미입력(대주 기본값)")
        with self.connection() as conn:
            row = svc.get_ledger(conn, fields["ledger_ids"][0])
            self.assertEqual((row["payer_name"], row["payer_defaulted"]), ("김하늘", 1))
        self.assert_no_receipts()

    def test_receipt_reviewed_mismatch_issues_and_voids(self):
        fields = self.receipt_fields()
        fields.update(donor_confirmed="1", donor_review=self.review(fields))
        location = self.submit("/receipts/new", fields, "receipt-issued")
        self.get(location, "25,000원")
        void = location.split("?")[0].removesuffix("/print") + "/void"
        self.submit(void, {"reason": "가상 정정"}, "receipt-voided")
        self.get(location, 'class="void-watermark">취소')
        self.assertNotEqual(self.submit("/receipts/new", fields, "receipt-issued"), location)

    def test_receipt_confirmation_is_bound_to_the_signed_in_user(self):
        fields = self.receipt_fields()
        token = self.review(fields)
        clerk = self.as_user("clerk")
        status, _, body = self.request("/receipts/new", {**fields, "donor_confirmed": "1", "donor_review": token},
                                       headers=clerk)
        self.assertEqual(status, 422)
        self.assertNotEqual(donor_review(body), token)
        self.assert_no_receipts()

    def test_password_hash_is_salted_scrypt_and_verifies(self):
        password = self.passwords["admin"]
        left, right = auth.password_hash(password), auth.password_hash(password)
        scheme, n, r, p, salt, digest = left.split("$")
        self.assertEqual((scheme, n, r, p), ("scrypt", "16384", "8", "1"))
        raw_salt = b64decode(salt)
        self.assertEqual(len(raw_salt), 16)
        self.assertNotEqual(salt, right.split("$")[4])
        self.assertEqual(b64decode(digest), hashlib.scrypt(password.encode(), salt=raw_salt, **auth.SCRYPT))
        self.assertTrue(auth.verify_password(password, left))
        self.assertFalse(auth.verify_password(self.passwords["viewer"], left))
        with self.assertRaisesRegex(svc.RuleError, "비밀번호는 10자 이상이어야 합니다."):
            auth.password_hash("짧은암호")

    def test_every_route_requires_login(self):
        with self.connection() as conn:
            before = conn.serialize()
        for pattern, name, methods in web.ROUTES:
            if name == "login":
                continue
            sample = pattern.pattern.replace("([0-9]{1,18})", "1")
            sample = sample.replace("([0-9a-f]{64})", "0" * 64)
            sample = sample.replace(r"\.", ".")
            sample = re.sub(r"\(([^|]+)\|[^)]+\)", r"\1", sample)
            self.assertTrue(pattern.fullmatch(sample))
            for method in methods:
                self.assertIn((name, method), auth.ROLE_POLICY)
            with self.subTest(path=sample):
                status, headers, _ = self.request(sample, anonymous=True)
                self.assertEqual(status, 303)
                self.assertTrue(headers["Location"].startswith("/login?next="))
                status, _, body = self.request(sample, {}, anonymous=True)
                self.assertEqual(status, 401)
                self.assertIn("로그인이 필요합니다.", body)
        with self.connection() as conn:
            self.assertEqual(conn.serialize(), before)
        self.assertEqual(self.request("/static/app.css", anonymous=True)[0], 200)
        self.assertEqual(self.request("/not-an-app-route")[0], 404)

    def test_login_failure_is_generic_and_audited_without_password(self):
        password = self.passwords["viewer"]
        output = []
        for username in ("admin", "가상미등록계정"):
            status, headers, body = self.request("/login", {"username": username, "password": password}, anonymous=True)
            self.assertEqual(status, 401)
            self.assertNotIn("Set-Cookie", headers)
            self.assertIn(auth.LOGIN_ERROR, body)
            self.assertNotIn(password, body)
            output.append(body)
        self.assertEqual(*output)
        with self.connection() as conn:
            failures = conn.execute("SELECT * FROM audit_log WHERE action = 'login.failure' ORDER BY id").fetchall()
            self.assertEqual([json.loads(row["detail_json"]) for row in failures],
                             [{"username": "admin"}, {"username": "(미등록 아이디)"}])
            self.assertTrue(all(row["actor_id"] is None for row in failures))
            self.assertNotIn(password.encode(), conn.serialize())

    def test_login_lockout_after_five_failures(self):
        start = db.now()
        for minute in (0, 2, 4, 6, 8):
            with patch.object(db, "now", return_value=start + timedelta(minutes=minute)):
                status, _, body = self.request("/login", {"username": "clerk", "password": self.passwords["admin"]},
                                               anonymous=True)
                self.assertEqual(status, 401)
                self.assertIn(auth.LOGIN_ERROR, body)
        correct = {"username": "clerk", "password": self.passwords["clerk"]}
        with patch.object(db, "now", return_value=start + timedelta(minutes=17)):
            status, _, body = self.request("/login", correct, anonymous=True)
            self.assertEqual(status, 401)
            self.assertIn(auth.LOGIN_ERROR, body)
        with patch.object(db, "now", return_value=start + timedelta(minutes=18)):
            self.assertEqual(self.request("/login", correct, anonymous=True)[0], 303)

    def test_session_cookie_flags_and_rotation_on_login(self):
        old = self.cookies["admin"]
        status, headers, _ = self.request("/login", {"username": "admin", "password": self.passwords["admin"]})
        self.assertEqual(status, 303)
        cookie, *flags = headers["Set-Cookie"].split("; ")
        self.assertEqual(flags, ["HttpOnly", "SameSite=Strict", "Path=/"])
        self.assertNotEqual(cookie, old)
        token = cookie.removeprefix("kg_session=")
        with self.connection() as conn:
            token_hashes = [row[0] for row in conn.execute("SELECT token_hash FROM session")]
            self.assertEqual(token_hashes, [hashlib.sha256(token.encode()).hexdigest()])
            self.assertNotIn(token.encode(), conn.serialize())
        self.assertEqual(self.request("/", headers={"Cookie": old})[0], 303)
        self.assertEqual(self.request("/", headers={"Cookie": cookie})[0], 200)

    def test_logout_and_idle_expiry_invalidate_session(self):
        with self.connection() as conn:
            seen = datetime.fromisoformat(conn.execute("SELECT last_seen FROM session").fetchone()[0])
        with patch.object(db, "now", return_value=seen + timedelta(minutes=29)):
            self.assertEqual(self.request("/")[0], 200)
        with patch.object(db, "now", return_value=seen + timedelta(minutes=59)):
            self.assertEqual(self.request("/")[0], 303)
        viewer = self.as_user("viewer")
        status, headers, _ = self.request("/logout", {}, headers=viewer)
        self.assertEqual(status, 303)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(self.request("/", headers=viewer)[0], 303)
        with self.connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM session WHERE user_id = ?",
                                          (self.user_ids["viewer"],)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT action FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()[0], "logout")

    def test_absolute_expiry_even_with_recent_activity(self):
        with self.connection() as conn:
            session = conn.execute("SELECT * FROM session").fetchone()
            expiry = datetime.fromisoformat(session["expires_at"])
            born = datetime.fromisoformat(session["created_at"])
            self.assertEqual(expiry - born, timedelta(hours=12))
            conn.execute("UPDATE session SET last_seen = ?", ((expiry - timedelta(minutes=2)).isoformat(),))
        with patch.object(db, "now", return_value=expiry):
            self.assertEqual(self.request("/")[0], 303)

    def test_viewer_direct_post_denied_403_and_audited(self):
        viewer = self.as_user("viewer")
        self.assertEqual(self.request("/ledger/new", headers=viewer)[0], 200)
        status, _, body = self.request("/ledger/new", self.ledger_fields(), headers=viewer)
        self.assertEqual(status, 403)
        self.assertIn(auth.DENIED_ERROR, body)
        with self.connection() as conn:
            record = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual((record["actor_id"], record["actor_role"], record["action"]),
                             (self.user_ids["viewer"], auth.VIEWER, "access.denied"))
            self.assertEqual(json.loads(record["detail_json"]),
                             {"route": "ledger_editor", "method": "POST", "ids": []})
            self.assertFalse(conn.execute("SELECT 1 FROM ledger WHERE memo = '가상 권한 원장'").fetchone())

    def ledger_fields(self, amount=25_000):
        with self.connection() as conn:
            account = conn.execute("SELECT id FROM account WHERE level = '목' AND name = '시주금'").fetchone()[0]
        return {"tx_date": "2026-04-01", "direction": "수입", "account_id": account, "amount": amount,
                "memo": "가상 권한 원장", "method": "현금", "worker": "가상 담당"}

    def test_clerk_denied_admin_actions(self):
        clerk = self.as_user("clerk")
        fields = self.receipt_fields("김하늘")
        self.submit("/receipts/new", fields, "receipt-issued")
        path, household_id, _ = self.household("가상보호대주")
        event, _, _ = self.intake_data()
        for location, payload in (
            ("/receipts/1/void", {"reason": "가상 취소"}),
            ("/ledger/close", {"date": "2026-04-01"}),
            (f"{path}/delete", {}),
            (f'/events/{event["id"]}', {"name": "가상 변경"}),
        ):
            with self.subTest(path=location):
                status, _, body = self.request(location, payload, headers=clerk)
                self.assertEqual(status, 403)
                self.assertIn(auth.DENIED_ERROR, body)
        with self.connection() as conn:
            self.assertIsNone(svc.get_receipt(conn, 1)["voided_at"])
            self.assertIsNone(svc.get_close(conn, "2026-04-01"))
            self.assertEqual(svc.get_household(conn, household_id)["head_name"], "가상보호대주")
            actual = svc.get_event(conn, event["id"])
            self.assertEqual({key: event[key] for key in actual.keys()}, dict(actual))

    def test_clerk_allowed_intake_and_ledger_write(self):
        clerk = self.as_user("clerk")
        event, slot, household = self.intake_data()
        status, headers, _ = self.request("/intake", {
            "event": event["id"], "household": household["id"], "member_ids": [household["head_member_id"]],
            "slot_id": slot["id"], "initial_amount": 1000,
        }, headers=clerk)
        self.assertEqual(status, 303)
        registration_id = int(headers["Location"].split("?")[0].rsplit("/", 1)[1])
        self.assertEqual(self.request("/ledger/new", self.ledger_fields(), headers=clerk)[0], 303)
        with self.connection() as conn:
            registration = svc.get_registration(conn, registration_id)
            self.assertEqual((registration["paid"], registration["slot_id"]), (1000, slot["id"]))
            events = conn.execute("SELECT action, actor_role FROM audit_log ORDER BY id DESC LIMIT 2").fetchall()
            self.assertEqual([tuple(row) for row in events], [("ledger_editor", auth.CLERK), ("intake", auth.CLERK)])

    def test_role_change_invalidates_sessions_and_applies(self):
        clerk = self.as_user("clerk")
        target = f'/admin/users/{self.user_ids["clerk"]}'
        self.submit(target, {"role": auth.VIEWER, "active": "1"}, "user-saved")
        self.assertEqual(self.request("/ledger/new", headers=clerk)[0], 303)
        new_clerk = {"Cookie": self.login_as("clerk")}
        self.assertEqual(self.request("/ledger/new", self.ledger_fields(), headers=new_clerk)[0], 403)
        with self.connection() as conn:
            record = conn.execute("SELECT * FROM audit_log WHERE action = 'user.role_change'").fetchone()
            self.assertEqual(record["entity_id"], self.user_ids["clerk"])
            self.assertEqual(json.loads(record["detail_json"])["before"], {"role": auth.CLERK})
            self.assertEqual(json.loads(record["detail_json"])["after"], {"role": auth.VIEWER})

    def test_last_admin_cannot_demote_self(self):
        for role, active in ((auth.CLERK, "1"), (auth.ADMIN, "0")):
            status, _, body = self.request(f'/admin/users/{self.user_ids["admin"]}', {"role": role, "active": active})
            self.assertEqual(status, 422)
            self.assertIn("마지막으로 사용 중인 관리자 계정", body)
        self.get("/admin/users", "계정 관리")
        with self.connection() as conn:
            admin = auth.get_user(conn, self.user_ids["admin"])
            self.assertEqual((admin["role"], admin["active"]), (auth.ADMIN, 1))

    def test_audit_records_actor_time_action_and_ledger_before_after(self):
        self.submit("/ledger/new", self.ledger_fields(), "ledger-saved")
        with self.connection() as conn:
            entry = conn.execute("SELECT id FROM ledger WHERE memo = '가상 권한 원장'").fetchone()[0]
        self.submit(f"/ledger/{entry}/edit", {**self.ledger_fields(32_000), "memo": "가상 비공개 메모"}, "ledger-saved")
        with self.connection() as conn:
            record = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual((record["actor_id"], record["actor_name"], record["actor_role"], record["action"],
                              record["entity"], record["entity_id"]),
                             (self.user_ids["admin"], "가상 관리자", auth.ADMIN, "ledger_editor", "ledger", entry))
            self.assertLess(abs(db.now() - datetime.fromisoformat(record["at"])), timedelta(seconds=15))
            detail = json.loads(record["detail_json"])
            self.assertEqual(detail, {"route": "ledger_editor", "fields": ["amount", "memo"],
                                      "before": {"amount": 25_000}, "after": {"amount": 32_000}})
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_audit_log_is_append_only_and_chain_detects_tamper(self):
        with self.connection() as conn, closing(db.connect(":memory:")) as copy:
            for statement in ("UPDATE audit_log SET action = '가상 변경' WHERE id = 2",
                              "DELETE FROM audit_log WHERE id = 2",
                              "INSERT OR REPLACE INTO audit_log SELECT * FROM audit_log WHERE id = 2"):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "audit_log is append-only"):
                    conn.execute(statement)
            self.assertIsNone(auth.verify_audit_chain(conn))
            conn.backup(copy)
            copy.execute("DROP TRIGGER audit_log_no_update")
            copy.execute("DROP TRIGGER audit_log_no_delete")
            copy.execute("UPDATE audit_log SET action = '가상 변경' WHERE id = 2")
            self.assertEqual(auth.verify_audit_chain(copy), 2)
            self.assertIsNone(auth.verify_audit_chain(conn))

    def test_failed_audit_rolls_back_business_write(self):
        error = sqlite3.OperationalError("test audit failure")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with patch.object(auth, "audit", side_effect=error):
            status, _, body = self.request("/ledger/new", self.ledger_fields())
        self.assertEqual(status, 503)
        self.assertIn("잠시 후 다시 시도해 주세요.", body)
        with self.connection() as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM ledger WHERE memo = '가상 권한 원장'").fetchone())

    def test_audit_page_admin_only(self):
        for user in ("clerk", "viewer"):
            self.assertEqual(self.request("/admin/audit", headers=self.as_user(user))[0], 403)
        page = self.get("/admin/audit?action=access.denied&date=" + db.today().isoformat(),
                        "감사 기록 연결이 정상입니다.")
        self.assertEqual(page.count("<td>access.denied</td>"), 2)
        self.assertNotIn("<td>login.success</td>", page)

    def test_login_next_rejects_external_target(self):
        fields = {"username": "admin", "password": self.passwords["admin"]}
        for next_url, expected in (("https://example.invalid", "/"), ("//example.invalid", "/"),
                                   ("/\\example.invalid", "/"), ("/\t/example.invalid", "/"),
                                   ("/ledger?date=2026-04-01", "/ledger?date=2026-04-01")):
            status, headers, _ = self.request("/login", {**fields, "next": next_url}, anonymous=True)
            self.assertEqual(status, 303)
            self.assertEqual(headers["Location"], expected)

    def test_account_create_change_password_reset_and_deactivation(self):
        initial, changed, reset = (secrets.token_urlsafe(16) for _ in range(3))
        created = self.submit("/admin/users", {"username": "가상계정", "display_name": "가상 <담당>", "role": auth.VIEWER,
                                               "password": initial}, "user-saved")
        self.get(created, "가상 &lt;담당&gt;")
        user = {"username": "가상계정", "password": initial}
        status, response, _ = self.request("/login", user, anonymous=True)
        self.assertEqual(status, 303)
        session = {"Cookie": response["Set-Cookie"].split(";")[0]}
        self.assertEqual(self.request("/account/password", {"current_password": reset, "password": changed},
                                      headers=session)[0], 422)
        self.assertEqual(self.request("/account/password", {"current_password": initial, "password": changed},
                                      headers=session)[0], 303)
        self.assertEqual(self.request("/", headers=session)[0], 303)
        status, response, _ = self.request("/login", {**user, "password": changed}, anonymous=True)
        self.assertEqual(status, 303)
        session = {"Cookie": response["Set-Cookie"].split(";")[0]}
        target = created.split("?")[0]
        self.submit(target, {"role": auth.VIEWER, "active": "1", "password": reset}, "user-saved")
        self.assertEqual(self.request("/", headers=session)[0], 303)
        self.assertEqual(self.request("/login", {**user, "password": reset}, anonymous=True)[0], 303)
        self.submit(target, {"role": auth.VIEWER, "active": "0"}, "user-saved")
        status, _, body = self.request("/login", {**user, "password": reset}, anonymous=True)
        self.assertEqual(status, 401)
        self.assertIn(auth.LOGIN_ERROR, body)
        with self.connection() as conn:
            actions = {row[0] for row in conn.execute("SELECT action FROM audit_log")}
            self.assertTrue({"user.create", "user.password_change", "user.password_reset", "user.deactivate"} <= actions)
            self.assertTrue(all(value.encode() not in conn.serialize() for value in (initial, changed, reset)))

    def test_bootstrap_password_from_env_not_logged(self):
        path = self.db_path.with_name("bootstrap.db")
        admin_password, clerk_password = (secrets.token_urlsafe(16) for _ in range(2))
        env = {**os.environ, "KUMGANG_ADMIN_PASSWORD": admin_password, "KUMGANG_NEW_PASSWORD": clerk_password}
        result = subprocess.run([sys.executable, str(PROTOTYPE / "run.py"), "--db", str(path),
                                 "--add-user", "가상직원", "--role", auth.CLERK],
                                env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        for value in (admin_password, clerk_password, "최초 관리자 비밀번호"):
            self.assertNotIn(value, result.stdout + result.stderr)
        with closing(db.connect(path)) as conn:
            users = {row["username"]: row for row in conn.execute("SELECT * FROM app_user")}
            self.assertTrue(auth.verify_password(admin_password, users["admin"]["pw_hash"]))
            self.assertTrue(auth.verify_password(clerk_password, users["가상직원"]["pw_hash"]))
            self.assertNotIn(admin_password.encode(), conn.serialize())
            self.assertNotIn(clerk_password.encode(), conn.serialize())

    def test_generated_bootstrap_password_prints_once(self):
        from run import prepare_database

        path = self.db_path.with_name("generated.db")
        output = StringIO()
        with patch.dict(os.environ, clear=True), redirect_stdout(output):
            prepare_database(path)
            prepare_database(path)
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        label, password = lines[0].split(": ", 1)
        self.assertEqual(label, "최초 관리자 비밀번호")
        with closing(db.connect(path)) as conn:
            self.assertTrue(auth.verify_password(password, auth.get_user(conn, 1)["pw_hash"]))
            self.assertNotIn(password.encode(), conn.serialize())

    def test_round2_db_flags_marked_for_review_on_upgrade(self):
        with self.connection() as conn:
            conn.execute("ALTER TABLE household DROP COLUMN flags_review")
            conn.execute("UPDATE household SET sms_ok = 1, addr_unknown = 0 WHERE id = 1")
            conn.execute("UPDATE household SET sms_ok = 0, addr_unknown = 1 WHERE id = 2")
            db.init(conn)
            for household_id in (1, 2):
                self.assertEqual(svc.get_household(conn, household_id)["flags_review"], 1)
            self.assertEqual(svc.get_household(conn, 3)["flags_review"], 0)
        results = self.get("/chukwon?flags_review=1", "검토 필요")
        self.assertIn("김하늘", results)
        self.assertIn("박서연", results)
        self.assertNotIn('href="/chukwon/3"', results)
        self.assertNotIn("김하늘", self.get("/sms", "문자 작성"))
        self.assertNotIn("김하늘", self.get("/print/labels?scope=all", "봉투·라벨 미리보기"))
        status, _, body = self.request("/sms", {"household_ids": [1], "body": "가상 확인"})
        self.assertEqual(status, 422)
        self.assertIn("대상이 없습니다.", body)
        with self.connection() as conn:
            self.assertFalse(svc.sms_outbox(conn))

    def test_flag_review_confirm_clears_and_restores_eligibility(self):
        with self.connection() as conn:
            conn.execute("UPDATE household SET flags_review = 1, sms_ok = 1 WHERE id = 1")
        confirm = "/chukwon/1/flags/confirm"
        self.get("/chukwon/1", "이전 버전에서 저장된 수신 동의·주소불명 값을 확인해 주세요")
        viewer = self.as_user("viewer")
        self.assertNotIn(f'action="{confirm}"', self.request("/chukwon/1", headers=viewer)[2])
        self.assertEqual(self.request(confirm, {}, headers=viewer)[0], 403)
        clerk = self.as_user("clerk")
        reviewed = self.request("/chukwon/1", headers=clerk)[2]
        self.assertIn(f'action="{confirm}"', reviewed)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', reviewed)[1]
        status, headers, _ = self.request(confirm, {"review_token": token}, headers=clerk)
        self.assertEqual(status, 303)
        self.get(headers["Location"], "수신 동의와 주소불명 값을 확인했습니다.")
        self.assertNotIn("김하늘", self.get("/chukwon?flags_review=1", "검토 필요"))
        self.get("/sms", "김하늘")
        self.get("/print/labels?scope=all", "김하늘")
        self.submit("/sms", {"household_ids": [1], "body": "가상 확인"}, "sms-archived")
        with self.connection() as conn:
            db.init(conn)
            self.assertEqual(svc.get_household(conn, 1)["flags_review"], 0)
            self.assertEqual(svc.sms_outbox(conn)[0][1][0]["name"], "김하늘")
            record = conn.execute("SELECT * FROM audit_log WHERE action = 'confirm_household_flags'").fetchone()
            self.assertEqual((record["actor_id"], record["entity_id"]), (self.user_ids["clerk"], 1))
            self.assertEqual(json.loads(record["detail_json"])["fields"], ["flags_review"])

    def test_fresh_seed_has_no_flags_review(self):
        with closing(db.connect(":memory:")) as conn:
            db.init(conn)
            seed.seed(conn, today=db.today())
            self.assertTrue(conn.execute("SELECT 1 FROM household WHERE sms_ok OR addr_unknown").fetchone())
            db.init(conn)
            self.assertFalse(conn.execute("SELECT 1 FROM household WHERE flags_review").fetchone())
        self.assertNotIn("이전 버전에서 저장된", self.get("/chukwon/4", "축원문"))

    def maintenance(self, action, file):
        command = [sys.executable, str(PROTOTYPE / "run.py"), "--db", str(self.db_path), action, str(file)]
        if action == "--restore":
            command += ["--actor", "admin"]
        return subprocess.run(command, env={**os.environ, "KUMGANG_ACTOR_PASSWORD": self.passwords["admin"]},
                              capture_output=True, text=True, timeout=10)

    def test_local_backup_and_restore_round_trip(self):
        _, saved_id, _ = self.household("가상 백업대주")
        backup = self.db_path.with_name("snapshot.db")
        result = self.maintenance("--backup", backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        original_bytes = backup.read_bytes()
        if os.name != "nt":
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.maintenance("--backup", backup).returncode, 1)
        self.assertEqual(backup.read_bytes(), original_bytes)
        _, later_id, _ = self.household("가상 이후대주")
        result = self.maintenance("--restore", backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.request("/")[0], 303)
        fresh = {"Cookie": self.login_as("admin")}
        self.assertEqual(self.request(f"/chukwon/{saved_id}", headers=fresh)[0], 200)
        self.assertEqual(self.request(f"/chukwon/{later_id}", headers=fresh)[0], 404)
        with self.connection() as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNone(auth.verify_audit_chain(conn))
            self.assertTrue(conn.execute("SELECT 1 FROM audit_log WHERE action = 'maintenance.restore'").fetchone())

    def test_restore_refuses_newer_schema_and_corrupt_backup_without_overwriting(self):
        current = self.db_path.read_bytes()
        backup = self.db_path.with_name("snapshot.db")
        self.assertEqual(self.maintenance("--backup", backup).returncode, 0)
        with closing(db.connect(backup)) as conn:
            conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
        refused = self.maintenance("--restore", backup)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("더 최신 버전", refused.stderr)
        self.assertEqual(self.db_path.read_bytes(), current)
        with closing(db.connect(backup)) as conn:
            conn.execute("PRAGMA user_version = 0")
        refused = self.maintenance("--restore", backup)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("더 최신 스키마", refused.stderr)
        self.assertEqual(self.db_path.read_bytes(), current)
        backup.write_bytes(b"invalid fictional backup")
        self.assertEqual(self.maintenance("--restore", backup).returncode, 1)
        self.assertEqual(self.db_path.read_bytes(), current)
