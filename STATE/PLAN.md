# Round 7 PLAN — BUILDER work package (≈45–70 min core; stretch after)

Written 2026-11-24 13:45 KST by the orchestrator. Next-round cutoff 2026-11-24 18:50:17 KST; **packaging mode from 17:50:17 KST**: stop feature work by 17:20 KST, then run the final suite and write BUILD_REPORT. This is probably the last build round, so a green, honest tree beats extra features. Inputs: STATE/REVIEW.md (Round 6 FAIL, both reviewers agree on attempt 3; Tests PASS), driver gate (unit_api exit 0, 4 evidence checks + 150 tests; walkthrough exit 0, A–G passed 2026-11-23 19:31:32–44 KST, 17 captures), Opus reviewer re-run 22:12 KST (17/17 PNG hashes match REPORT.md and ZIP `40c59166…47a1`), map K01–K26 (revision 2026-11-22 09:40, unchanged, IDs match the matrix 1:1), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED). The orchestrator already applied the Round 6 reviewer matrix updates (header and screenshot provenance now cite the Round 6 driver run and the 22:12 re-run; "Round 6 review (open):" items on K01 K02 K03 K04 K05 K06 K19 K20) and rewrote STATE/CHECKLIST.md (findings I1–I10).

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

Goal: fix the Round 6 regression (I1: any regression fails the round), make the reviewer's failing K20 probe pass (I2), close the release-gate and import-identity defects (I3–I7), then implement K17 (TODO → IN-PROGRESS).

## Ground rules
- Work only in /workspace/kumgang. Do not edit driver.py, LOOP_LOG.md, GOAL.md, STATE/CHECKLIST.md or STATE/ALL_DONE. No git commit/tag/push. No network except public package installs. Fictional data only. Never commit a password.
- H8 (driver tie-break and package gate in driver.py) is owner-only.
- If your sandbox cannot bind TCP, `bash walkthroughs/run.sh` returns 77; the driver runs it. Every new or changed Playwright selector must be in `REQUIRED_LABELS` and pass `test_walkthrough_labels_exist_in_rendered_pages` in-process. Do not create or edit PNGs by hand. Add any new PNG name to the `screenshots` tuple in `tools/package.sh` and to the matrix row only as "awaiting Round 7 driver run".
- Do not delete or weaken existing tests. If an assertion must change, say why in BUILD_REPORT.
- New tests go in `prototype/tests/test_round7.py`. Run `nice -n 10 bash prototype/run_tests.sh` after each lettered step and keep exit 0.
- Time box: A ≤ 45 min, B ≤ 20 min, C ≤ 10 min. If A overruns, finish A + C and record B as not done.

## A. Must-fix defects from the Round 6 review

### A1 · Restore over a damaged destination (I1 regression, I8; K01 K02 K03; DoD 3/4)
- `maintenance.restore_over_current` (`maintenance.py:143-150`): stop calling `validate_snapshot` on the **destination**. Validate only what restore needs from it: it opens as SQLite, has `app_user` with the columns `authenticated_admin` reads, and the actor is an active 관리자 with the right password. Read destination audit hashes inside `try`; if `audit_log` is missing or unreadable, record `pre_restore_audit_count: null` and `destination_damaged: [reasons]` in the restore audit detail instead of refusing.
- Run the full structure/integrity/audit-chain check on the destination only to **describe** damage (list of Korean reasons), never to refuse. Always save the pre-restore copy (`<db>.pre-restore-YYYYmmddHHMMSS`, 0600) before replacing.
- Split messages: snapshot failures say `백업 파일의 …`, destination failures say `현재 자료 파일의 …`. `validate_integrity` takes a label argument; no message may blame the backup for a destination fault.
- If the destination's `app_user` itself is unreadable, refuse with `현재 자료 파일에서 관리자를 확인할 수 없습니다. 자료 파일을 다른 이름으로 옮긴 뒤 --restore로 복구해 주세요.` (the documented missing-file route from Round 6), exit 1, destination unchanged.
- Docs: fix `prototype/README.md:28` (backups below schema 4 are refused; schema 4–current backups restore onto any current destination). Add a "손상된 자료 파일 복구" section to docs/ADMIN_GUIDE.md with both routes (over the damaged file; move aside then missing-file recovery).
- Tests (`test_round7.py`):
  - `test_restore_healthy_backup_over_destination_missing_column` — current backup B; destination copy with `ALTER TABLE schedule DROP COLUMN title`; `python3 prototype/run.py --db D --restore B --actor admin` (password via `KUMGANG_ACTOR_PASSWORD`) → exit 0; `schedule.title` present; pre-restore file exists and equals the damaged bytes (sha256); last audit row `maintenance.restore` with `destination_damaged` naming `schedule.title`; `verify_audit_chain` is None; calendar page returns 200 through the handler.
  - `test_restore_over_destination_with_broken_audit_chain` — tamper one destination audit row → restore exit 0, chain valid after restore.
  - `test_restore_refuses_when_destination_admin_unreadable` — drop `app_user` on destination → exit 1, Korean message containing `현재 자료 파일`, destination sha256 unchanged.
  - `test_restore_error_messages_name_the_failing_file` — damaged **backup** message contains `백업`; damaged destination never produces `백업의 … 실패`.
  - Keep `test_restore_refuses_snapshot_missing_column_without_touching_destination` passing.

### A2 · Donor statement identity (I2; K19 K20; DoD 1/5)
- `services.donor_statement` (`services.py:970-991`): the grouping key becomes `(household_id, year, donor_name, donor_birth)` where `donor_birth` is the stored masked identifier (normalize whitespace; empty = unknown). Rules: two different non-empty identifiers → `RuleError("기부자 식별번호가 서로 다른 발급 내역은 한 명세서에 합칠 수 없습니다.")` (HTTP 422). Mixed known + empty → 422 with `식별번호가 없는 발급 내역이 있어 같은 기부자인지 확인할 수 없습니다. 발급 내역에서 기부자 정보를 정정한 뒤 다시 선택해 주세요.` All empty → allowed, and the statement shows `기부자 식별번호 미기재` in the header.
- Household/year/donor entry path: add optional `birth=` parameter. Without it, when the matching receipts carry more than one identifier, return 422 listing the masked identifiers (escaped) as links, each re-requesting with `birth=`. History page checkbox form passes `ids=` as today.
- Statement header prints the masked identifier.
- Tests:
  - `test_donor_statement_rejects_conflicting_identifiers_by_ids` — two receipts, household 1, 2026, name `가상동명`, `800101-*******` ₩20,000 and `900202-*******` ₩30,000; `GET /receipts/statement?ids=1,2` as clerk → 422, body has no `50,000`.
  - `test_donor_statement_household_path_requires_identifier_choice` — same data via `household=&year=&donor=` → 422 with both masked IDs; with `birth=800101-*******` → 200, total `20,000원`.
  - `test_donor_statement_mixed_known_and_unknown_identifier_rejected`.
  - `test_donor_statement_void_and_reissue_total` — issue ₩40,000, void, reissue ₩45,000 for the same donor → statement total `45,000원`, cancelled section lists the voided number, `금 사만오천원정`.
  - Keep `test_donor_statement_rejects_mixed_donors` passing.
- Walkthrough D: after `d_donor_statement.png`, void the receipt from history, reissue it for the same rows, reopen the statement and assert the cancelled section shows the voided number and the total equals the reissued amount. Capture `d_statement_reissued.png`. Add labels to `REQUIRED_LABELS`, the PNG to package.sh and REPORT.md's D row, and to the K20 matrix row ("awaiting Round 7 driver run").

### A3 · Release gate (I3; D7; DoD 5/6)
- `tools/package.sh`: fail (Korean message, nonzero) when the `<!-- RUN:BEGIN -->` block is missing, has no hash rows, reports `실패` > 0, `건너뜀` > 0 or `종료 코드` ≠ 0, or when the set of hashed PNGs differs from the required set. Remove the `if run_images and …` short-circuit.
- Accept `--output PATH` (default `kumgang-deliverables.zip`). `walkthroughs/run.sh` builds to `$root/.release-candidate.zip`, runs the clean-extraction check (manifest hashes, `--reset --check --port 0`, packaged `bash prototype/run_tests.sh`) on the candidate, and only then `mv` it over `kumgang-deliverables.zip`. On any failure delete the candidate, keep the previous ZIP, exit nonzero.
- Tests: `test_package_rejects_missing_run_block`, `test_package_rejects_empty_run_block`, `test_package_rejects_run_block_with_failures`, `test_package_rejects_hash_mismatch` (temp tree copies; assert nonzero exit and that no ZIP appears at `--output`), `test_release_wrapper_keeps_previous_zip_on_failed_check` (shell test of the wrapper's promote step with a forced failing check: previous ZIP sha256 unchanged; factor the promote step into a small function or script so it is testable without a browser).

### A4 · Import identity review (I4, I5; K04 K05 K06; DoD 2/4)
- Family rows (`transfer.py:509`): when `row.number` (가족번호) resolves to an existing member whose normalized name **or** relationship differs from the incoming row, classify the row `검토 필요` with reason `가족번호가 같은 다른 사람일 수 있습니다.` and choices `기존 가족 #n 갱신` / `새 가족으로 추가` / `건너뛰기` (no default; signed by the existing confirmation token). The dry-run diff table shows the current name/relationship and how many 영가 (복위) and 행사 참가 links point to that member.
- Household rows (`number_collision`, `transfer.py:546-550`): when neither side corroborates by phone/mobile (either side has no contact digits) and the address changes, classify `검토 필요` with reason `연락처로 같은 세대인지 확인할 수 없습니다.` Same choices as the household collision.
- Tests (CSV and XLSX for each): `test_import_family_number_collision_requires_choice_and_keeps_links` (영가 linked to member 2; import `가상다른사람,자,2` → 검토 필요, ready False; commit without choice → 409/422 no writes; choose 새 가족 → member 2 unchanged, 영가 still linked to member 2 and its name, new member added; rollback test via forced failure leaves counts unchanged), `test_import_address_change_without_contact_requires_choice`, `..._xlsx` variants. Keep `test_import_commit_reconciles_counts_and_is_idempotent` and G's expected counts passing (adjust the G fixture only if it hits the new review; say so in BUILD_REPORT).

### A5 · WAL backup reuse and CLI actor (I6, I7; K01; DoD 3/4)
- I6: restore opens the backup read-only through a temp copy (or `?mode=ro&immutable=1`) so no `-wal`/`-shm` appears beside the backup. Test `test_wal_origin_backup_restores_twice` (source in `journal_mode=WAL`, backup, restore to missing path twice → both exit 0, no sidecars beside the backup).
- I7: `--add-user` on a database that already has an active 관리자 requires `--actor NAME` and the actor's password (`KUMGANG_ACTOR_PASSWORD` or getpass), records audit `user.create` with actor id/username, new username and role. Without `--actor` or with a wrong password → exit 1, no user created. Bootstrap (no users) keeps current behavior, logged as `actor: bootstrap`. Tests `test_cli_add_user_requires_admin_actor`, `test_cli_add_user_rejects_clerk_actor_and_wrong_password`, `test_cli_add_user_audit_records_actor_and_role`. Update ADMIN_GUIDE account section.

## B. K17 동참금 기간 연장 / 미수 정정 (TODO → IN-PROGRESS; DoD 1/2)
- Map K17 steps 1–3 (source data1 wr_id=68, 2021 term and arrears update): extension starts the day after prior expiry, lasts the configured event period, new unpaid = event fee; arrears correction offers 수정 / 0원 처리 / 취소; operator reviews regenerated dates and balance. Tag in WORKFLOW_GUIDE: steps **Observed** (wr_id=68), screen layout **Inferred**, month-end/leap rules **Needs confirmation** (add to QUESTIONS_FOR_TEMPLE_ADMIN.md).
- Schema 7 migration: `registration.term_start`, `term_end` (nullable TEXT; backfill from `event.start_on/end_on`), `renewed_from_id` (FK registration, UNIQUE). Table `arrears_adjustment(id, registration_id, kind CHECK IN ('수정','0원','취소'), before_amount, after_amount, reason NOT NULL, actor_id, created_at)`. Keep A1 version-aware validation working for 4–7 (`test_restore_schema4_backup_onto_schema4_and_schema5_destinations` must still pass).
- Registration detail: button `기간 연장` (동참금 only) → confirmation page showing new 시작일/종료일/동참금 → POST creates the next registration (same household, participants, slot kept if the event is the same, else none), unpaid = fee, audit `registration.extend`. Second extension of the same registration → 409.
- `미수 정정` form: kind + amount (for 수정) + required reason; `0원` sets pledged = paid total; `취소` sets status 취소 only when no payments, else 422 `입금 내역이 있는 접수는 취소할 수 없습니다. 0원 처리를 사용해 주세요.` Ledger rows never change. Audit `registration.adjust` with before/after.
- Term length = event `end_on − start_on + 1` days; new start = prior end + 1 day.
- Tests: `test_extend_term_from_prior_expiry_creates_new_dues`, `test_extend_term_leap_year_and_month_end_boundaries` (2027-02-28 → starts 2027-03-01; 2028-02-29 boundary), `test_extend_twice_rejected`, `test_arrears_edit_zero_and_cancel_are_audited_and_keep_ledger` (ledger sha of rows unchanged), `test_arrears_correction_requires_reason_and_clerk_role` (viewer → 403).
- Walkthrough B: after `b_paid.png`, open the registration, `기간 연장` → confirm → assert new dates and 미수 equal fee → `b_extend.png`. Add labels, PNG to package.sh, REPORT.md, matrix K17 ("awaiting Round 7 driver run"). Set K17 to IN-PROGRESS only with these tests passing.

## C. Bookkeeping (≈10 min, last; start by 17:20 KST)
- C1 · PARITY_MATRIX.md: add Round 7 test names to K01 K02 K03 K04 K05 K06 K17 K19 K20; change each "Round 6 review (open):" item to "fixed in Round 7 (`test_name`)" only where that test passes. Keep 26 rows in map order; no VERIFIED. Check: `diff <(grep -oE '^\| K[0-9]{2}' PARITY_MATRIX.md | cut -c3-) <(grep -oE '^### K[0-9]{2}' /workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md | cut -c5-)` exit 0.
- C2 · W3 (only if time remains): per-ID table in docs/WORKFLOW_GUIDE.md, K01–K26: 담당 · 입력 · 저장 결과 · 출력 · 정정 방법 · 근거 tag (EV id). Must pass `prototype/tests/check_evidence.py`.
- C3 · docs/MIGRATION_NOTE.md (family/address identity review, damaged-destination restore, WAL), ADMIN_GUIDE (restore, add-user actor), USER_GUIDE (기간 연장, 미수 정정, 명세서 identifier rule).
- C4 · STATE/BUILD_REPORT.md: each step with command, exit code, test count; trace coverage (`nice -n 10 python3 -m trace --count --missing --summary --coverdir STATE/logs/trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'`) vs `prototype/tests/coverage_target.md`; what was not run and why.

## Acceptance commands (all must hold at the end)
1. `nice -n 10 bash prototype/run_tests.sh` → exit 0; test count > 150; `python3 -m unittest discover -s prototype/tests -p 'test_round7.py' -v` → all named tests above that were implemented pass.
2. `bash walkthroughs/run.sh` → exit 0 (driver) or 77 (sandbox without TCP; state it). Driver captures expected: 17 existing + `d_statement_reissued.png` + `b_extend.png` (if B done).
3. `bash tools/package.sh --output /tmp/k7.zip` with the current REPORT run block missing the new PNGs → nonzero (expected until the driver run); with the RUN block removed in a temp copy → nonzero.
4. Matrix ID diff exit 0; `grep -oE '^\| K[0-9]{2} [^|]*\| [A-Z-]+ ' PARITY_MATRIX.md | awk -F'|' '{print $3}' | sort | uniq -c` shows K17 IN-PROGRESS only if B tests pass.
5. `grep -rnIE "KUMGANG_(ADMIN|NEW|ACTOR)_PASSWORD=[^\"$ ]|password *= *['\"][^'\"]+['\"]" prototype/kumgang prototype/run.py prototype/README.md walkthroughs docs tools` → exit 1 (no matches).
6. `grep -c 'Reviewers are Kiro Opus 5.5 and Codex Sol' GOAL.md STATE/PLAN.md` → ≥1 each.

## Evidence to capture (driver run)
- `d_statement_reissued.png`: statement with 취소된 발급 section and reissued total (K20).
- `b_extend.png`: renewed registration with new 시작일/종료일 and 미수 = fee (K17).
- Existing 17 captures re-taken by the same run; REPORT RUN block lists all hashes.

## Stretch (only if A–C are done before 17:20 KST, in this order)
- S1 · K26 49재 일정: from a 영가 with 별세일, `49재 일정 만들기` → preview of 7 dates (초재 = death date + 6 days counting the death day as day 1, then every 7 days to 칠칠재 day 49; rule tagged **Needs confirmation**) → confirm saves 7 `schedule` rows linked to the 영가 → printable list. Tests `test_49jae_dates_counting_rule`, `test_49jae_requires_confirmation_and_is_idempotent`, `test_49jae_correction_regenerates_after_death_date_edit`. K26 → IN-PROGRESS only with these passing.
- S2 · K23 filtered ledger export in scenario C → `c_export.png` (parse with `transfer.read_xlsx`; row count and total equal the screen).
- S3 · I9 import audit: store all changed record IDs/field names in an `import_change` table linked to the audit row instead of capping at 500; test with 600 rows.

## Deferred (kept in checklist)
K11 K18 K21; K15 payment matching; K19 total modes and seal controls; K24 period reports; print variants K08/K12/K13; K02 calendar navigation; K25 recipient review/templates; operational-record CSV/XLSX import; H8 (owner).
