# iter09 build

## Lane foundation-import

# Round 9 FOUNDATION · Builder handoff

**PARTIAL.** All lane and full unit/API tests passed, and Chromium passed the fictional-data skip, replay and correction journey. Plan §3.1 also asks for a member spreadsheet round trip of rite leap months and event registration status. The frozen member workbook and schema carry lunar or solar birth parts. The separate rite and registration tables hold the other fields. Local SQLite backup and restore preserved those linked fields in the named round-trip test. Spreadsheet coverage of those entities remains open. No regression was found in the lane review.

## Changes

- `prototype/kumgang/transfer.py` records skipped and applied rows by file digest, row number and row hash. Same-file replay preserves later edits and shows the saved skip. A separately reviewed retry can apply a skipped family row while retaining prior household edits, the memorial sponsor and event participant links. Each changed household or family record receives an `import_change` entry linked to the transaction's `import.commit` audit. A failure on an audit-detail insert rolls back the records, matches, outcomes and audit.
- `prototype/tests/test_lane_foundation_import.py` adds the four requested named tests alongside the six replay, rollback, audit and label tests. The audit test checks all 600 change entries and the 500-entry summary limit.
- `walkthroughs/scenarios/foundation_import.py` verifies a confirmed skip, same-file replay and confirmation with no changes, and a corrected file that adds one fictional family member while preserving the existing 복위.
- `docs/lanes/foundation-import.md` documents browser and CLI corrections, local recovery, proposed appendix entries and the spreadsheet contract gap.
- `walkthroughs/screenshots/foundation_skip_replay.png` is the original fictional-data capture staged for the driver-owned commit.

## Acceptance runs

All times are 2026-11-26 KST.

| Command | Time | Exit | Actual outcome |
| --- | --- | --- | --- |
| `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_foundation-import.patch` | 11:35:27 | 0 | Applied cleanly to the assigned baseline. |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s prototype/tests -p 'test_lane_foundation_import.py' -v` | 11:39:19–11:39:22 | 0 | 10 passed. The initial 11:37:42 run also passed 10 tests. |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` | 11:39:40–11:40:33 | 0 | 239 unit/API tests and 4 evidence checks passed, including the import/export authorization checks. The worktree lacks ignored research frames. A disposable checkout copy linked to the original frames read-only for this command. The initial 11:38:15 scratch run also exited 0. |
| `PYTHONDONTWRITEBYTECODE=1 TMPDIR="$foundation_browser_tmp" flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only foundation --out walkthroughs/screenshots` | 11:39:19–11:41:06 | 0 | One pass, zero failures or skips. The initial 11:37:42 run also passed. Each run used a fresh temporary directory, Chromium profile, fictional SQLite file and ephemeral loopback port. The runner stopped its server and removed its temporary paths. |
| `sha256sum -c SHA256SUMS` in the retained lesson directory | 11:37:42 | 0 | All 12 reference still hashes matched. |
| `sha256sum walkthroughs/screenshots/foundation_skip_replay.png` | 11:41:06 | 0 | `ae024fa6b0577512bce046a60e2b5baf6a364c11d544eaa052fb36914f8e0ab6`. |
| `git add -- walkthroughs/screenshots/foundation_skip_replay.png`, `git diff --check HEAD`, and `git status --short` | 11:41:17 | 0 each | The diff passed whitespace validation and the five assigned paths are the only changes. |

The 1440×1000 PNG was visually inspected. Its review table identifies fictional household 가상연꽃, with row 2 shown as 변경 없음 and row 3 shown as 건너뛰기 with 이전에 건너뛴 가족. The summary shows one unchanged and one skipped. The browser continued through no-change confirmation and corrected-file reconciliation, then checked the new family member and the original sponsor. [foundation_skip_replay.png](walkthroughs/screenshots/foundation_skip_replay.png)

## Named coverage and review

- `test_foundation_round_trip_preserves_lunar_dates_and_status` downloads CSV and XLSX through the authorized member export and imports each through HTTP into a fresh empty database. Both retain the lunar marker, exact birth year/month/day and household attribution. The SQLite backup-to-restore portion retains the linked lunar leap-month rite, exact rite date, both 접수 and 취소 registrations, the memorial sponsor and the participant link.
- `test_foundation_restore_checks_schema_before_replacing_data` exercises newer-schema and missing-column snapshots. Each is rejected with the corresponding compatibility error before destination bytes or recovery side files change.
- `test_foundation_stale_import_confirmation_rejected_after_file_or_row_change` reviews a retry after a saved skip. An equivalent file with changed bytes and a later change to the reviewed family candidate each produce HTTP 409 with unchanged database bytes. A fresh review succeeds.
- `test_foundation_export_excludes_removed_members` removes a real fictional fixture through the household UI endpoint and confirms its absence from both active export formats while the other member remains.
- The diff review covered the authorized HTTP and CLI entry points, signed review revalidation under the write lock, matching and replay after later edits, count reconciliation, audit linkage and rollback, bound SQL values, and escaped review output. Only original fictional data appears in the tracked capture and tests. Vendor originals, live data and local backups stayed out of Git and packages.

## Matrix handoff

K01 and K04–K06 remain IN-PROGRESS. The scenario and tests cover the import subworkflow. The K01 vendor migration and local lifecycle gaps, K04 address and archive gaps, K05 family-entry and in-browser same-file retry gaps, and K06 direct memorial transfer and correction gaps remain open. The two read-only vendor research sources and the local lesson frames support only the observations cited in the lane document. No authorized 3.0 sample import or backup format was established.

The driver proposal is `/workspace/kumgang/STATE/logs/iter09_foundation-import_matrix.json`. Workflow IDs, frozen contracts and the parity matrix were left to the driver, along with commits and integrated verification.


## Lane k26-49jae

# Round 9 K26 · PASS

Proposed **K26 VERIFIED** for the archived date-to-schedule-and-print workflow. The lane passes the named API tests and the complete Chromium scenario. The driver owns the merged verification and round commit.

## Changes and review

- `prototype/kumgang/domains/jae49.py` calculates and stores seven solar dates from one linked 별세일. Correction keeps the same plan and calendar identifiers and preserves time and memo. Confirmed deletion removes only the linked plan and calendar rows and preserves the 영가 record. Audit failure rolls back the plan, seven rows and linked date together.
- Save and delete use the shared signed-review mechanism. The token binds the action, session, reviewed date, 영가, saved plan revision and linked schedule rows. POST checks it inside the shared write transaction. A stale or tampered confirmation returns 409 and leaves business data and audit records intact. Direct requests respect the frozen role policy, and print HTML escapes the 영가 name and disables printing for inconsistent plans.
- `prototype/tests/test_lane_k26_49jae.py` includes `test_k26_stale_plan_confirmation_rejected_after_death_date_change`, `test_k26_spirit_and_household_delete_blocked_while_plan_exists`, and `test_k26_stale_delete_confirmation_rejected_after_schedule_change`. It also checks replay, validation, access, audit rollback and the linked calendar result. K26 has no member export, certificate lookup, import or restore entry point.
- `walkthroughs/scenarios/k26_49jae.py` runs `memorial_plan_lifecycle`. It saves a fictional plan, checks all seven calendar entries, rejects an earlier review after a death-date edit in a second tab, corrects the plan while keeping the calendar identifiers, exercises both parent deletion guards, invokes print, and confirms deletion after testing cancellation.
- `docs/lanes/k26-49jae.md` documents operator steps and proposed appendix evidence. **Observed** the 2004 guide describes date-driven 49재 print, and lesson 03 at 02:18–02:45 shows the 3.0 calendar print path and a seven-row example. **Inferred** the prototype counts the solar death date as day one, as in that example. [2004 guide](https://web.archive.org/web/20040923114456id_/http://twotwocom.co.kr:80/program01_01.htm) · [Lesson 03](https://youtu.be/utJoU9_0x9g?t=138)

## Verification on 2026-11-26 KST

| Time | Command | Outcome |
| --- | --- | --- |
| 11:35:32 | `git apply --check /workspace/vendor-hunt/screenshot-fix/retries/iter08_k26-49jae.patch` and `git apply /workspace/vendor-hunt/screenshot-fix/retries/iter08_k26-49jae.patch` | Both exit 0. |
| 11:39:05–11:39:08 | `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s prototype/tests -p 'test_lane_k26_49jae.py' -v` | Exit 1. The stale-review test omitted 영가명 from the full core edit form. Corrected the fixture and reran. |
| 11:39:40–11:39:42 and 11:42:24–11:42:27 | `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s prototype/tests -p 'test_lane_k26_49jae.py' -v` | Exit 0 on both runs. All 12 tests passed. |
| 11:40:24–11:41:26 | `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` | Exit 0. All 241 unit/API tests and four evidence checks passed. A disposable copy of the lane used a read-only link to `/workspace/kumgang/work/frames` because the worktree lacks those frames. |
| 11:39:40–11:41:58 | `PYTHONDONTWRITEBYTECODE=1 TMPDIR="$k26_tmp" flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only k26 --out walkthroughs/screenshots` | Exit 1 after waiting for the lock. Playwright rejected creation of a page in the runner’s single-page context. Opened the editor as a popup from the existing page for the rerun. |
| 11:42:16–11:42:58 | Same `--only k26 --out walkthroughs/screenshots` command with a fresh `mktemp -d` path | Exit 0. `K26. 49재 일정 확정·정정·인쇄·삭제` passed. Chromium used a temporary profile and the runner used a temporary fictional database at an ephemeral loopback port. The runner stopped its server and cleaned its temporary files. |
| 11:43:44 | `git diff --check`, `git diff --cached --check`, `git diff HEAD --check`, and assigned-path and temporary-file checks | Exit 0. The diff contains exactly the five assigned paths. The first attempt at the path check used the wrong JSON key. The corrected check used `assignments`. |

The Nov 26 driver contract smoke passed 229 unit/API tests and 11 browser scenarios. It predates reapplication of the four omitted lanes, including K26. The 11:42:58 KST lane run supplies the K26 evidence for this proposal. [Driver unit/API log](iter09_contract_smoke_post_fix_unit_api_tests.txt) · [Driver browser log](iter09_contract_smoke_post_fix_walkthrough_tests.txt)

Visually verified `walkthroughs/screenshots/k26_plan_print.png`. The original application print preview shows fictional 가상달빛솔, corrected 별세일 `2028-02-23`, and all seven dates from 초재 `2028-02-29` through 칠칠재 `2028-04-11`. The 1440 × 1000 PNG is 87,888 bytes and SHA-256 is `35f22a400e463d3c0690d80583e4d93ecd1c7ecb371ac9b201ed7da6497ed24e`.

## Open items and handoff

- **Needs confirmation** Vendor linkage from a saved 영가, lunar and leap-month rules, temple-specific overrides, and whether 상주 and 준비물 persist in 3.0. The shared calendar editor can change or remove linked rows. K26 detects the inconsistency, blocks printing and repairs the dates after review. The lane guide records the proposed shared editor change.
- The worktree PNG is staged with `git add -- walkthroughs/screenshots/k26_plan_print.png` (exit 0). The driver checks that the lane HEAD still equals the round base, so the driver will commit the screenshot with the integrated patch. The frozen contracts, shared map, and matrix remain driver-owned. The structured K26 proposal is in `iter09_k26-49jae_matrix.json`.



## Bounded fix pass

# Round 9 bounded fix

The reported unit/API failure is fixed. `test_package_rejects_pass_count_below_scenario_count` reproduced the driver's error against the previous 11-scenario report and the integrated 13-scenario tree. The screenshot inventory differed as well, so the package command returned the inventory error before reaching the scenario-count check. The driver walkthrough had already passed with a fresh report.

The only source edit in this pass is [tools/package.sh](../../tools/package.sh). It checks the discovered scenario count before comparing screenshot inventories. Release still requires a passing report, valid PNGs with matching hashes, and exact inventory agreement with the report and discovered scenarios. The existing regression test and its assertions are intact.

## Commands and actual results

All times are 2026-11-27 KST. The stale reproduction and browser runs used a disposable copy of the integrated tree in this workspace. Chromium used a temporary profile, independently seeded fictional SQLite data and an ephemeral loopback port under the required lock.

| Command | Time | Exit | Result |
| --- | --- | --- | --- |
| `PYTHONPATH=prototype/tests PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_contracts.DiscoveryContractTests.test_package_rejects_pass_count_below_scenario_count` | 00:29:53 and 00:30:09 | 1, then 0 | Reproduced the driver's inventory diagnostic. The same stale fixture passed after the fix. [Focused test log](iter09_fix_stale_report_test.txt) |
| `bash tools/package.sh --output invalid-evidence.zip` with two temporary report variants | 00:39 | 1 each | The stale count returned the scenario-count error. With the correct count and stale inventory, the inventory error still applied. Both commands refused to create an archive. [Negative checks](iter09_fix_release_gate_cases.txt) |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` | 00:30:25–00:39:52 | 0 | 251 unit/API tests and four research evidence checks passed. [Unit/API log](iter09_fix_unit_api_tests.txt) |
| `PYTHONDONTWRITEBYTECODE=1 TMPDIR="$round9_profile" flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh` | 00:30:25–00:39:25 | 1 | Twelve scenarios passed. K21 timed out clicking 인쇄 after an eight-minute gap between log entries. [First browser run](iter09_fix_walkthrough_tests.txt) |
| Same locked walkthrough command with a fresh `mktemp -d` profile directory | 00:39:56–00:41:34 | 0 | All 13 scenarios passed, with zero failures or skips. Package creation and clean-install checks passed, including 251 unit/API tests and three release evidence checks. [Browser retry and clean-install log](iter09_fix_walkthrough_retry_tests.txt) |
| `bash -n tools/package.sh`, `git diff --check`, and `sha256sum -c SHA256SUMS` in the retained lesson directory | During this pass | 0 each | Shell syntax and whitespace checks passed. All 12 retained lesson hashes matched. |

The temporary test archive contained 92 files plus its manifest, including 26 original fictional-data screenshots. Its inventory excluded vendor media, research directories and databases. The runner stopped its servers, and a process and path check confirmed cleanup before removal of the scratch copy, profiles and test archive. The fix report, test logs and three inspected captures are in the Git-ignored `STATE/logs/` directory.

## Workflow evidence

- **K26, existing VERIFIED scope.** `memorial_plan_lifecycle` (`K26. 49재 일정 확정·정정·인쇄·삭제`) passed. It saved and corrected all seven linked calendar entries, rejected a stale review, exercised the print action and removed the plan after confirmation. The app capture shows 가상달빛솔, corrected 별세일 `2028-02-23` and all seven dates through `2028-04-11`. SHA-256 `60aa2069670d312d5ff2f31a464288a814a5ea54936eb865af4dea140a7d6b0f`. [49재 schedule](iter09_fix_evidence/k26_plan_print.png)
- **FOUNDATION import subworkflow.** `skip_replay` (`FOUNDATION. 가족 가져오기 건너뛰기·재검토·정정`) passed. The capture shows the persisted skip and unchanged household row for 가상연꽃. The scenario then applied a corrected family row and confirmed that the existing 복위 link survived. SHA-256 `a105aec8e3d2b4721ca50518dfb6768089a4b3145319fad67d6772b9a4579f40`. [Import replay](iter09_fix_evidence/foundation_skip_replay.png)
- **K21 retry.** `K21. 가족 개인 영수증 발급·취소·재발급과 두 부 인쇄` passed on the full retry. The capture shows the issued 125,000원 receipt for fictional 가상봄나리, with the same serial in the 기부자용 and 보관용 copies. SHA-256 `a7b0c2825696899d87017b7a5c4f531b5a8b069c84361095c89233307ed99a82`. [Two-copy receipt](iter09_fix_evidence/k21_two_copies.png)

## Remaining gaps and scope decisions

- The bounded pass addresses the release gate failure. K11 and K17 remain open in the integrated tree. The K18 saved-list capture, K21 voided capture, K24 account maintenance and K25 handoffs remain open plan items.
- Foundation spreadsheet round trips cover lunar birth fields. Linked rite leap months and registration status are covered through local SQLite backup and restore. Spreadsheet coverage for those fields and actual vendor-format compatibility remain open, along with the broader K01 and K04–K06 workflows.
- **Needs confirmation.** K26's existing verification covers the archived date-to-schedule-and-print workflow. The 3.0 linkage, lunar and leap-month rules, 상주 and 준비물 persistence, and shared calendar handling are open. The evidence proposals remain in the lane notes with the frozen workflow IDs. [K26 lane notes](../../docs/lanes/k26-49jae.md) · [Foundation lane notes](../../docs/lanes/foundation-import.md)
