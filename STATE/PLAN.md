# STATE/PLAN.md — Round 10 (next-run round 3), contract-first

Written 2026-11-27 KST by the planner (retry after the first plan attempt was cut off by a connection reset; its uncommitted contract edits were kept and finished here). Lanes: `STATE/logs/iter10_lanes.json` (8 lanes, disjoint paths). Target round: 105 minutes; each package is sized for 45 minutes.

Inputs: `STATE/REVIEW.md` (iter09 FAIL, tests PASS, regressions FOUND, row gate withheld K26), `STATE/logs/iter09_review_sol.log`, `STATE/BUILD_REPORT.md`, `LOOP_LOG.md` (iter09: five lanes flagged on frozen packaging tests; VERIFIED=0 IN-PROGRESS=24 TODO=2), owner close-out focus 2026-11-26, saved patches in `/workspace/vendor-hunt/screenshot-fix/retries/` and `STATE/logs/iter09_*.patch`. Map K01–K26 and evidence are unchanged; new findings go to `docs/lanes/<lane>.md` as proposed appendix entries.

Goal: close 7 pilot rows to VERIFIED: K11, K17, K18, K21, K24, K25, K26. FOUNDATION carries the remaining shared Must-fix work.

## 1. Must-fix carried from iter09 (regressions first)

| # | Finding | Resolution | Evidence |
|---|---|---|---|
| M1 | REGRESSION: calendar editor dropped the `49재` category (print 422) and calendar delete left a 6-ceremony plan | FIXED in contract. `save_schedule` keeps plan-owned date/category/title, `delete_schedule` refuses linked rows, editor shows them read-only and links to the 49재 screen | `test_49jae_reconfirms_after_core_spirit_edit_or_schedule_removal`, `test_k26_stale_delete_confirmation_rejected_after_schedule_change`; lane k26 adds `test_k26_calendar_edit_keeps_49jae_category_and_print` and the UI capture |
| M2 | Round 8 term copies kept after a pre-upgrade event move | FIXED in contract (one-time cleanup marker) | `test_round8_backfill_cleared_after_prior_event_move_and_later_explicit_terms_kept` |
| M3 | Import detail rows beyond the 500-row summary not protected | FIXED in contract (`changes_sha256` checked by `verify_audit_chain`) | `test_import_detail_rows_beyond_summary_are_tamper_evident`; lane foundation-import adds the end-to-end test through `commit_import` |
| M4 | K11/K17 placeholders; K18 list, K21 voided and K24 accounts captures missing; K25 list handoffs missing; CSV/XLSX round trip done through SQLite backup only | Lanes 3.1–3.8. K25 entry links added to the contract (`LINKS` birthday_list / modum_group / event) | per lane below |
| M5 | iter09 lanes failed frozen packaging tests on stale RUN-block hashes | FIXED in contract (`sync_run_hashes` in `test_contracts.py`, `test_round6.py`) | `test_package_rejects_pass_count_below_scenario_count`, `test_package_requires_all_linked_screenshots` |

Withheld last round: K26 (only the shared calendar regression, M1). Re-claim it in lane k26-49jae.

## 2. Frozen contracts (do not edit in lanes)

Exactly the `frozen_contracts` list in `STATE/logs/iter10_lanes.json`: schema and migrations (`db.py`, `maintenance.py`, `seed.py`), auth/roles/audit (`auth.py`), routing, menus, shell and entry links (`web.py`, `services.py`, `domains/__init__.py`, `static/`, `run.py`), print interface (`page.print_document`), tests and walkthrough discovery (`run_tests.sh`, `test_contracts.py`, `test_round*.py`, `test_web.py`, `test_services.py`, `check_evidence.py`, `run.sh`, `run_walkthroughs.py`, `REPORT.md`, `output.log`), the 18 A–G screenshot files by exact path, `tools/`, `PARITY_MATRIX.md` and the release docs. Round 10 changes are listed in `docs/CONTRACTS.md` § Round 10.

Planner baseline (after the contract edits): `nice -n 5 bash prototype/run_tests.sh` and `flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh`; results recorded in `STATE/CHECKLIST.md` § Round 10 planner baseline.

## 3. Lanes

Common rules for every lane:
- Edit only your `paths`. Fictional data only. No network clients; K25 writes only the local outbox.
- Every confirm step signs the reviewed revision; a changed record after review must return 409 and write nothing (named stale-confirmation test).
- Lookups, exports and certificates exclude removed/inactive members (named exclusion test) where the workflow has them.
- Capture with `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only <prefix> --out walkthroughs/screenshots`, open each PNG and confirm it shows the saved outcome, then commit your PNGs. Flat file names only.
- Before handoff run: `cd prototype && PYTHONPATH=.:tests python3 -m unittest -v test_lane_<file>` and `test_contracts`, then the full `nice -n 5 bash prototype/run_tests.sh` (exit 0). Report commands, exit codes and PNG SHA-256 in `docs/lanes/<lane>.md` with the matrix proposal (ID, status, test, screenshot, open items). Do not edit PARITY_MATRIX.md.

### 3.1 k11-sinsu — K11 신수보기
- Package: `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_k11-sinsu.patch` (clean on this baseline). If it cannot pass inside lane paths, restore the lane paths and apply `STATE/logs/iter09_k11-sinsu.patch` (newer, also clean).
- Saved outcome: a `sinsu_reading` row for a fictional member with prefilled birth data, zodiac, age and 삼재 years; printable reading.
- Correction path: edit regenerates the reading; admin-only audited delete.
- Named tests: `test_sinsu_prefills_stored_birth_data_and_asks_only_missing`, `test_sinsu_edit_regenerates_and_delete_is_admin_only_and_audited`, `test_k11_stale_reading_confirmation_rejected_after_member_birth_change`, `test_k11_member_lookup_excludes_removed_members` (add the last two if missing).
- Scenario `K11. 신수보기 저장·정정·인쇄·삭제` (`--only k11`). Screenshot `walkthroughs/screenshots/k11_reading.png`.

### 3.2 k17-term — K17 기간 연장·미수 정정
- Package: `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_k17-term.patch` (clean).
- Saved outcome: linked renewal registration starting the day after the prior expiry with new dues and the transferred lamp slot; arrears 수정/0원/취소 history with reasons; ledger unchanged.
- Correction path: arrears edit, zero and cancel with reason; cancel refused when payments exist.
- Named tests: patch tests (`test_extend_term_from_prior_expiry_creates_new_dues`, `test_arrears_edit_zero_and_cancel_are_audited_and_keep_ledger`, `test_stale_browser_adjustment_rechecks_payment_and_history`, `test_term_writes_roll_back_when_audit_fails`) plus new `test_k17_stale_extension_review_rejected_after_registration_change` and `test_k17_cancelled_registration_excluded_from_renewal_and_expiry`. Original registrations must keep NULL terms (Round 9/10 term contract).
- Scenario `K17. 동참금 기간 연장과 미수 수정·0원·취소` (`--only k17`). Screenshots `walkthroughs/screenshots/k17_extended.png`, `walkthroughs/screenshots/k17_adjusted.png`.

### 3.3 k26-49jae — K26 49재 일정 (re-claim)
- Package: the saved patch is already on main; confirm, do not re-apply. Verify the plan against the new calendar lock.
- Saved outcome: memorial plan with 7 linked schedule rows (category `49재`) and printable 49재 일정표.
- Correction path: re-plan from the 49재 screen after a death-date change; calendar edits limited to 시간/메모; deletion only from the 49재 screen with a reviewed revision.
- Named tests: `test_k26_stale_plan_confirmation_rejected_after_death_date_change`, `test_k26_stale_delete_confirmation_rejected_after_schedule_change`, new `test_k26_calendar_edit_keeps_49jae_category_and_print`.
- Scenario `K26. 49재 일정 확정·정정·인쇄·삭제` (function `memorial_plan_lifecycle`, `--only k26`): add a step that opens a linked row in 일정관리, saves a memo, sees the lock notice and the print page still lists 7 dates. Screenshots `walkthroughs/screenshots/k26_plan_print.png`, `walkthroughs/screenshots/k26_calendar_locked.png`.

### 3.4 foundation-import — FOUNDATION (shared Must-fix)
- Package: saved patch already on main. Add an end-to-end audit tamper test and a real file round trip.
- Saved outcome: committed import with full detail rows bound to the protected audit entry; CSV and XLSX exports re-imported with no changes.
- Correction path: dry run → reviewed confirmation → commit; stale confirmation rejected; failed commit rolls back all rows.
- Named tests: `test_foundation_import_audit_detects_deleted_detail_row_beyond_summary` (600 rows via `commit_import`, delete row 550, `verify_audit_chain` returns the audit id), `test_foundation_csv_xlsx_round_trip_preserves_lunar_leap_and_status` (linked rite leap-month lunar dates and registration status, CSV and XLSX), `test_foundation_restore_checks_schema_before_replacing_data`, `test_foundation_stale_import_confirmation_rejected_after_file_or_row_change`, `test_foundation_export_excludes_removed_members`. Keep `change_count`/`changes_sha256` in the audit detail.
- Scenarios `FOUNDATION. 가족 가져오기 건너뛰기·재검토·정정` plus a new round-trip scenario (`--only foundation`). Screenshots `walkthroughs/screenshots/foundation_skip_replay.png`, `walkthroughs/screenshots/foundation_roundtrip.png`.

### 3.5 k18-rites — K18 생전예수재·생전위패
- Saved outcome: rite registration listed in the saved list with corrected fields and printable preview.
- Correction path: edit and audited delete from the list.
- Named tests: existing lane tests plus `test_k18_stale_rite_confirmation_rejected_after_household_change`, `test_k18_removed_member_excluded_from_rite_lookup_and_tablet` (add if missing). Alt Y is wired in the shared script since Round 9; assert the menu entry in the scenario.
- Scenario `K18. 생전예수재·생전위패 접수·정정·인쇄` (function `living_rites_journey`, `--only k18`). Screenshots `walkthroughs/screenshots/k18_rite_list.png`, `walkthroughs/screenshots/k18_rite_print.png`.

### 3.6 k21-member-receipt — K21 개인 기부금영수증
- Saved outcome: two-copy member receipt reissued after correction; voided receipt preview with print disabled.
- Correction path: void and reissue; core history uses the same void state.
- Named tests: `test_k21_stale_issue_review_rejected_after_member_change`, `test_k21_removed_member_excluded_from_receipt_lookup_and_certificate`, `test_k21_core_history_void_disables_print`, `test_member_receipt_void_and_reissue_through_core_history`.
- Scenario `K21. 가족 개인 영수증 발급·취소·재발급과 두 부 인쇄` (function `member_receipt_copies_and_correction`, `--only k21`). Screenshots `walkthroughs/screenshots/k21_two_copies.png`, `walkthroughs/screenshots/k21_voided.png`.

### 3.7 k24-accounting — K24 결산·계표·계정과목
- Package: replace the 계정과목관리 placeholders at the end of `domains/accounting.py` (routes and roles are frozen: GET all roles, POST 관리자, audit action `accounting.account`, notice `account-renamed`).
- Saved outcome: saved month/year close totals, printed 계표, renamed account visible in the schedule.
- Correction path: admin reopen with reason and reclose; account rename audited.
- Named tests: `test_month_close_requires_daily_closes_and_saves_totals`, `test_reopen_requires_reason_admin_and_reclose_updates`, `test_k24_account_rename_admin_only_audited_and_reflected_in_schedule`, `test_k24_stale_close_confirmation_rejected_after_ledger_change`, `test_k24_deleted_ledger_rows_excluded_from_close_and_prints`. Accounts used to post event payments stay reserved.
- Scenario `K24. 기간 결산·다시 열기 및 회계 인쇄` (`--only k24`). Screenshots `walkthroughs/screenshots/k24_closed.png`, `walkthroughs/screenshots/k24_schedule.png`, `walkthroughs/screenshots/k24_accounts.png`.

### 3.8 k25-messaging — K25 문자 준비 (local outbox only)
- Package: make the Round 10 core links load the reviewed audience without retyping: `/messages?source=birthday&month=M` (생일관리), `source=modum&modum=ID` (모듬관리), `source=event&event=ID` (행사설정 row "행사 문자 준비").
- Saved outcome: reviewed recipient list archived to the local outbox as 보관(미발송); nothing is sent.
- Correction path: exclude recipients and re-review; stale archive confirmation rejected.
- Named tests: `test_k25_list_handoffs_load_birthday_modum_event_audiences`, `test_k25_stale_archive_confirmation_rejected_after_recipient_change`, `test_k25_removed_member_excluded_from_audience`, `test_domain_modules_have_no_network_clients` (contract).
- Scenario `K25 · 문자 수신자 검토 및 로컬 보관` (function `local_archive_journey`, `--only k25`) starting from 행사설정. Screenshots `walkthroughs/screenshots/k25_handoff.png`, `walkthroughs/screenshots/k25_review.png`, `walkthroughs/screenshots/k25_archived.png`.

## 4. Driver after integration
Run `nice -n 5 bash prototype/run_tests.sh` and `bash walkthroughs/run.sh`; both must exit 0 with the RUN-block pass count equal to the discovered scenario count. Matrix updates come from the lane proposals only after those runs.
