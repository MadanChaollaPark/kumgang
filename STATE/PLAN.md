# STATE/PLAN.md — Round 9 (next-run round 2), contract-first plan

Written 2026-11-26 11:15 KST by the planner. Round entry budget: 239.0 box-running minutes. Target round duration 105 minutes; every package is sized for at most 45 minutes. Lanes: `STATE/logs/iter09_lanes.json` (8 lanes, disjoint paths).

## 1. Inputs and carried findings

- `STATE/REVIEW.md` (iter08, written 10:45:29) says the Sol review was missing. The raw `STATE/logs/iter08_review_sol.log` (10:45:28) contains a complete review: **FAIL, Tests PASS, Regressions FOUND, Foundation OPEN**. Driver pre-review runs: unit/API exit 0 (223 tests + 4 evidence checks), walkthroughs exit 0 (11 scenarios). No row was VERIFIED in Round 8 (`LOOP_LOG.md` 10:45:35: VERIFIED=0 IN-PROGRESS=23 TODO=3). No Row gate / Withheld lines exist for Round 8, so no withheld claim needs re-claiming; K11 was claimed VERIFIED by its builder but the lane was dropped before integration, so it is re-queued below.
- `LOOP_LOG.md`: lanes foundation-import, k17-term, k26-49jae and k11-sinsu were dropped at integration (09:04–10:10) only because of the frozen screenshot allowlist and the hard-coded `통과 7`. Both are fixed on main (6671e13: `check_evidence.py` regex, `test_round7.py` regex count).
- Planner scratch check (copy of HEAD with all four saved patches applied, 10:57–11:05 KST): `bash prototype/run_tests.sh` 257 tests OK; `bash walkthroughs/run.sh` exit 0 with 15 scenarios passed (A–G, FOUNDATION, K11, K17, K18, K21, K24, K25, K26). The patches apply cleanly with `git apply`.

### Must-fix carried from the Round 8 review (regressions first)

| # | Finding | Resolution this round | Evidence |
|---|---|---|---|
| R9-1 | REGRESSION: schema 7 upgrade froze event dates into `registration.term_*`; migrated rows did not follow event edits and K25 March expiry omitted them | **Fixed by planner** in `db.py` (no backfill; Round 8 copies cleared) | `test_upgraded_registration_term_follows_event_edit_like_new_registration`, `test_round8_backfilled_terms_are_cleared_but_renewals_keep_dates`; lane k25 adds `test_k25_upgraded_registration_expiry_follows_event_edit` |
| R9-2 | Household deletion silently removed saved 생전위패 | **Fixed by planner** in `services.py` (refuse while `living_rite` or `memorial_plan` exist; spirit delete refused while a plan exists) | `test_household_delete_refused_while_living_rite_exists`, `test_household_and_spirit_delete_refused_while_49jae_plan_exists` |
| R9-3 | Core `/receipts/<id>/print` keeps printing enabled for a cancelled receipt | **Fixed by planner** in `web.py receipt_preview` | `test_voided_core_receipt_preview_disables_print`; lane k21 adds `test_k21_core_history_void_disables_print` |
| R9-4 | Import replay, K11, K17, K26 lanes missing; menus/links reach HTTP 501; Alt N/Y/K/T not wired | Readiness hook + shortcuts **fixed by planner**; four lanes re-queued as apply-patch lanes | `test_unready_lane_handlers_are_hidden_from_menus_and_record_buttons`, `test_lane_menu_shortcuts_are_wired_in_shared_script`; lanes 3.1–3.4 |
| R9-5 | Matrix/build report must cite the Nov 26 driver run and the omitted lanes | Each lane's report carries its matrix proposal with the run time and PNG hash; the driver applies proposals to `PARITY_MATRIX.md` and writes `BUILD_REPORT.md` | lane reports |

## 2. Frozen contracts (edited before any builder starts)

See `docs/CONTRACTS.md` ("Round 9 changes") and `frozen_contracts` in the lanes file. Summary:

- Schema/migrations: `db.py` NULL-term rule (R9-1). No schema version change (still 7).
- Auth/roles/audit: unchanged. New K24 routes `/accounting/accounts` (GET all) and `/accounting/accounts/<id>` (GET all, POST 관리자, audited `accounting.account`), notice `account-renamed`; stubs at the end of `domains/accounting.py`.
- Routing/menus/app shell: `domains.is_ready` / `domains.path_ready`; the shell hides unready NAV entries and LINKS buttons. `static/app.js` handles Alt digits plus M, S, N, Y, K, T.
- Print interface: unchanged; core voided receipt now non-printable (R9-3).
- Tests and walkthrough discovery: unchanged discovery. `test_package_rejects_pass_count_below_scenario_count` creates `prototype/data` itself.
- Screenshots: only the 18 core A–G PNGs are frozen by exact path. `walkthroughs/screenshots/` as a whole is **not** frozen. Each lane owns exact PNG paths and commits them.

Planner baseline after the edits (scratch copies, both with and without the four patches): see section 6.

## 3. Lanes

Common rules for every lane:
- Work only inside the lane's `paths`. Do not edit frozen files; request contract changes under "Contract requests" in `docs/lanes/<lane>.md`.
- Use fictional data only. Browser runs: `PYTHONDONTWRITEBYTECODE=1 TMPDIR=$(mktemp -d) flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only <prefix> --out walkthroughs/screenshots` (temporary profile, temporary database, ephemeral loopback port; the runner stops its own server). This writes only the lane's declared PNGs. Commit them; no driver step creates them later. PNGs stay flat in `walkthroughs/screenshots/`.
- Full unit run in the worktree: `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh`. If the worktree lacks `work/frames`, run in a scratch copy with a read-only link to `/workspace/kumgang/work/frames` and record that.
- Every confirmation step must be tied to the reviewed revision (a token or hash of the reviewed values); a POST after the data changed must be rejected with 409/422 and nothing saved or audited.
- Report in `docs/lanes/<lane>.md`: commands with exit codes and KST times, PNG SHA-256, and a matrix proposal `{"<ID>": {"status", "test", "screenshot", "open"}}`. Claim VERIFIED only when the named scenario passed and the PNG shows the saved outcome; keep unresolved source questions in `open`.

### 3.1 foundation-import — FOUNDATION (K01, K04–K06 import/backup)
- Package: `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_foundation-import.patch` (report `iter08_foundation-import_report.md` beside it). Resolve trivial conflicts only inside lane paths. Then add the named tests below in `test_lane_foundation_import.py` (test-only; `maintenance.py` and `transfer.py` behavior may change only in `transfer.py`).
- Saved outcome: a skipped family row is reported as 건너뛰기, can be applied later, and every change is in `import_change` with audit linkage.
- Correction path: re-review the skipped row and apply; failed commit rolls back `import_change`.
- Named tests: existing six lane tests plus `test_foundation_round_trip_preserves_lunar_dates_and_status` (member export CSV and XLSX → import into a fresh fictional DB keeps 음력/윤달 flags, birth parts, registration status 취소/접수), `test_foundation_restore_checks_schema_before_replacing_data` (newer-schema and missing-column backups refused, destination bytes unchanged), `test_foundation_stale_import_confirmation_rejected_after_file_or_row_change`, `test_foundation_export_excludes_removed_members` (deleted member absent from member export).
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_foundation_import.py' -v` exit 0; full `bash prototype/run_tests.sh` exit 0; scenario `FOUNDATION. 가족 가져오기 건너뛰기·재검토·정정` via `--only foundation`; screenshot `walkthroughs/screenshots/foundation_skip_replay.png`.

### 3.2 k17-term — K17
- Package: `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_k17-term.patch`. Check the lane against the Round 9 NULL-term rule (an extension sets explicit dates on the new row only; the original keeps following the event).
- Saved outcome: renewed registration starting the day after the prior expiry with new dues equal to the fee; arrears 수정/0원/취소 rows in `arrears_adjustment`.
- Correction path: 미수 정정 with reason; cancel refused when payments exist; all audited.
- Named tests: existing lane tests plus `test_k17_stale_extension_confirmation_rejected_after_registration_change`, `test_k17_cancelled_registration_excluded_from_extension_and_expiry`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k17_term.py' -v`; scenario `K17. 동참금 기간 연장과 미수 수정·0원·취소` via `--only k17`; screenshots `walkthroughs/screenshots/k17_extended.png`, `walkthroughs/screenshots/k17_adjusted.png`.

### 3.3 k26-49jae — K26
- Package: `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_k26-49jae.patch` (copy also under `/workspace/vendor-hunt/passcount-fix/retries/`).
- Saved outcome: confirmed 7-step 49재 plan stored in `memorial_plan` + `schedule` rows; print preview for the memorial contact.
- Correction path: change death date (same plan row, schedules recalculated), confirmed delete.
- Named tests: existing lane tests plus `test_k26_stale_plan_confirmation_rejected_after_death_date_change`, `test_k26_spirit_and_household_delete_blocked_while_plan_exists`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k26_49jae.py' -v`; scenario `K26. 49재 일정 확정·정정·인쇄·삭제` via `--only k26`; screenshot `walkthroughs/screenshots/k26_plan_print.png`.

### 3.4 k11-sinsu — K11
- Package: `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_k11-sinsu.patch` (copy also under passcount-fix). The Round 8 builder already claimed VERIFIED; re-run and re-claim.
- Saved outcome: `sinsu_reading` with zodiac, ages and 삼재 result; prefilled from member birth data without changing the member.
- Correction path: edit regenerates the reading; admin-only audited delete.
- Named tests: existing lane tests plus `test_k11_stale_reading_confirmation_rejected_after_member_birth_change`, `test_k11_member_lookup_excludes_removed_members`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k11_sinsu.py' -v`; scenario `K11. 신수보기 저장·정정·인쇄·삭제` via `--only k11`; screenshot `walkthroughs/screenshots/k11_reading.png`.

### 3.5 k18-rites — K18
- Package: close the open K18 items. Alt Y now works (shared script); household deletion is now guarded in core. Add a list capture showing the saved record next to the print capture. Show the household-delete refusal message from the rites flow in the scenario.
- Saved outcome: `living_rite` 생전예수재/생전위패 with patron, lunar/leap date, tablet text; original print preview with `(직인)`.
- Correction path: edit, confirmed cancel (read-only, print disabled), admin delete.
- Named tests: existing eight lane tests plus `test_k18_stale_cancel_confirmation_rejected_after_rite_edit`, `test_k18_cancelled_rites_excluded_from_active_list_and_print`, `test_k18_household_delete_blocked_while_rite_exists`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k18_rites.py' -v`; scenario `K18. 생전예수재·생전위패 접수·정정·인쇄` via `--only k18`; screenshots `walkthroughs/screenshots/k18_rite_print.png`, `walkthroughs/screenshots/k18_rite_list.png`.

### 3.6 k21-member-receipt — K21
- Package: close K21 using the Round 9 core void guard. Add a capture of the voided two-copy preview with disabled 인쇄.
- Saved outcome: receipt with `member_id` and `donation_class`, two copies (기부자용/보관용) with the same serial.
- Correction path: void from core history (print now disabled there too) and reissue with a new serial.
- Named tests: existing lane tests plus `test_k21_stale_issue_review_rejected_after_member_change`, `test_k21_removed_member_excluded_from_receipt_lookup_and_certificate`, `test_k21_core_history_void_disables_print`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k21_member_receipt.py' -v`; scenario `K21. 가족 개인 영수증 발급·취소·재발급과 두 부 인쇄` via `--only k21`; screenshots `walkthroughs/screenshots/k21_two_copies.png`, `walkthroughs/screenshots/k21_voided.png`.

### 3.7 k24-accounting — K24
- Package: replace the stubs `accounting.accounts` / `accounting.account` with 계정과목관리: list accounts by 관/항/목, admin-only rename with reason, audited via `page.record_update`, rename visible in 계표 and 총계정원장. Link it from `/accounting`.
- Saved outcome: `period_close` rows with carry-in/out; signer presets; renamed account.
- Correction path: reopen with reason (admin), reclose; account rename.
- Named tests: existing ten lane tests plus `test_k24_account_rename_admin_only_audited_and_reflected_in_schedule`, `test_k24_stale_close_confirmation_rejected_after_ledger_change`, `test_k24_deleted_ledger_rows_excluded_from_close_and_prints`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k24_accounting.py' -v`; scenario `K24. 기간 결산·다시 열기 및 회계 인쇄` via `--only k24`; screenshots `walkthroughs/screenshots/k24_closed.png`, `walkthroughs/screenshots/k24_schedule.png`, `walkthroughs/screenshots/k24_accounts.png`.

### 3.8 k25-messaging — K25
- Package: verify against the Round 9 NULL-term rule, add the named tests and re-capture. Core list handoffs from 생일/모듬/행사 pages need new `LINKS` kinds; record that as a contract request rather than editing core pages. Keep MMS image, 삼재/수능 audiences and selection reuse listed as open.
- Saved outcome: `sms_outbox` rows with status `보관(미발송)`, source, callback, template and byte count. Nothing is sent.
- Correction path: 선택·본문 수정 before archive; template edit/delete (admin) keeps archived text.
- Named tests: existing lane tests plus `test_k25_stale_review_rejected_after_recipient_change`, `test_k25_cancelled_registrations_and_unconsented_members_excluded_from_audience`, `test_k25_upgraded_registration_expiry_follows_event_edit`.
- Acceptance: `python3 -m unittest discover -s prototype/tests -p 'test_lane_k25_messaging.py' -v`; scenario `K25 · 문자 수신자 검토 및 로컬 보관` via `--only k25`; screenshots `walkthroughs/screenshots/k25_review.png`, `walkthroughs/screenshots/k25_archived.png`.

## 4. Pilot rows targeted for VERIFIED this round

K17, K26, K11, K18, K21 (primary, 5 rows); K24 and K25 if their named tests and captures pass. FOUNDATION closes R9-4 for import replay and supports K04–K06.

## 5. Every lane, before handoff

1. Lane unit test file (command above) exit 0.
2. `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` exit 0.
3. `--only <prefix> --out walkthroughs/screenshots` exit 0; open the PNG and confirm it shows the saved fictional outcome.
4. `git diff --check` exit 0 and `git status --short` shows only lane paths.
5. Lane report with matrix proposal.

The driver then runs `bash prototype/run_tests.sh` and `bash walkthroughs/run.sh` on the merged tree.

## 6. Planner baseline (after contract edits)

Contract tree: unit/API exit 0 (229 tests + 4 evidence checks), walkthroughs exit 0 (11 scenarios). With the four patches: walkthroughs exit 0 (15 scenarios, clean-install 263 tests). Details in `STATE/CHECKLIST.md` under "Round 9 planner baseline".

## 7. Workflow map

Map IDs K01–K26 unchanged (append-only). Proposed appendix entries from the Round 8 lane docs (K18 lesson 04 00:30 `생전예수재` in 영가관리 → 양식지정; K25 lesson 03 예약전송 and 축원 휴대폰 fallback; K21 2.0 notice photos 4–9) remain proposals in `docs/lanes/*.md`; no new IDs this round.
