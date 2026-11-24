# Round 6 PLAN — BUILDER work package (≈45–70 min core; stretch after)

Written 2026-11-23 09:35 KST by the orchestrator. Next-round cutoff 2026-11-24 03:50:17 KST; packaging mode from 02:50:17. Inputs: STATE/REVIEW.md (Round 5 FAIL, both reviewers agree on attempt 2; Tests PASS; Regressions FOUND), driver gate (unit_api exit 0, 4 evidence checks + 130 tests; walkthrough exit 0, A–G passed 07:31:25–35 KST), map K01–K26 (revision 2026-11-22 09:40, unchanged, IDs match the matrix 1:1), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED). The orchestrator already applied the reviewers' matrix updates (header cites the Round 5 driver run and the 09:10 reviewer re-run, G captured for K01/K04/K05, G removed from K23 evidence, "Round 5 review (open):" items on K01 K02 K03 K04 K05 K23) and rewrote STATE/CHECKLIST.md (findings H1–H9).

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

Goal: remove the two Round 5 regressions (H1, H2: any regression fails the round), close the data-loss defects in restore and import (H3, H4, H5, H7), bind screenshots, report and ZIP to one passing run (H6), then deliver the K20 donor-level statement.

## Ground rules
- Work only in /workspace/kumgang. Do not edit driver.py, LOOP_LOG.md, GOAL.md, STATE/CHECKLIST.md or STATE/ALL_DONE. No git commit/tag/push. No network except public package installs. Fictional data only. Never commit a password.
- H8 (driver tie-break and package gate) is owner-only. Do not touch driver.py.
- If your sandbox cannot bind TCP, `bash walkthroughs/run.sh` returns 77; the driver can run it. Every new or changed Playwright selector must be in `REQUIRED_LABELS` and pass `test_walkthrough_labels_exist_in_rendered_pages` in-process. Do not overwrite the PNGs by hand.
- Do not delete or weaken existing tests. If an assertion must change, say why in BUILD_REPORT.
- New tests go in `prototype/tests/test_round6.py`. Run `nice -n 10 bash prototype/run_tests.sh` after each lettered step and keep exit 0.
- Time box: A+B ≤ 40 min, C ≤ 15 min, D ≤ 15 min. If A or B overruns, ship A+B+C and leave D in BUILD_REPORT as not done.

## A. Regressions and restore structure (H1, H2, H5; K01 K02 K03; ≈20 min)

### A0 · Real schema-4 fixture
- Create `prototype/tests/fixtures/schema_v4.sql`: the `SCHEMA` string from Round 4 `db.py` (`git show ebbcaa8:prototype/kumgang/db.py`), plus `PRAGMA user_version = 4`. Text only, no data. Add a helper `make_v4_db(path)` in the test that builds it, inserts the `app_meta` `demo_seed` marker, one fictional admin (hash via `auth.hash_password`), two households, one family member and one audit row written with Round 4's audit hashing (use the current `auth.audit` if the chain format is unchanged since Round 4; check `git diff ebbcaa8 -- prototype/kumgang/auth.py`).

### A1 · Version-aware snapshot validation (H1)
- `maintenance.validate_snapshot(conn)` must not require tables or columns that the snapshot's own `user_version` predates. Implement: copy the snapshot to a temp file in the same directory, run `db.init` (migration) on the copy, then validate tables **and columns** (A3) of the migrated copy against the current schema. The backup file itself stays byte-for-byte the source schema (do not migrate the user's backup). Convert any exception from `db.init` on a damaged copy into the Korean `ValueError("백업 구조를 확인할 수 없습니다. …")`.
- Restore of a schema-4 backup onto a schema-4 or schema-5 destination succeeds and leaves the destination at schema 5.
- Update docs/ADMIN_GUIDE.md:28 (remove the "upgrade a copy first" workaround).
- Tests: `test_backup_of_schema4_database_with_current_launcher` (CLI subprocess `python3 prototype/run.py --db V4 --backup OUT` → exit 0; OUT `user_version` 4; source unchanged by sha256), `test_restore_schema4_backup_onto_schema4_and_schema5_destinations` (both → exit 0, schema 5, household count 2, `verify_audit_chain` None, admin can sign in through the handler).

### A2 · Authenticated recovery when the database is missing (H2)
- `restore_database` with a missing destination: authenticate `--actor` against the active 관리자 **stored in the backup** (password via `KUMGANG_ACTOR_PASSWORD` or getpass). On success, create the destination (0600) from the validated, migrated snapshot and append `maintenance.restore` with `{"recovery": "missing_destination", "backup_sha256": …, "actor_username": …}`. A destination that exists but is unreadable or not a prototype DB keeps the current refusal. Only the missing-file case is new.
- Wrong backup admin password → Korean error, exit 1, no destination file created.
- Tests: `test_restore_into_missing_destination_with_backup_admin` (delete DB → `--restore B --actor admin` → exit 0; file mode 0600; sign-in via handler works; audit chain valid; last audit action `maintenance.restore` with recovery flag), `test_restore_into_missing_destination_rejects_wrong_password` (exit 1, destination absent).

### A3 · Column-level validation (H5)
- After migration in A1, compare `PRAGMA table_info` names for every table in the current schema against a reference built in memory from `db.SCHEMA` (plus migrations, i.e. `db.init` on `:memory:`). Missing columns → `ValueError("백업에 필요한 열이 없습니다. schedule.title")`. Extra columns are allowed.
- Tests: `test_restore_refuses_snapshot_missing_column_without_touching_destination` (`ALTER TABLE schedule DROP COLUMN title` on a current backup → exit 1, destination sha256 unchanged, no pre-restore copy created), `test_backup_refuses_source_missing_column`.

## B. Import identity and replay (H3, H4, H7; K01 K04 K05; ≈20 min)

### B1 · Re-import does not undo later corrections (H3)
- `import_match` / `import_member_match` store, per applied group/row, a sha256 of the normalized values that were written (`applied_hash`; add the column with a schema-6 migration; bump `SCHEMA_VERSION` to 6 and keep A1's version-aware validation working for 4, 5 and 6).
- In `assess_import`, when the file digest was seen before and a row's normalized incoming values equal its stored `applied_hash`, classify the row `변경 없음` with the note "이전에 반영된 행(이후 수정 유지)" and write nothing, regardless of current values.
- Same file with a genuinely different row (edited file → new digest) still goes through normal matching.
- Update docs/MIGRATION_NOTE.md:37 to describe this exactly.
- Test: `test_reimport_same_file_keeps_later_correction` (import CSV with mobile 010-0000-1111 → commit → edit mobile to 010-0000-2222 through the household edit route → re-upload the same bytes → dry run reports 수정 0, 변경 없음 = row count → commit → mobile still 010-0000-2222; no new `import.commit` changes listed).

### B2 · Number collisions need an explicit decision; review shows the diff; audit names records (H4)
- When an incoming row has `household_no` that exists but the current head name differs from the incoming head (after whitespace normalization), or the incoming head's phone/mobile digits share nothing with the current household, classify the row `검토 필요` with reason "축원번호가 같은 다른 세대일 수 있습니다." Choices: `기존 세대 #n 갱신` / `새 세대로 추가` / `건너뛰기`. No default; commit is blocked until chosen. The choice is covered by the existing signed confirmation token.
- For every `수정` and `검토 필요` row, the dry-run page shows a field table "항목 · 현재 값 · 가져올 값" for changed fields only (escape every value; mask phone digits except the last 4 if the actor is not 관리자 — import is admin-only, so plain display is fine).
- `import.commit` audit detail adds `households: [{id, chukwon_no, action, fields:[field names]}]` and `members: [{id, action, fields}]` (field names only, no values), capped at 500 entries plus a `truncated` count.
- Tests: `test_import_number_collision_requires_choice_and_shows_current_head` (workspace has 000001 = 가상하나; CSV 000001 head 가상두리 with a different mobile → row 검토 필요, page contains both names; commit without choice → Korean 422/409 and no writes; choose 새 세대 → new number, 000001 unchanged, existing ledger row still linked to 000001), `test_import_commit_audit_lists_changed_record_ids_and_fields`, plus an XLSX variant of the collision test (`test_import_number_collision_xlsx`).

### B3 · Relationship validation matches the editor (H7)
- Move the relationship rule to one function in services (non-empty, ≤40 chars, same `clean` call as `services.py:239`) and call it from `transfer.py:383`. Keep `RELATIONS` only as a suggestion list for the UI, if used.
- Test: `test_export_reimport_round_trip_with_free_text_relationship` (save family member 관계 `외손녀` and `사촌형` via the family form → export CSV and XLSX → upload each to a fresh fictional database → dry run has 0 오류 → commit → relationship values equal).

## C. One run binds screenshots, report and ZIP (H6, H9; D3 D7, DoD 5/6; ≈15 min)
- C1 · `tools/package.sh`: require all 16 PNGs (remove the `g_` skip) plus every `walkthroughs/screenshots/*.png` linked from PARITY_MATRIX.md and walkthroughs/REPORT.md; fail with a Korean message listing the missing paths. Keep the existing vendor/secret/path guards.
- C2 · `walkthroughs/run_walkthroughs.py`: after all scenarios pass, rewrite the block between `<!-- RUN:BEGIN -->` and `<!-- RUN:END -->` in walkthroughs/REPORT.md with the run start/end KST time, pass/fail/skip counts, exit code and a table of each PNG with its sha256 and size. Replace the hand-written Round 3/4/5 paragraphs with one historical line plus this generated block. Do not write the block on SKIP or failure.
- C3 · `walkthroughs/run.sh`: after `run_walkthroughs.py` exits 0, run `bash ../tools/package.sh` and then a clean-extraction check (unzip to a `mktemp -d` dir, verify every `RELEASE_MANIFEST.json` sha256, `KUMGANG_ADMIN_PASSWORD=$(python3 -c 'import secrets;print(secrets.token_urlsafe(16))') python3 prototype/run.py --reset --check --port 0`, and `bash prototype/run_tests.sh` in that dir). Any failure → nonzero exit with a Korean message. SKIP (77) and failures skip packaging and keep their exit code. Append one line `[time] 패키지 | kumgang-deliverables.zip sha256=…` to output.log.
- C4 · Add `prototype/tests/coverage_target.md` (or a section in prototype/README.md): risk-based statement-coverage targets measured with the trace command below — auth, maintenance, transfer ≥ 88%; services, web ≥ 90%; run.py ≥ 35% (CLI paths are covered by subprocess tests not seen by trace). Record measured values in BUILD_REPORT. Do not add a gate that fails on numbers you have not measured.
- Tests: `test_package_requires_all_linked_screenshots` (temp copy of the tree without `g_reconciled.png` → package.sh exit nonzero naming the file), `test_report_run_block_lists_png_hashes` (call the report writer function on a temp dir with two fake PNGs).

## D. K20 기부자별 발급명세서 (DoD 1 and 5; ≈15 min)
- Map K20 open steps: from 기부금발급내역 select a donor's issued entries, open 기부자별 발급명세서, verify the total; sort options on the history. Source: data1 wr_id=67 (statement), 77 (totals), 78 (history sorting). Tag in the guide: **Observed** that the statement and sort exist; layout and fields **Inferred**; void/reissue treatment **Needs confirmation** (add to QUESTIONS_FOR_TEMPLE_ADMIN.md).
- Route `GET /receipts/statement?household=&year=&donor=` (종무원+): issued, non-void receipts for that donor and year, columns 발급번호 · 발급일 · 기부 기간 · 금액; total row in digits and in Korean (reuse the receipt's 금 …원정 helper); 직인 placeholder; voided receipts listed separately as "취소된 발급" and excluded from the total. Print-preview HTML in your own layout.
- History page: sort select `발급일순 / 발급번호순 / 금액순` (`sort=date|no|amount`, default date desc, server-validated whitelist), checkbox per row and button "기부자별 발급명세서" that opens the statement for the checked rows (`ids=` list; all must belong to the same donor and year, else Korean 422).
- Tests: `test_donor_statement_totals_exclude_voided_and_match_receipts`, `test_donor_statement_rejects_mixed_donors`, `test_receipt_history_sort_whitelist`, `test_donor_statement_escapes_donor_name`.
- Walkthrough D: after `d_receipt_history.png`, check the issued row → "기부자별 발급명세서" → assert the total equals the issued amount (80,000원, 금 팔만원정) → `d_donor_statement.png`. Add labels to `REQUIRED_LABELS`, add the PNG to package.sh's list, REPORT.md's D row and the K20 matrix row (status stays IN-PROGRESS).

## E. Bookkeeping (≈5 min, last)
- E1: PARITY_MATRIX.md: add Round 6 test names to K01 K02 K03 K04 K05 K20; mark each "Round 5 review (open):" item as "fixed in Round 6 (`test_name`)" only when that test passes; add `d_donor_statement.png` to K20 marked "awaiting Round 6 driver run". Keep every status IN-PROGRESS or TODO and 26 rows matching the map.
- E2: docs/MIGRATION_NOTE.md (replay, collision review, schema-4 backup/restore, missing-destination recovery); docs/ADMIN_GUIDE.md (restore/recovery commands with `--actor`).
- E3: STATE/BUILD_REPORT.md: each step with exact command, exit code and test count; trace coverage numbers; what was not run and why; any changed assertion.

## Stretch (only if A–E are done, in this order)
- S1 · K17 기간 연장 / 미수 정정: on a 동참금 registration, action "기간 연장" creates the next term (start = prior end + 1 day, end = start + event period − 1 day, new unpaid = event fee) after a confirmation page; "미수 정정" offers 금액 수정 / 0원 처리 / 접수 취소, each requiring a reason and writing an audit row; closed ledger rows are never altered. Tests `test_extend_term_from_prior_expiry_creates_new_dues`, `test_extend_term_leap_year_and_month_end_boundaries`, `test_arrears_zero_and_cancel_are_audited_and_keep_ledger`. Matrix K17 TODO → IN-PROGRESS only with these passing.
- S2 · K23 filtered ledger export in scenario C: after close, apply a date filter and download `ledger.xlsx` via `page.expect_download()`; parse with `transfer.read_xlsx`; assert row count and total equal the on-screen totals; screenshot `c_export.png`.
- S3 · W3: per-ID table in docs/WORKFLOW_GUIDE.md (K01–K26: 담당 · 입력 · 저장 결과 · 출력 · 정정 방법 · 근거 tag).

## Deferred (kept in checklist)
K11 K18 K21 K26; K15 payment matching; K19 donor reconciliation and total modes; K23 closing queue; K24 month/year close, 계표, 결의서, 총계정원장; print variants K08 K12 K13; K02 calendar navigation; K25 recipient review/templates; operational-record CSV/XLSX import.

## Acceptance commands (run from /workspace/kumgang; record exit codes)
```bash
nice -n 10 bash prototype/run_tests.sh; echo EXIT=$?                  # 0; ≥130 + every test_round6 name listed as ok
nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_round6.py' -v 2>&1 | tail -3; echo EXIT=$?
python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py prototype/run.py walkthroughs/run_walkthroughs.py; echo EXIT=$?
node --check prototype/kumgang/static/app.js; bash -n walkthroughs/run.sh tools/package.sh; echo EXIT=$?
# H1 by hand on a scratch copy of the schema-4 fixture:
#   python3 prototype/run.py --db /tmp/kg6/v4.db --backup /tmp/kg6/v4.bak; echo EXIT=$?   → 0
# H2 by hand: rm /tmp/kg6/live.db; KUMGANG_ACTOR_PASSWORD=<fixture pw> python3 prototype/run.py --db /tmp/kg6/live.db --restore /tmp/kg6/v4.bak --actor admin; echo EXIT=$?  → 0
nice -n 10 bash walkthroughs/run.sh; echo EXIT=$?                     # builder sandbox may return 77; driver must get 0 with A–G 통과 + 패키지 line
bash tools/package.sh; echo EXIT=$?                                   # 0 only when all linked PNGs exist
unzip -l kumgang-deliverables.zip | grep -c 'walkthroughs/screenshots/.*\.png'   # 17 after D (16 before D)
nice -n 10 python3 -m trace --count --missing --summary --coverdir /tmp/kg_trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py' | grep -E 'kumgang\.(auth|db|services|maintenance|transfer|web)|run '
grep -rnIE "KUMGANG_(ADMIN|NEW|ACTOR)_PASSWORD=[^\"$ ]|password *= *['\"][^'\"]+['\"]" prototype/kumgang prototype/run.py prototype/README.md walkthroughs docs tools; echo EXIT=$?   # expect 1 (no match)
grep -c '^| K' PARITY_MATRIX.md                                      # 26
git diff --check -- prototype walkthroughs docs PARITY_MATRIX.md STATE/BUILD_REPORT.md tools; echo EXIT=$?
```

## Evidence to capture
- Screenshots (Round 6 driver run; all regenerated): a_*, b_*, c_*, d_receipt_preview, d_receipt_history, **d_donor_statement.png** (statement for the fictional donor with total 80,000원 / 금 팔만원정 and the 직인 placeholder), e_*, f_*, g_dryrun, g_reconciled. If you can run the browser, open d_donor_statement.png and g_dryrun.png with the image viewer and describe them; otherwise write "awaiting driver".
- walkthroughs/REPORT.md generated run block with PNG sha256 values that match the files and the ZIP manifest.
- BUILD_REPORT: per-step command/exit/test count; H1/H2 manual CLI transcripts (exit codes only, no passwords); trace coverage vs C4 targets; package.sh output and ZIP entry count.
