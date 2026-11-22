# Round 4 PLAN — BUILDER work package (≈45–70 min core; stretch after)

Written 2026-11-22 21:20 KST by the orchestrator. Next-round cutoff 2026-11-24 03:50:17 KST; packaging mode from 02:50:17. Inputs: STATE/REVIEW.md (Round 3 FAIL, agreement on attempt 2, regressions FOUND), driver gate (unit_api exit 0 with 65 tests + 4 evidence checks; walkthrough exit 0, A–E passed 20:55:50–54 KST), map K01–K26 (revision 09:40, unchanged), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED). The orchestrator already applied the reviewers' matrix updates (pending notes replaced; F2/F3/F5 open items added to K04 K07 K15 K19 K25) and rewrote STATE/CHECKLIST.md (findings F1–F8).

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

Goal: fix the Round 3 regression and receipt-review defect, then deliver DoD 3 (sign-in, salted hashes, sessions, server-enforced roles, protected audit) without breaking any existing test or walkthrough.

## Ground rules
- Work only in /workspace/kumgang. Do not edit driver.py, LOOP_LOG.md, GOAL.md, STATE/CHECKLIST.md or STATE/ALL_DONE. No git commit/tag/push. No network except public package installs. Fictional data only. Never commit a password: bootstrap passwords come from the environment or are generated at runtime.
- F1 (driver gate) is owner-only. Do not touch driver.py.
- Your sandbox cannot bind TCP or launch Chromium; the driver can (Round 3 A–E passed there). Every new or changed Playwright selector must be in `REQUIRED_LABELS` and checked by `test_walkthrough_labels_exist_in_rendered_pages` against in-process HTML. A walkthrough failure in the driver run fails the round, so this check is mandatory.
- Do not delete or weaken existing tests. If an assertion must change (A1), say why in BUILD_REPORT.
- Run `bash prototype/run_tests.sh` after each lettered step; keep exit 0.

## A. Regression and defect fixes (first, ≈15 min)

### A1 · Refused deletion returns 422 again (F2; K04 K07 K15)
- `Page.remove_household` (web.py:~401) must re-render the household page with HTTP 422 (not 200) for every RuleError, including the active unpaid registration guard and the financial-record guard.
- Change the services.py:194 message so it does not offer a missing feature: "수입·지출 또는 납부 기록이 있는 축원은 삭제할 수 없습니다. 기록을 정리하거나 관리자에게 문의해 주세요." (no 보관 처리 wording unless an archive action actually exists).
- Tests: update `test_closed_household_donation_blocks_delete_and_keeps_attribution` to expect 422 (restores the `85c7824` behaviour). Add `test_round4.py::test_delete_household_with_unpaid_registration_returns_422` (direct POST → 422, Korean alert in body, household, registration and slot still present).

### A2 · Bind receipt donor review to what was shown (F3; K19 K20)
- When `/receipts/new` renders the mismatch checkbox, also render `hidden("donor_review", token)` where `token = hmac.new(secret, f"{household_id}|{year}|{sorted ledger ids}|{donor_name}|{session user id}", sha256).hexdigest()`. `secret`: 32 random bytes stored once in a `setting` table at `db.init` (not in code).
- `issue_receipt` accepts confirmation only when `donor_confirmed == "1"` and `donor_review` equals the recomputed token for the submitted household, year, ledger ids and donor name (`hmac.compare_digest`). Otherwise raise the existing Korean RuleError listing the rows, and re-render with a fresh token. Changing selection or donor therefore requires a new review.
- Payer provenance: add `ledger.payer_defaulted INTEGER NOT NULL DEFAULT 0` (additive migration). services.py:~649 sets it to 1 when `payer_name` was blank and the head name was filled in. `receipt_donor_mismatches` treats `payer_defaulted = 1` rows as needing review, shown as "입금자 미입력(대주 기본값)". Seeded rows keep 0, so scenario D stays unchanged.
- Tests (test_round4.py): `test_receipt_direct_post_with_bare_confirmation_is_rejected`, `test_receipt_confirmation_invalid_after_selection_change`, `test_receipt_confirmation_invalid_after_donor_change`, `test_receipt_blank_payer_requires_review`, `test_receipt_reviewed_mismatch_issues_and_voids` (valid token → 303, then void and reissue still work).

## B. Sign-in, roles, sessions and audit (DoD 3; main item, ≈35–45 min)
New module `prototype/kumgang/auth.py`. Standard library only.

B1 · Schema (db.py, additive): `app_user(id, username UNIQUE, display_name, role CHECK IN ('관리자','종무원','조회'), pw_hash, active, created_at, updated_at)`, `session(token_hash PRIMARY KEY, user_id, created_at, last_seen, expires_at)`, `audit_log(id, at, actor_id, actor_name, actor_role, action, entity, entity_id, detail_json, prev_hash, hash)`. Add triggers `BEFORE UPDATE ON audit_log` and `BEFORE DELETE ON audit_log` → `RAISE(ABORT, 'audit_log is append-only')`. `hash = sha256(prev_hash + canonical row JSON)`. Add `auth.verify_audit_chain(conn)` that returns the first broken id or None.

B2 · Passwords: `hashlib.scrypt(n=2**14, r=8, p=1, dklen=32)` with a 16-byte `secrets.token_bytes` salt, stored as `scrypt$16384$8$1$<salt b64>$<hash b64>`. Verify with `hmac.compare_digest`. Minimum 10 characters, Korean error "비밀번호는 10자 이상이어야 합니다.".

B3 · Sessions: token `secrets.token_urlsafe(32)`; the DB stores only its sha256. Cookie `kg_session=<token>; HttpOnly; SameSite=Strict; Path=/` (no `Secure`, loopback HTTP only; document this). Idle timeout 30 min, absolute 12 h. Issue a new token on every login. `POST /logout` deletes the row. Changing a user's role, password or active flag deletes all of that user's sessions. 5 failed logins for one username in 10 minutes block that username for 10 minutes. Show the same Korean message for an unknown user, a wrong password or a blocked account: "아이디 또는 비밀번호가 맞지 않습니다.".

B4 · Enforcement in `Handler.dispatch` (web.py:1535), after the host/origin checks and before `route()`:
- Public: `/login` (GET, POST) and the static files only.
- Anonymous GET → 303 to `/login?next=<path>`. `next` must start with `/` and not `//`; otherwise use `/`. Anonymous POST → 401 Korean page "로그인이 필요합니다.", with no DB change.
- Role policy is a single table keyed by route name and method, `ROLE_POLICY` in auth.py, with deny as the default for unknown routes. 조회: GET on all business pages, no POST. 종무원: 조회 rights plus POST on household_new/household/member_editor/spirit_editor/intake/registration/ledger_editor/receipt_new/modum/sms/schedule_editor/schedule_delete. 관리자 only: remove_household, member_action, remove_spirit, ledger_action, ledger_close, receipt_void, event_editor POST, and all `/admin/*`. A denied request returns 403 "이 작업을 할 권한이 없습니다." and writes an audit row `access.denied`.
- Show the user's name, role and a 로그아웃 button in the page header.

B5 · Admin pages (관리자): `/admin/users` lists users and has a create form (아이디, 이름, 역할, 비밀번호). `/admin/users/<id>` changes 역할 and 사용 여부 and resets the password. Changing your own role or deactivating yourself is refused when you are the last active 관리자. `/admin/audit` lists the newest 200 rows with filters for 작업 and 날짜 and shows the chain check result. Every user can change their own password at `/account/password` (current password required).

B6 · Audit writes, in the same connection and transaction as the change, for: login success, login failure (username only), logout, user create, role change, deactivation, password reset or change, access.denied, and every successful POST on a business route. `detail_json` holds the route name, entity ids and changed field names. For ledger edit, receipt issue/void, event save and role change, it also holds before/after values. Never store passwords, tokens, the 주민번호 (masked only) or the request body. The request log stays as Round 3 A6 (no query strings or bodies).

B7 · Bootstrap and one-command run: `python3 prototype/run.py [--reset]` creates the first 관리자 `admin` when no users exist. The password comes from the `KUMGANG_ADMIN_PASSWORD` env var; if that is unset, generate one with `secrets.token_urlsafe(12)` and print it once to the terminal as "최초 관리자 비밀번호: …". It must not appear in the request log or the DB in plain text. Add `python3 prototype/run.py --add-user NAME --role 종무원`, which reads the password from `KUMGANG_NEW_PASSWORD` or getpass. Update prototype/README.md.

B8 · Test fixture: `WebFixture.setUp` (tests/test_web.py:69) creates `admin`/`clerk`/`viewer` with random passwords generated per test via auth.py, logs in as admin through `POST /login`, and stores the cookie. `request()` sends it automatically. Add `as_user(name)` and `anonymous=True` options. Existing tests must pass unchanged apart from A1.

B9 · Tests in `prototype/tests/test_round4.py`:
`test_password_hash_is_salted_scrypt_and_verifies`, `test_every_route_requires_login` (iterate `web.ROUTES` with sample ids: GET → 303 /login, POST → 401 and row counts unchanged), `test_login_failure_is_generic_and_audited_without_password`, `test_login_lockout_after_five_failures`, `test_session_cookie_flags_and_rotation_on_login`, `test_logout_and_idle_expiry_invalidate_session`, `test_viewer_direct_post_denied_403_and_audited`, `test_clerk_denied_admin_actions` (void, close, household delete, event save → 403, no change), `test_clerk_allowed_intake_and_ledger_write`, `test_role_change_invalidates_sessions_and_applies`, `test_last_admin_cannot_demote_self`, `test_audit_records_actor_time_action_and_ledger_before_after`, `test_audit_log_is_append_only_and_chain_detects_tamper` (UPDATE/DELETE raise; chain check finds a row altered after dropping the triggers on a copy), `test_audit_page_admin_only`, `test_login_next_rejects_external_target`, `test_bootstrap_password_from_env_not_logged`.

B10 · Walkthroughs: `local_app()` sets `KUMGANG_ADMIN_PASSWORD` to a runtime `secrets.token_urlsafe(16)` and creates `viewer` the same way. Add `login(page, user, pw)` (labels 아이디, 비밀번호, button 로그인) and call it at the start of A–E. Add scenario **F · 권한·감사**: login screen (`f_login.png`) → 조회 user opens /ledger/new and submits → 403 Korean message (`f_denied.png`) → admin opens /admin/audit and sees `access.denied` and the login rows (`f_audit.png`). Add all new labels to `REQUIRED_LABELS`.

## C. Data reliability fix (≈10 min)
C1 · Old consent and address flags (F5; K04 K25): add `household.flags_review INTEGER NOT NULL DEFAULT 0`. Use the migration that adds the column, so it runs only once: on that run, set `flags_review = 1` for existing rows where `sms_ok = 1 OR addr_unknown = 1`. A fresh `--reset` seed sets 0. SMS eligibility and label output exclude households with `flags_review = 1`. The household page shows "이전 버전에서 저장된 수신 동의·주소불명 값을 확인해 주세요" with a 확인 button (종무원+, audited) that clears the flag. Add a /chukwon filter `검토 필요`.
- Tests: `test_round2_db_flags_marked_for_review_on_upgrade` (build a DB with the pre-column schema, set the flags, run `db.init`, assert flags_review=1 and excluded from outbox), `test_flag_review_confirm_clears_and_restores_eligibility`, `test_fresh_seed_has_no_flags_review`.

## D. Bookkeeping (≈10 min, last)
- D1 (F6): `walkthroughs/run.sh` uses `${KUMGANG_PYTHON:-}`, then `/workspace/venv/bin/python` if executable, then `python3`. Exit 77 with a SKIP line if Playwright is missing. `bash -n` must pass.
- D2: Rewrite walkthroughs/REPORT.md with the Round 3 driver result (A–E 통과 20:55:50–54 KST, exit 0, `STATE/logs/iter03_walkthrough_tests.txt`) and add scenario F as "written, selectors checked in-process, not run by builder".
- D3 (F7): fix the archive paragraph in work/index_gaps.md (ARCHIVE_DONE 2339; 2,329 snapshots; 2,003 conversions) and rerun `python3 work/make_index.py`. Check that sources/INDEX.md §6 no longer says "still in progress".
- D4: PARITY_MATRIX.md: add the new test names to K04 K07 K15 K19 K20 K25. Add a DoD 3 note to K01 (local sign-in) and the f_*.png paths (pending driver). Keep every row IN-PROGRESS or TODO.
- D5: STATE/BUILD_REPORT.md: each step with the exact command, exit code and test count, what was not run, and why any assertion changed.

## Stretch (only if A–D are done)
1. Coverage (DoD 6): `/workspace/venv/bin/pip install coverage` (public install). Then `python -m coverage run -m unittest discover -s prototype/tests && python -m coverage report --include='prototype/kumgang/*'`. Record per-module % in BUILD_REPORT, and propose a target (e.g. ≥80% services.py and auth.py).
2. DoD 4 start: `python3 prototype/run.py --backup PATH` / `--restore PATH` using `sqlite3.Connection.backup`, with an integrity check and refusal to restore over a newer schema. Test it with a round trip.

## Deferred (keep in checklist; not this round)
CSV/XLSX import/export with dry run and rollback (DoD 4); 10k-member benchmark (DoD 7); K11 K17 K18 K21 K26; print/report variants (K08 K12 K13 K24); donor statement (K20); WORKFLOW_GUIDE W3; admin and user guides; ZIP and clean install (D7, packaging mode).

## Acceptance commands (run from /workspace/kumgang; record exit codes)
```bash
bash prototype/run_tests.sh; echo EXIT=$?                     # 0; test_round4 tests listed; ≥65 + new tests
python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py walkthroughs/run_walkthroughs.py; echo EXIT=$?
node --check prototype/kumgang/static/app.js; bash -n walkthroughs/run.sh; echo EXIT=$?
git diff --check -- prototype walkthroughs docs PARITY_MATRIX.md STATE/BUILD_REPORT.md work sources/INDEX.md; echo EXIT=$?
bash walkthroughs/run.sh; echo EXIT=$?                        # sandbox: 77 SKIP; driver: must be 0 for A–F
grep -rnE "KUMGANG_ADMIN_PASSWORD=|password *= *['\"][^'\"]+['\"]" prototype walkthroughs | grep -v test_ ; echo "secret-scan rc=$?"   # expect no hits
grep -n "still in progress" sources/INDEX.md; echo "rc=$? (expect 1)"
grep -c "보관 처리" prototype/kumgang/services.py               # expect 0
```

## Evidence to capture (driver run)
walkthroughs/screenshots/{a_household,a_family,a_spirit,b_intake,b_paid,c_ledger,c_closed,d_receipt_preview,d_receipt_history,e_print_hub,e_chukwon_preview,f_login,f_denied,f_audit}.png, walkthroughs/output.log, walkthroughs/REPORT.md. f_denied.png must show the Korean 403 message for the 조회 user. f_audit.png must show actor, time and action columns with `access.denied` and the login rows.
