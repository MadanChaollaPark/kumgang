# Round 5 PLAN — BUILDER work package (≈45–70 min core; stretch after)

Written 2026-11-22 23:20 KST by the orchestrator. Next-round cutoff 2026-11-24 03:50:17 KST; packaging mode from 02:50:17. Inputs: STATE/REVIEW.md (Round 4 FAIL, both reviewers agree on attempt 2; Tests PASS; Regressions FOUND), driver gate (unit_api exit 0, 97 tests + 4 evidence checks; walkthrough exit 0, A–F passed 21:39:27–35 KST), map K01–K26 (revision 09:40, unchanged), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED). The orchestrator already applied the reviewers' matrix updates (header cites the Round 4 driver run, F captures no longer pending, "Round 4 review:" items on K01 K04 K07 K12 K19 K20 K22 K25) and rewrote STATE/CHECKLIST.md (findings G1–G12).

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

Goal: remove the four Round 4 regressions (any regression fails the round), close the evidence-backed P1 defects, make the test entry point release-safe, then deliver DoD 4 CSV/XLSX import/export with dry run, review, reconciliation and rollback.

## Ground rules
- Work only in /workspace/kumgang. Do not edit driver.py, LOOP_LOG.md, GOAL.md, STATE/CHECKLIST.md or STATE/ALL_DONE. No git commit/tag/push. No network except public package installs (pip failed last round; use the standard library). Fictional data only. Never commit a password.
- G12 (driver tie-break/ZIP gate) is owner-only. Do not touch driver.py.
- Your sandbox cannot bind TCP or launch Chromium; the driver can. Every new or changed Playwright selector must be in `REQUIRED_LABELS` and checked by `test_walkthrough_labels_exist_in_rendered_pages` against in-process HTML.
- Do not delete or weaken existing tests. If an assertion must change, say why in BUILD_REPORT.
- New tests go in `prototype/tests/test_round5.py`. Run `bash prototype/run_tests.sh` after each lettered step; keep exit 0.

## A. Regressions first (G1–G4, ≈15 min)

### A1 · Stored payer survives unrelated ledger edits (G1; K22 K19)
- `services.update_ledger` must never re-derive `payer_name` unless the caller explicitly submits a blank payer. Keep `payer_name` and `payer_defaulted` unchanged when the submitted payer equals the stored value or is absent.
- `web.py:~1449` ledger edit form: show the stored payer value (with the note "입금자 미입력(대주 기본값)" next to it when `payer_defaulted = 1`) instead of an empty field. A changed non-blank payer sets `payer_defaulted = 0`. An explicitly cleared payer re-defaults to the current head and sets 1.
- Tests: `test_memo_edit_keeps_defaulted_payer_after_head_rename` (service level) and `test_http_memo_edit_keeps_payer_and_receipt_candidates` (HTTP: blank payer → head 김하늘; rename the head; POST memo-only edit → 303; ledger row payer still 김하늘, `payer_defaulted` still 1; `/receipts/new` candidate attribution unchanged).

### A2 · Signed-in reads work during a concurrent write (G2; K01 K07)
- `auth.session_user`: plain `SELECT` for validity (expiry, idle, active user) with no write transaction. Update `last_seen` only when it is more than 60 s old, as a best-effort deferred write with a short busy timeout. Catch `sqlite3.OperationalError` ("database is locked") and continue. Expiry and revocation checks stay the same.
- Check that no GET path opens `db.atomic`/`BEGIN IMMEDIATE` (request log, audit). Audit for `access.denied` is a POST/denial path only.
- Tests: `test_household_search_works_while_other_connection_holds_write_lock` (second connection `BEGIN IMMEDIATE`; signed-in GET `/chukwon?q=김` → 200 with results; print preview GET → 200), `test_expired_and_revoked_sessions_still_rejected_without_write_lock`.

### A3 · A failed `--reset` keeps the existing database (G3; K01)
- `run.prepare_database(reset=True)`: validate `KUMGANG_ADMIN_PASSWORD` (length rule) and the demo marker first. Build the new database in a temporary file in the same directory (mode 0600), run `db.init`, admin creation and seed there, then `os.replace` it over the old file. On any exception, delete the temp file and leave the original untouched.
- Tests: `test_failed_reset_preserves_data_and_users` (password `x` → Korean error; schedule rows and users unchanged), `test_successful_reset_replaces_atomically_with_0600`.

### A4 · Unknown screen returns the Korean 404 again (G4; DoD 5)
- In `Handler.dispatch`, a signed-in request for a path that matches no route returns 404 "요청한 화면을 찾을 수 없습니다." and writes no `access.denied` row. Anonymous requests keep the login redirect (GET) / 401 (POST). Known routes denied by role keep 403 + audit.
- Test: `test_unknown_route_returns_korean_404_without_denied_audit`.

## B. P1 integrity and access defects (G5–G9, ≈20 min)

### B1 · Receipt review binds the reviewed values (G5; K19 K20)
- `receipt_review_token` signs, per selected ledger row, `id|date|amount|payer_name|payer_defaulted|account_id`, plus household, year, donor name, donor address, masked identifier and user id. Any change after review → existing Korean RuleError and a fresh review page.
- Legacy provenance: use `payer_defaulted = 2` for "unknown (이전 버전 자료)". The migration that adds the column sets 2 on pre-existing rows linked to a household. Rows with 2 need review in `receipt_donor_mismatches`, shown as "입금자 확인 필요(이전 버전 자료)". Fresh seed stays 0. Document in BUILD_REPORT that databases already migrated by Round 4 cannot recover provenance.
- Tests: `test_receipt_review_rejected_after_same_id_amount_edit` (review at 25,000원, other operator edits the row to 26,000원, original confirmation → rejected, no receipt row), `test_receipt_review_rejected_after_payer_edit`, `test_pre_column_ledger_rows_marked_unknown_and_need_review` (build a Round 3 schema fixture: load `git show d56ceb6:prototype/kumgang/db.py` into a temp module, or create the current schema and `ALTER TABLE ledger DROP COLUMN payer_defaulted`; then `db.init`).

### B2 · Legacy-flag 확인 binds the reviewed household values (G6; K04 K12 K25)
- The 확인 form carries `review_token = HMAC(secret, household_id|sms_ok|addr_unknown|mobile|phone|postal|address|user_id)`. The handler recomputes it from the current row. A mismatch returns 409 with "검토한 뒤 정보가 바뀌었습니다. 다시 확인해 주세요." and keeps `flags_review = 1`.
- Test: `test_stale_flag_confirmation_rejected_after_mobile_change` (clerk opens the page; another session changes the mobile; original POST → 409; flag still 1; household excluded from the SMS outbox and labels).

### B3 · Database file mode on upgrade (G7; K01 DoD 3)
- `prepare_database` and the maintenance commands apply `os.chmod(path, 0o600)` to an existing database (and `-wal`/`-shm`/`-journal` siblings if present) before `db.init`. If chmod fails, stop with a Korean error.
- Test: `test_existing_0644_database_hardened_to_0600_before_credentials`.

### B4 · Restore safety and accountability (G8; K01 DoD 3/4)
- `maintenance.validate_snapshot` requires the full table set (derive `REQUIRED_TABLES` from the schema in db.py) before the destination is touched.
- `restore_database(database, backup, actor)`: `--restore` requires `--actor USERNAME`, an active 관리자 in the current database (password from `KUMGANG_ACTOR_PASSWORD` or getpass, verified). Before the swap, copy the current file to `<db>.pre-restore-<YYYYmmddHHMMSS>` (0600). After the swap, append a `maintenance.restore` audit row with actor, backup sha256, the pre-restore chain head hash, the pre-restore audit row count and the number of audit rows not present in the backup.
- Tests: `test_restore_refuses_snapshot_missing_table_without_touching_destination`, `test_restore_records_actor_and_preserves_later_audit_in_pre_restore_copy` (backup → audited user creation → restore: restore row has actor, discarded count 1; the pre-restore copy still contains the later event; `verify_audit_chain` passes on both), `test_restore_requires_admin_actor`.

### B5 · Failed sign-in does not keep raw input (G9; K01)
- Audit and `login_attempt` store the username only when it matches an existing account. Otherwise store "(미등록 아이디)" in the audit row and an HMAC (setting-table secret) of the normalized identifier as the rate-limit key. Lockout still applies to unknown identifiers.
- Test: `test_unknown_login_identifier_not_stored_verbatim_and_still_rate_limited`.

## C. Release-safe test entry point (G10; DoD 6, deliverable 7; ≈10 min)
- `prototype/tests/check_evidence.py` selects its mode:
  - research tree (`work/notes` and the cited frame files exist): run the current four checks unchanged;
  - release tree (`RELEASE_MANIFEST.json` at the project root, written by the packaging script in S2): check that every EVIDENCE_INDEX claim row has a well-formed public locator (video NN + mm:ss, URL, or `work/…` path cited as text), that every link to a file listed in the manifest exists, and that no vendor-derived image or video is present;
  - neither: print a Korean explanation and exit nonzero (an unavailable check must not pass).
- `run_tests.sh` stays the single entry point and keeps running the unit/API tests after the evidence step.
- Tests: `test_evidence_check_release_mode_passes_without_research_tree` and `test_evidence_check_fails_when_no_evidence_source` (copy docs + a minimal manifest into a temp dir and run `check_evidence.py --root TMP` as a subprocess).
- Acceptance: a release-like copy passes the full entry point:
  `rm -rf /tmp/kg_rel && mkdir /tmp/kg_rel && tar -C /workspace/kumgang --exclude=work --exclude=sources --exclude=.git --exclude='docs/evidence/*.jpg' --exclude='docs/evidence/*.png' --exclude='prototype/data' -cf - . | tar -C /tmp/kg_rel -xf - && python3 -c "import json;json.dump({'files':[]},open('/tmp/kg_rel/RELEASE_MANIFEST.json','w'))" && (cd /tmp/kg_rel && bash prototype/run_tests.sh); echo EXIT=$?` → 0. Adjust the excludes to whatever S2 actually excludes and record the command used.

## D. CSV and Excel import/export (DoD 4, K01 **Manual** import, K23 Excel export; ≈20–25 min)
New module `prototype/kumgang/transfer.py`, standard library only (`csv`, `zipfile`, `xml.etree`). Minimal XLSX writer and reader (one sheet, inline or shared strings). No openpyxl.
- D1 · Export (종무원+ for GET; 관리자 for full member export with contact fields): `/export/members.csv`, `/export/members.xlsx` (household no., 대주, members with 관계, 생년월일/음양, phone, postal, address, flags), `/export/ledger.csv|xlsx?from=&to=` (date, 구분, 계정, amount, payer, household no., closed). CSV is UTF-8 with BOM. Neutralize formula injection: prefix cells starting with `= + - @` or tab/CR with `'`. Audit `export.members` / `export.ledger` with row counts only.
- D2 · Import upload `/admin/import` (관리자 only; also `python3 prototype/run.py --import PATH [--commit] --actor USERNAME`). Accept the D1 member format in CSV or XLSX. Limits: 5 MB, 50,000 rows; reject other extensions and malformed XLSX with Korean errors.
- D3 · Dry run (default, no writes): per-row validation with row number and Korean message (required 대주 이름, date format, phone format, unknown 관계). Matching: same household no. → update; no number and exactly one household with the same 대주 이름 + phone → update; several candidates → **ambiguous** row; none → new. Show counts 신규/수정/변경 없음/검토 필요/오류.
- D4 · Review and commit: each ambiguous row has a choice (새 세대 / 기존 세대 #n / 건너뛰기). 확정 requires a token bound to the file sha256, the dry-run result and the choices. Rows with errors block commit. Commit runs in one transaction with an `import.commit` audit row (file sha256, counts). Any exception rolls back everything.
- D5 · Reconciliation page after commit: expected versus actual counts per table (household, member) and the list of updated household numbers. Importing the same file again gives 0 new and all rows "변경 없음".
- Tests (`test_round5.py`, fixtures generated in the test with fictional names): `test_member_export_csv_xlsx_round_trip_matches_db`, `test_export_neutralizes_formula_cells`, `test_ledger_export_range_and_totals_match_report`, `test_import_dry_run_writes_nothing_and_counts`, `test_import_ambiguous_rows_require_choice`, `test_import_commit_reconciles_counts_and_is_idempotent`, `test_import_failure_mid_commit_rolls_back_all_rows` (inject an exception after N rows), `test_import_rejects_bad_file_and_errors_block_commit`, `test_import_and_export_role_gates` (clerk import → 403; viewer member export → 403), `test_cli_import_dry_run_and_commit`.
- D6 · Walkthrough **G · 가져오기·내보내기**: admin logs in → `/admin/import` uploads a fictional CSV generated at runtime with one ambiguous row (`g_dryrun.png`, shows counts and the 검토 필요 row) → choose 새 세대 → 확정 → reconciliation (`g_reconciled.png`) → download `members.xlsx` via `page.expect_download()` and assert it parses with `transfer.read_xlsx` and has the new household. Add every label to `REQUIRED_LABELS`.

## E. Bookkeeping (≈5–10 min, last)
- E1 (G11): rewrite walkthroughs/REPORT.md: Round 4 driver result (A–F 통과 21:39:27–35 KST, exit 0, `STATE/logs/iter04_walkthrough_tests.txt`); G as "written, selectors checked in-process, awaiting driver run".
- E2 (G11): docs/MIGRATION_NOTE.md: SQLite backup/restore exists and is tested; add the CSV/XLSX import procedure (dry run → review → commit → reconciliation → rollback) and state again that no vendor export or schema was available, so legacy formats remain unconfirmed.
- E3: PARITY_MATRIX.md: add new test names to K01 K04 K07 K12 K19 K20 K22 K23 K25 and g_*.png to K01/K23 (awaiting driver). Mark each "Round 4 review:" item as fixed with its test name when its test passes. Keep every row IN-PROGRESS or TODO. Keep 26 rows matching the map.
- E4: STATE/BUILD_REPORT.md: each step with the exact command, exit code and test count; what was not run and why; any changed assertion.

## Stretch (only if A–E are done, in this order)
- S1 · DoD 7 benchmark: `python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db /tmp/kg_bench.db` seeds ≥10,000 fictional members in ≈4,000 households with spirits, registrations and ledger rows, then measures via the in-process handler: household search (100 queries), intake POST (50), monthly ledger report and `members.xlsx` export. Proposed thresholds: search p95 ≤ 300 ms, intake p95 ≤ 300 ms, report ≤ 1 s, 10k-member export ≤ 5 s. Write docs/BENCHMARK.md with the command, seed, environment (`nproc`, CPU model, Python and SQLite versions), thresholds and measured results. Add `test_bench_smoke_small_scale` (`--members 300`). Run under `nice -n 10`.
- S2 · Packaging: `tools/package.sh` builds `kumgang-deliverables.zip` from an allowlist (prototype without data/ and caches, walkthroughs with screenshots and log, docs without vendor-derived stills, PARITY_MATRIX.md, README) and writes RELEASE_MANIFEST.json inside it. It fails if the archive contains `*.mp4`, `work/`, `sources/`, `*.db`, `*.bak*`, `__pycache__` or matches of the secret grep. Then unzip into `/tmp/kg_clean`, run `KUMGANG_ADMIN_PASSWORD=<runtime random> python3 prototype/run.py --reset --port 0` startup check (or a `--check` flag that initializes and exits) and `bash prototype/run_tests.sh` there. Record exit codes. Keep the ZIP gitignored.
- S3 · docs/ADMIN_GUIDE.md (install, first admin, accounts and roles, backup/restore with `--actor`, import/export, logs, audit check, upgrade) and docs/USER_GUIDE.md (daily routine by module with Korean labels and keyboard shortcuts).

## Deferred (kept in checklist)
K11 K17 K18 K21 K26; print/report variants (K08 K12 K13 K24); K20 donor statement; remaining **Manual** handoffs (K15 payment matching, K19 donor reconciliation, K23 pre-close reconciliation first); W3; adopted coverage target including maintenance/launcher.

## Acceptance commands (run from /workspace/kumgang; record exit codes)
```bash
bash prototype/run_tests.sh; echo EXIT=$?                     # 0; ≥97 + all test_round5 names listed as ok
python3 -m unittest discover -s prototype/tests -p 'test_round5.py' -v 2>&1 | tail -3; echo EXIT=$?   # OK, 0 failures
python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py prototype/run.py walkthroughs/run_walkthroughs.py; echo EXIT=$?
node --check prototype/kumgang/static/app.js; bash -n walkthroughs/run.sh; echo EXIT=$?
bash walkthroughs/run.sh; echo EXIT=$?                         # builder sandbox: expect 77 SKIP; driver must get 0 with A–G 통과
# release-like copy (section C) → EXIT=0
nice -n 10 python3 -m trace --count --missing --summary --coverdir /tmp/kg_trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py' | grep -E 'kumgang\.(auth|services|maintenance|transfer|web)|run '
grep -rnIE "KUMGANG_(ADMIN|NEW|ACTOR)_PASSWORD=[^\"$ ]|password *= *['\"][^'\"]+['\"]" prototype/kumgang prototype/run.py prototype/README.md walkthroughs docs; echo EXIT=$?   # expect 1 (no match)
grep -c '^| K' PARITY_MATRIX.md                                 # 26
git diff --check -- prototype walkthroughs docs PARITY_MATRIX.md STATE/BUILD_REPORT.md tools; echo EXIT=$?
```

## Evidence to capture
- Screenshots (driver run): existing a–f PNGs regenerated; new `walkthroughs/screenshots/g_dryrun.png` (dry-run counts with one 검토 필요 row) and `g_reconciled.png` (expected = actual counts). Open both with the image viewer if the driver run is available to you; otherwise state "awaiting driver".
- BUILD_REPORT: per-step command/exit/test count; release-copy command and exit; trace coverage for auth/services/maintenance/transfer/web/run.py; S1 benchmark table if done; S2 archive listing and scan result if done.
