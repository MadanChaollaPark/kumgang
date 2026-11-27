# STATE/PLAN.md — Round 11 (next-run round 4), PACKAGE_MODE, contract-first

Written 2026-11-27 KST by the planner (retry after the first plan attempt ended on a connection reset; that attempt left no repository changes). Lanes: `STATE/logs/iter11_lanes.json` (1 lane). Target round: 105 minutes; the package is sized for 45 minutes. 80 box-running minutes remained at round entry, so this is the release round: finish it even past the cutoff.

Inputs: `STATE/REVIEW.md` (iter10 FAIL, tests PASS, regressions FOUND, row gate kept none and withheld none), `STATE/logs/iter10_review_sol.log`, `STATE/BUILD_REPORT.md` (no builder reports: every iter10 builder stopped on a Codex 401 token expiry; partial patches were tested), `LOOP_LOG.md` (iter10 integrated k26, foundation-import, k18, k21, k25 partials; k11, k17, k24 partials failed their own lane tests with 422 and were not integrated; VERIFIED=0 IN-PROGRESS=24 TODO=2), `PARITY_MATRIX.md`, owner close-out focus 2026-11-26. Map K01–K26 and existing evidence are unchanged; new findings go to `docs/lanes/pilot-release.md` as proposed appendix entries.

## Scope decision

The round brief caps this round at 1 lane and asks for one serial release package that puts the benchmark, clean install, guides and the archive first. The owner focus asks for 4 re-queued patch lanes plus K18/K21/K24/K25. Both cannot fit, so the lane cap and PACKAGE_MODE win. The single lane targets the 4 rows that are closest to done on main and need no frozen-contract change beyond what the planner made below: **K18, K21, K25, K26**. Pilot scope stays fixed.

Not in this round (stay IN-PROGRESS/TODO in the matrix, listed as deferred work in the guides):
- K11, K17, K24: the iter10 partial patches (`STATE/logs/iter10_{k11-sinsu,k17-term,k24-accounting}.patch`) fail their own lane tests with 422 on `/chukwon/26/member/67`, `/intake/21/pay` and `/accounting/close`. The iter08 saved patches in `/workspace/vendor-hunt/screenshot-fix/retries/` remain the starting point for a later round.
- FOUNDATION linked-rite CSV/XLSX import (Must-fix M3 below) needs `transfer.py` planning and commit work that does not fit in the 45-minute package next to the release steps.

## 1. Must-fix carried from iter10 (regressions first)

| # | Finding | Resolution this round | Evidence |
|---|---|---|---|
| M1 | Import audit digest accepted entity ID `1` → `1.5`; a nonnumeric ID raised `ValueError` | FIXED in contract (`auth.import_change_digest` takes exact `int`/`str` values only; `verify_import_details` returns the damaged audit id on malformed rows) | `test_contracts.ImportAuditContractTests.test_import_audit_rejects_altered_or_malformed_detail_ids` |
| M2 | K25 birthday handoff ignored the reviewed filters (May 1–7 solar 신도 search preselected a lunar-May 비신도) | Contract part FIXED: `LINKS["birthday_list"]` now carries `{filters}` (start/end/min_age/max_age/kind, URL-encoded) from `web.py` 생일관리. Lane fixes `messaging.audience_for` | lane test `test_k25_birthday_handoff_keeps_reviewed_filters` |
| M3 | Linked-rite import: CSV/XLSX export with a leap-month rite linked to a cancelled registration; dry run omitted it and commit saved neither record | OPEN, deferred (see Scope decision). Keep FOUNDATION IN-PROGRESS | — |
| M4 | K18 patron change replaced an explicit custom inscription with generated text | Lane (rites.py `_values`) | `test_k18_patron_change_keeps_custom_inscription` |
| M5 | K11, K17, K24 placeholders and missing captures | OPEN, deferred (see Scope decision) | — |

Withheld last round: none (no lane claimed VERIFIED because every builder stopped on the token error).

## 2. Frozen contracts (do not edit in the lane)

Exactly the `frozen_contracts` list in `STATE/logs/iter11_lanes.json`: schema and migrations (`db.py`, `maintenance.py`, `seed.py`), auth/roles/audit (`auth.py`), routing, menus, shell and entry links (`web.py`, `services.py`, `__init__.py`, `domains/__init__.py`, `static/`, `run.py`), print interface (`page.print_document`), test and walkthrough discovery (`run_tests.sh`, `test_contracts.py`, `test_round*.py`, `test_web.py`, `test_services.py`, `check_evidence.py`, `fixtures/`, `bench/`, `run.sh`, `run_walkthroughs.py`, `REPORT.md`, `output.log`), the 18 A–G screenshot files by exact path, `tools/`, `PARITY_MATRIX.md`, `README.md`, and the evidence docs (`WORKFLOW_GUIDE`, `EVIDENCE_INDEX`, `MIGRATION_NOTE`, `QUESTIONS_FOR_TEMPLE_ADMIN`, `CONTRACTS`, `docs/evidence/`). `docs/BENCHMARK.md`, `docs/ADMIN_GUIDE.md` and `docs/USER_GUIDE.md` move to the release lane this round.

Round 11 planner contract edits: `prototype/kumgang/auth.py` (M1), `prototype/kumgang/domains/__init__.py` and `prototype/kumgang/web.py` (M2 link), `prototype/tests/test_contracts.py` (M1 test), `docs/CONTRACTS.md` § Round 11, and the expected K25 birthday link in `prototype/tests/test_lane_k25_messaging.py` (lane-owned file, updated so the tree stays green).

## 3. Lane `pilot-release` — K18, K21, K25, K26 + release (serial, 45 minutes)

Rules: edit only the lane `paths`. Fictional data only. K25 writes only the local outbox; no network clients. Every confirm step signs the reviewed revision. Capture with `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only <prefix> --out walkthroughs/screenshots`, open each PNG and confirm it shows the saved outcome, then keep the PNGs (flat file names). Do not edit PARITY_MATRIX.md; put the proposal in `docs/lanes/pilot-release.md`.

### 3.1 K18 생전예수재·생전위패 (10 min)
- Saved outcome: rite row in the saved list with corrected patron and the custom 위패 문구 kept; printable preview.
- Correction path: edit (patron reassignment, custom inscription) and audited delete from the list.
- Change: in `domains/rites.py`, regenerate `tablet_text` only when the submitted value is blank or equals the previous generated default; a submitted custom value always wins.
- Named tests (`cd prototype && PYTHONPATH=.:tests python3 -m unittest -v test_lane_k18_rites`): new `test_k18_patron_change_keeps_custom_inscription`, plus `test_k18_stale_rite_confirmation_rejected_after_household_change` (stale confirmation) and `test_k18_removed_member_excluded_from_rite_lookup_and_tablet` (exclusion); add either if missing.
- Scenario `K18. 생전예수재·생전위패 접수·정정·인쇄` (`living_rites_journey`, `--only k18`): add a patron change with a custom inscription. Screenshots `walkthroughs/screenshots/k18_rite_list.png`, `walkthroughs/screenshots/k18_rite_print.png`, new `walkthroughs/screenshots/k18_custom_kept.png`.

### 3.2 K25 문자 준비, local outbox only (10 min)
- Saved outcome: reviewed recipient list archived as 보관(미발송); nothing is sent.
- Correction path: exclude recipients and re-review; stale archive confirmation rejected.
- Change: `audience_for(conn, "birthday", …)` applies the carried `start`, `end`, `min_age`, `max_age`, `kind` through `svc.birthdays(conn, …)`; missing filters keep the month-only behaviour. Show the carried filters on the review page.
- Named tests (`test_lane_k25_messaging`): new `test_k25_birthday_handoff_keeps_reviewed_filters` (fictional May 1–7 solar 신도 search excludes a consenting 비신도 with lunar May 25), `test_k25_list_handoffs_load_birthday_modum_event_audiences`, `test_k25_stale_archive_confirmation_rejected_after_recipient_change`, `test_k25_removed_member_excluded_from_audience`, contract `test_domain_modules_have_no_network_clients`.
- Scenario `K25 · 문자 수신자 검토 및 로컬 보관` (`local_archive_journey`, `--only k25`). Screenshots `walkthroughs/screenshots/k25_handoff.png`, `walkthroughs/screenshots/k25_review.png`, `walkthroughs/screenshots/k25_archived.png`.

### 3.3 K21 개인 기부금영수증 re-claim (5 min)
- Saved outcome: two-copy member receipt reissued after correction; voided preview with print disabled.
- Correction path: void and reissue through core history.
- Named tests (`test_lane_k21_member_receipt`): `test_k21_stale_issue_review_rejected_after_member_change`, `test_k21_removed_member_excluded_from_receipt_lookup_and_certificate`, `test_k21_core_history_void_disables_print`, `test_member_receipt_void_and_reissue_through_core_history`.
- Scenario `K21. 가족 개인 영수증 발급·취소·재발급과 두 부 인쇄` (`member_receipt_copies_and_correction`, `--only k21`). Screenshots `walkthroughs/screenshots/k21_two_copies.png`, `walkthroughs/screenshots/k21_voided.png`.

### 3.4 K26 49재 일정 re-claim (5 min)
- Saved outcome: memorial plan with 7 linked schedule rows (category `49재`) and printable 49재 일정표.
- Correction path: re-plan after a death-date change; calendar edits limited to 시간/메모; delete only from the 49재 screen with a reviewed revision.
- Named tests (`test_lane_k26_49jae`): `test_k26_stale_plan_confirmation_rejected_after_death_date_change`, `test_k26_stale_delete_confirmation_rejected_after_schedule_change`, `test_k26_calendar_edit_keeps_49jae_category_and_print`, `test_k26_spirit_and_household_delete_blocked_while_plan_exists`.
- Scenario `K26. 49재 일정 확정·정정·인쇄·삭제` (`memorial_plan_lifecycle`, `--only k26`). Screenshots `walkthroughs/screenshots/k26_plan_print.png`, `walkthroughs/screenshots/k26_calendar_locked.png`.

### 3.5 Release (15 min, after 3.1–3.4)
1. Benchmark: `cd prototype && nice -n 10 python3 bench/bench.py --members 10000 --seed 20261122` (check `--help` for the exact entry); record environment, thresholds (search p95 ≤300 ms, intake p95 ≤300 ms, monthly report ≤1000 ms, XLSX export ≤5000 ms) and measured results in `docs/BENCHMARK.md`.
2. Guides: `docs/ADMIN_GUIDE.md` and `docs/USER_GUIDE.md` state the shipped pilot scope (rows VERIFIED after this round) and the deferred work (K11, K17, K24, FOUNDATION linked-rite import, the remaining IN-PROGRESS rows).
3. Suites: `nice -n 5 bash prototype/run_tests.sh` (exit 0) and `flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh` (exit 0, pass count equals the discovered scenario count).
4. Archive and clean install: `bash tools/package.sh --output /tmp/<tmpdir>/candidate.zip` then `bash tools/check_release.sh /tmp/<tmpdir>/candidate.zip kumgang-deliverables.zip` (see the script header for its arguments); confirm the zip excludes vendor stills, `work/`, `sources/`, databases and backups. Remove temporary folders.
5. Report in `docs/lanes/pilot-release.md`: commands, exit codes, benchmark numbers, PNG SHA-256, and matrix proposals (ID, status, test, screenshot, open items) for K18, K21, K25, K26 (VERIFIED only if their named tests and scenarios passed in this run).

## 4. Driver after the build
Run `nice -n 5 bash prototype/run_tests.sh` and `bash walkthroughs/run.sh`; both must exit 0. Matrix updates come from the lane proposal only after those runs. Known flake: `test_round6.RecoveryTests.test_restore_into_missing_destination_rejects_wrong_password` timed out once at the 10 s subprocess limit under CPU load during planning (frozen test; rerun once before treating it as a regression).
