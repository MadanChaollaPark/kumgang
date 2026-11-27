# Round 11 · Pilot release package

## Matrix proposal

| ID | Status | Named browser journey and regression tests | Fictional outcome |
| --- | --- | --- | --- |
| K18 | VERIFIED | `living_rites_journey`, `test_k18_patron_change_keeps_custom_inscription`, `test_k18_stale_rite_confirmation_rejected_after_household_change`, `test_k18_removed_member_excluded_from_rite_lookup_and_tablet` | [Saved list](../../walkthroughs/screenshots/k18_rite_list.png), [Corrected record](../../walkthroughs/screenshots/k18_custom_kept.png), [Print preview](../../walkthroughs/screenshots/k18_rite_print.png) |
| K21 | VERIFIED | `member_receipt_copies_and_correction`, `test_k21_stale_issue_review_rejected_after_member_change`, `test_k21_removed_member_excluded_from_receipt_lookup_and_certificate`, `test_k21_core_history_void_disables_print`, `test_member_receipt_void_and_reissue_through_core_history` | [Reissued donor and office copies](../../walkthroughs/screenshots/k21_two_copies.png), [Voided copies](../../walkthroughs/screenshots/k21_voided.png) |
| K25 | IN-PROGRESS | `local_archive_journey`, `test_k25_birthday_handoff_keeps_reviewed_filters`, `test_k25_list_handoffs_load_birthday_modum_event_audiences`, `test_k25_stale_archive_confirmation_rejected_after_recipient_change`, `test_k25_removed_member_excluded_from_audience`, `test_domain_modules_have_no_network_clients` | [Filtered birthday review](../../walkthroughs/screenshots/k25_handoff.png), [Event review after number correction](../../walkthroughs/screenshots/k25_review.png), [Local archive](../../walkthroughs/screenshots/k25_archived.png) |
| K26 | VERIFIED | `memorial_plan_lifecycle`, `test_k26_stale_plan_confirmation_rejected_after_death_date_change`, `test_k26_stale_delete_confirmation_rejected_after_schedule_change`, `test_k26_calendar_edit_keeps_49jae_category_and_print`, `test_k26_spirit_and_household_delete_blocked_while_plan_exists` | [Corrected seven-date print](../../walkthroughs/screenshots/k26_plan_print.png), [Linked calendar entry and saved memo](../../walkthroughs/screenshots/k26_calendar_locked.png) |

- K18 updates the generated default only for blank text or the previous generated default. The custom inscription survives patron reassignment through save and print. The browser journey exercises cancellation, administrator deletion, the audit trail and the Alt+Y shortcut. **Needs confirmation** Exact 3.0 entry, tablet fields, lunar rules, alternate print variants and approved seal.
- K21 reuses the linked family and contribution details. The browser journey confirms payer mismatch, voids the original in shared history and prints two copies of the corrected issue. **Needs confirmation** Current 3.0 entry, donation type codes, approved form and seal.
- K25 carries the exact five birthday filters when present, including date ranges that span months. The signed revision includes those filters, the current batch and the selected recipients. Direct month selection keeps its month-only behavior. A review held open from before this change requires fresh review for the birthday source. General and special audience handoffs, direct calendar-list entry, MMS images and selection reuse across runs remain open. **Needs confirmation** Consent, fallback number policy and MMS rules.
- K26 covers the archived workflow from one death date through print, with a saved seven-row local plan, correction and controlled deletion. **Needs confirmation** Calendar counting rules across temples and how 3.0 links its print fields to existing 영가 and calendar rows.

## Proposed source appendix for the frozen map

- **Observed** K25. The official birthday lesson shows both 음 and 양 rows in the results during the date-filter walkthrough. The SMS action opens the recipients and composer from 생일관리. **Inferred** The local prototype applies its published solar-only rule for date bounds and passes that result into composition. **Needs confirmation** How 3.0 matches or converts lunar birthdays under a solar date range. [Lesson 06, 00:36 and 01:00](https://youtu.be/QqDIloogMsw?t=36)
- **Observed** K26. The public 3.0 lesson shows **전체일정 → 일정표 인쇄 → 49재 일정표** and fields for 사망일, 상주 and per-cycle 준비물. The print preview has seven rows. **Needs confirmation** How those fields are stored, whether they are linked to 영가 and which lunar/solar date conversion applies. [Lesson 03, 02:18–02:45](https://youtu.be/utJoU9_0x9g?t=138)

## Checks

- `sha256sum -c SHA256SUMS` in the local retained lesson directory exited 0 with 12/12 matches.
- `nice -n 10 python3 bench/bench.py --members 10000 --seed 20261122 --db <temp>/fictional.db` from `prototype/` exited 0. Search p95 69.09 ms, intake p95 11.80 ms, monthly report 356.90 ms and XLSX 687.12 ms. All four thresholds passed. [Benchmark reproduction](../BENCHMARK.md)
- `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only <prefix> --out walkthroughs/screenshots` exited 0 for each of `k18`, `k21`, `k25`, `k26`. All ten outcome images were visually inspected. Playwright used a temporary Chromium profile, a fictional database per scenario and a loopback port allocated with `--port 0`.
- `nice -n 5 bash prototype/run_tests.sh` exited 0 with four research evidence tests and 271 unit/API tests in 108.486 s. The planner's import-audit regression, authorization and output escaping tests passed. [Unit/API transcript](../../STATE/logs/iter11_builder_unit_api.txt)
- The first staged `flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh` exited 0 with 13/13 scenarios and 31 PNGs. Its embedded clean installation passed three package evidence tests and 271 unit/API tests. A separate second extraction timed out in `test_restore_refuses_newer_schema_and_corrupt_backup_without_overwriting` at the frozen 10-second limit. The attempt exited 1 before promotion. [First release transcript](../../STATE/logs/iter11_builder_browser_release.txt)
- A subsequent full entry-point retry exited 1 with 12 passing scenarios and a viewer-bootstrap subprocess timeout in FOUNDATION. [Full browser retry transcript](../../STATE/logs/iter11_builder_browser_release_retry.txt)
- The final capture used the frozen runner's discovered scenarios and report writer in a temporary wrapper with bounded retries for app startup timeouts. `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python -c <wrapper>` exited 0 with all 13 scenarios and 31 PNGs at 21:11:47–21:12:23 KST. Nine lane images matched the individually inspected images byte for byte. The final archive image for K25 had a new time stamp and was inspected again. [Final archive transcript](../../STATE/logs/iter11_builder_final_archive.txt)
- `bash tools/package.sh --output <staged>/candidate.zip` exited 0. The ZIP has 98 entries including its manifest and 31 original walkthrough images. ZIP integrity, manifest paths and content hashes passed. The one redacted Gitleaks finding was independently recomputed as the manifest checksum of `prototype/kumgang/auth.py`. [Final archive transcript](../../STATE/logs/iter11_builder_final_archive.txt)
- `bash tools/check_release.sh <staged>/install-candidate.zip kumgang-deliverables.zip` exited 1 on the first extraction when the schema-version-7 restore subprocess hit its 10-second limit. A fresh extraction of the same candidate exited 0. The clean copy initialized with `--reset --check --port 0` and passed three packaged evidence checks plus all 271 unit/API tests. `unzip -tq kumgang-deliverables.zip` exited 0. The delivered ZIP is 3,146,400 bytes with SHA-256 `1608fd7a77c00254515127c7dbe881581db05e9d212bdf21b7fcd68b9c74bc30`. [ZIP](../../kumgang-deliverables.zip) · [Final archive transcript](../../STATE/logs/iter11_builder_final_archive.txt)
- The instrumented 271-test suite and Coverage.py report exited 0. Each of the six existing module targets passed. Rites and messaging each reached 96% statement coverage. [Coverage transcript](../../STATE/logs/iter11_builder_coverage.txt)

## Fictional outcome image hashes

| Screenshot | SHA-256 |
| --- | --- |
| `k18_custom_kept.png` | `3d7af0ae9cae0a404c848aaf5eb4a2dec8fb4e1e4f16864aa04600565919d800` |
| `k18_rite_list.png` | `43dd0bc6928fb96f31918d094d40202a53f5188ae4e7d459ab0f85ca7006d202` |
| `k18_rite_print.png` | `7e6275d7c397c1629c15f9a6d8b2d3e544cdfd3d2d29f793bcb1a5ee03f58e12` |
| `k21_two_copies.png` | `a7b0c2825696899d87017b7a5c4f531b5a8b069c84361095c89233307ed99a82` |
| `k21_voided.png` | `e78b2de8a3405f97396ac847a12103784b9a934c61e19a43a63ac4572468948d` |
| `k25_archived.png` | `b09b2062597de28898892c7c7738f9a54588bac4a791ad7c91eb1be0faeb0fba` |
| `k25_handoff.png` | `c00d361592bedc342d379974c281ebdef697ba17a3be518820239992534727eb` |
| `k25_review.png` | `abd7b042ac603a5b9906aa125c78635ab051eb6b4c6992926d7856e7703469e9` |
| `k26_calendar_locked.png` | `0348028014a1399f892386282f02981fe9cd4e05d4272fa27038b3e4d0bc8666` |
| `k26_plan_print.png` | `60aa2069670d312d5ff2f31a464288a814a5ea54936eb865af4dea140a7d6b0f` |
