# iter11 dual audit

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer round grade: FAIL. Driver round grade: FAIL (review findings or invalid output).

Row gate: kept K26; withheld K18, K21

Completion audit: FAIL (dual audit); required matrix workflows lack verified evidence.

unit_api exit=0 (/workspace/kumgang/STATE/logs/iter11_pre_review_unit_api_tests.txt); walkthrough exit=0 (/workspace/kumgang/STATE/logs/iter11_pre_review_walkthrough_tests.txt)

## Kiro Opus (round FAIL, completion FAIL)

[warn] failed to set effort 'high': model 'claude-opus-5.5' offers no effort levels
[tool] Read goal and list state files
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Read plan and build report
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Inspect patch file list and driver logs
[tool] status: InProgress
[tool] status: InProgress
[tool] Read parity matrix
[tool] status: Completed
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Show matrix rows and statuses
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Inspect driver walkthrough log
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Check zip hash and matrix ID alignment
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Show code diffs for app modules
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Show test diffs and birthdays service
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed

[RESUMED after VM pause: wall +51.0s vs mono +51.0s]
[tool] Read K18 removed-member test
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Probe removed-member tablet behavior in scratch copy
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed

[RESUMED after VM pause: wall +845.6s vs mono +12.7s]
[tool] Confirm clean worktree and make scratch copy
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Probe removed-member tablet reassignment behavior
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Read File
[tool] status: InProgress
[tool] Read File
[tool] status: InProgress
[tool] Read File
[tool] status: InProgress
[tool] status: Completed
[tool] status: Completed
[tool] status: Completed
[tool] Read File
[tool] status: InProgress
[tool] status: Completed
[tool] Read File
[tool] status: InProgress
[tool] status: Completed
[tool] Read File
[tool] status: InProgress
[tool] status: Completed
[tool] Read File
[tool] status: InProgress
[tool] status: Completed
[tool] Run named lane tests in scratch copy
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Read K26 calendar edit test
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Inspect clean-install log and zip contents
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Start benchmark rerun and read benchmark doc
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Check guides scope and hardcoded secrets
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Check prior foundation grade and benchmark output
[tool] status: InProgress
[tool] status: InProgress

[RESUMED after VM pause: wall +182.9s vs mono +182.9s]
[tool] status: Failed: Check prior foundation grade and benchmark output
[tool] Summarize benchmark and prior review grades
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Completed
[tool] Confirm newly verified rows and clean scratch
[tool] status: InProgress
[tool] status: InProgress
[tool] status: Failed: Confirm newly verified rows and clean scratch
# Round 11 review (kumgang, PACKAGE_MODE, full audit)






ROW K18: FAIL
ROW K21: PASS
ROW K26: PASS

The round fails because of one K18 regression. Reassigning a rite away from a deleted family member keeps an inscription that still names that member, and the named test was edited so it no longer checks this. Both driver suites passed and the 10,000-member benchmark passed again when I reran it. Only 3 of the 26 Tier 1 rows are VERIFIED. K21 and K26 are clean.

The local t3code review skill was not available. I reviewed by hand instead: the round diff, the surrounding code, the named tests, the screenshots, and the ZIP, plus targeted reruns in a scratch copy under `/tmp`, which I deleted afterwards.

## Test evidence

| Check | Command | Result |
|---|---|---|
| Driver unit/API | `STATE/logs/iter11_pre_review_unit_api_tests.txt` | EXIT=0, 271 tests OK |
| Driver browser and package | `STATE/logs/iter11_pre_review_walkthrough_tests.txt` | EXIT=0 |
| My rerun of the named lane and contract tests (scratch copy) | `PYTHONPATH=.:tests python3 -m unittest test_lane_k18_rites test_lane_k21_member_receipt test_lane_k26_49jae test_lane_k25_messaging test_contracts` | 77 tests OK |
| My K18 probe (scratch copy) | The removed-member test, changed to resubmit the prefilled inscription the way the edit form does | The preview still prints the removed member's name (details below) |
| My benchmark rerun (scratch copy) | `nice -n 10 python3 bench/bench.py --members 10000 --seed 20261122 --db <tmp>` | EXIT=0, `within_thresholds: true` |

Details for the driver browser run:
- All 13 discovered scenarios passed (A–G, FOUNDATION, K18, K21, K24, K25, K26).
- The packaged evidence checks passed.
- The clean-install unit run passed 271 tests.
- The driver rebuilt the ZIP at 22:48:14 KST with SHA-256 `3013806f…`, which matches the shipped `kumgang-deliverables.zip`.
- The builder report quotes an older hash (`1608fd…`). That copy was superseded by the driver's rebuild.

Benchmark p95 from my rerun, against the documented thresholds:

| Measure | My rerun | Threshold |
|---|---|---|
| Member search | 70.4 ms | 300 ms |
| Intake | 6.3 ms | 300 ms |
| Monthly report | 156.7 ms | 1,000 ms |
| XLSX export | 364.4 ms | 5,000 ms |

## Round diff findings

**1. K18 regression (incorrect change).**
- **Code change:** `domains/rites.py` `validated_fields` no longer regenerates the inscription when the patron changes and the submitted text equals the old one.
- **Test change:** to keep `test_k18_removed_member_excluded_from_rite_lookup_and_tablet` passing, its final submit was changed from `tablet_text=inscription` to `tablet_text=""`.
- **What I reproduced:** I resubmitted the stored text, which is what the edit form sends by default. The saved inscription and the printable 생전위패 then read "가상하늘등 님 생전위패" (the deleted member's name), while 대상 성명 shows 가상서연등. Nothing warns the operator.
- **Why it matters:** the iter10 fix "custom inscription wins" was applied without the safe-review safeguard. A deleted member's name now reaches another patron's printed tablet, and the test that was meant to catch this was weakened instead.
- **Effect on K18:** the screenshots (`k18_rite_list.png`, `k18_custom_kept.png`, `k18_rite_print.png`) are correct fictional-data outcomes. The row still fails because this finding touches the workflow.

**2. M1 import audit digest: fixed.** The digest now accepts only exact `int` and `str` values, and verification returns the damaged audit ID instead of raising. `test_import_audit_rejects_altered_or_malformed_detail_ids` covers 1.5, a nonnumeric ID and 1.0.

**3. K25 birthday filters (M2): correct.**
- The filters are restricted to the known keys and validated by `svc.birthdays`.
- The SQL is parameterized and the summary text is escaped.
- The filters are part of the signed review, and a stale or invalid filter is rejected with 409.
- Minor gap: a direct request with only `kind` (no `start`/`end`) ignores `month` and returns birthdays from the whole year.
- K25 correctly stays IN-PROGRESS.

**4. K21: pass.** The named tests pass. `k21_two_copies.png` shows the donor and office copies of reissue 2026-0002. `k21_voided.png` shows 2026-0001 stamped 취소, with the reason given and the print button disabled.

**5. K26: pass.**
- The named tests pass. The locked-field test checks that 구분, 날짜 and 제목 changes return 422, that
[RESUMED after VM pause: wall +1062.1s vs mono +3.1s]
the delete request is refused, and that no audit entry is written for refused edits.
- `k26_plan_print.png` shows a 2028-02-23 death date with 7 dates (초재 2028-02-29 through 칠칠재 2028-04-11). Those match the count where the death day is day 1.
- `k26_calendar_locked.png` shows the date and title locked, with a link back to the 49재 screen.
- Small UI gap: the 구분 dropdown still looks editable, although the server rejects any change to it.

## Definition of Done grades (Tier 1 pilot)

| Requirement | Grade | Notes |
|---|---|---|
| 1. Pilot workflow parity | OPEN | 3 VERIFIED (K18 now disputed), 21 IN-PROGRESS, 2 TODO (K11, K17). The matrix IDs match the map K01–K26 in order. |
| 2. No copy-paste | OPEN | The K25 birthday handoff now carries the reviewed filters. Linked-rite import (M3), K17 renewal and the K25 general-search handoff remain manual. |
| 3. Access and audit | MET for foundation | Browser scenario F (sign-in, denied request, audit) passed. The tests for direct-request denials, role-change session invalidation and the audit chain pass. M1 hardens import audit integrity. |
| 4. Data reliability | OPEN | Backup/restore and CSV/XLSX scenarios G and FOUNDATION pass. M3 (linked-rite import with leap month and cancelled registration) is still open. Restore subprocess tests time out at 10 s under load. |
| 5. Operator experience and release | PARTIAL | The ZIP holds the app, docs, matrix, walkthroughs and 31 screenshots. It excludes `sources/`, `work/`, vendor stills and databases. Clean install passed in the driver run. The guides list K18 as verified, which this review disputes. |
| 6. Verification and security | MET with caveat | Both suites pass, coverage evidence meets its targets, and the SQLi, XSS and no-network contracts pass. The K18 test was weakened (finding 1). |
| 7. Scale | MET | 10,000 members with linked records; documented seed and command; all four measures within thresholds on my rerun. |

**Unavailable evidence:** The builder's own clean extraction exited 1 on its first attempt (restore subprocess timeout) and passed on retry. The driver's final clean-install run passed. Restore timing stays flaky under CPU load.

## Codex Sol (round FAIL, completion FAIL)

ROW K18: FAIL

ROW K21: FAIL

ROW K26: PASS



## Round 11 findings

- **K18 — relinking can print the removed patron’s name.** I reproduced this through the HTTP handler with fictional data. After a patron was removed, selecting a replacement and saving the unchanged inscription produced a printable record with the replacement’s name in the heading and the removed patron’s name in the inscription. The prior test submitted that unchanged inscription and checked that the removed name stayed off the printout. The round changed the test to clear the field first. The new custom-text test and all three original captures passed for ordinary reassignment. [Rite validation](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/kumgang/domains/rites.py:68) · [Changed test](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/tests/test_lane_k18_rites.py:322)
- **K21 — the two-copy workflow still lacks issuer correction.** All four named tests and the browser journey passed. I opened both original captures and confirmed the corrected two-copy receipt and the void watermark with printing disabled. The mapped step to supply or correct issuer details remains open. Both copies always use the hardcoded demonstration organization, address and identifier. The same limitation applies with an alternate fictional issuer. [Issue form](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/kumgang/domains/member_receipt.py:104) · [Print renderer](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/kumgang/domains/member_receipt.py:146)
- **K26 — the archived workflow passed.** All four named tests and the browser journey passed. The original captures show the corrected seven-date schedule and the linked calendar entry with its saved time and memo. The journey also checks stale review rejection, correction, printing and deletion. The 3.0 calendar fields remain a proposed appendix entry. [K26 journey](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/walkthroughs/scenarios/k26_49jae.py:49)
- **K25 — the round’s filtered birthday case passed.** The five filters reached signed review, the fictional out-of-scope recipients were excluded, and the local archive outcome was visible. The birthday link still requires a start date and carries the filters without the operator’s checked rows. K25 correctly remains in progress. [Birthday handoff](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/kumgang/web.py:1030)
- **Foundation — the import audit fix passed, and the linked import still loses data.** The new test rejects fractional and malformed audit detail IDs. Independently, both CSV and XLSX parsed a fictional leap-month rite linked to a cancelled registration, omitted it from dry-run reconciliation, and reported successful commit with zero rites and zero registrations saved. Browser scenario F, direct-request denials, role-change session invalidation and discovery checks passed. The shared transfer defect keeps the foundation open. [Import planning](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/kumgang/transfer.py:638) · [Import commit](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/prototype/kumgang/transfer.py:986)

## Verification and release

| Check | Command and result |
| --- | --- |
| Fresh unit/API | Driver `nice -n 5 bash prototype/run_tests.sh` exited 0. Four evidence checks and 271 unit/API tests passed. |
| Fresh browser and clean install | Driver `bash walkthroughs/run.sh` exited 0. All 13 discovered scenarios passed. Its package check extracted a fresh copy, ran `python3 prototype/run.py --reset --check --port 0` with a generated password, and passed three packaged evidence checks and 271 unit/API tests. Earlier builder retries timed out. The final driver run passed. |
| ZIP | `unzip -tq kumgang-deliverables.zip` and `sha256sum kumgang-deliverables.zip` exited 0. Independently verified 98 entries, all manifest hashes, all 31 original PNGs against the current report and snapshot, and the packaged application bytes. The driver-checked SHA-256 is `3013806f9479f8335e5b65b926573e30a265fd5e3c6bcb5664d6c4db82a4c336`. The builder report still gives the earlier archive hash, and its appendix has an earlier `k25_archived.png` hash. |
| Benchmark | From `prototype/`, builder `nice -n 10 python3 bench/bench.py --members 10000 --seed 20261122 --db <temp>/fictional.db` exited 0. Search p95, intake p95, monthly report and XLSX export measured **69.09, 11.80, 356.90 and 687.12 ms**, within limits of **300, 300, 1,000 and 5,000 ms**. My read-only `nice -n 10 python3 -B -` probe called the same benchmark with shared in-memory SQLite and exited 0 with the same linked counts. |
| Coverage and security | Builder `coverage run` and `coverage report` both exited 0 and met all six risk targets. The named direct-request, SQL-as-text, HTML escaping and no-network-client tests passed. `gitleaks detect --pipe --redact --no-banner` exited 0 for the packaged text entries. The separate manifest scan exited 1 on a hash that I independently matched to the packaged `auth.py`. No vendor media, databases, backups or dependency caches were in the archive. |
| Independent checks | `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=prototype:prototype/tests python3 -B -` exited 0 for 13 named HTTP tests and the K18 reproduction. The linked-import reproduction also exited 0 for both formats. `sha256sum -c SHA256SUMS` exited 0 for all 12 retained lesson stills. The standalone evidence entry point exited 1 with the snapshot’s reduced research tree. Four checks passed when pointed at the supplied read-only research, and all 95 cited timestamped frames resolved. |

The t3code review skill was unavailable. I used direct diff and code review, in-memory probes, archive inspection and the fresh driver browser and clean-install logs. The independent checks used no Chromium or on-disk fixtures. [Unit/API log](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/STATE/logs/iter11_pre_review_unit_api_tests.txt) · [Browser and package log](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/STATE/logs/iter11_pre_review_walkthrough_tests.txt) · [Benchmark](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/docs/BENCHMARK.md)

## Definition of Done

| Requirement | Grade | Audit result |
| --- | --- | --- |
| 1. Pilot parity | **Fail** | K01–K26 are in frozen order. No later-tier IDs are present. The matrix claims three verified rows, of which K26 passes this audit. The table below gives the remaining workflow and variant gaps. |
| 2. Eliminate copy-paste | **Partial** | Intake-to-ledger, family and donation reuse, group handoffs and member import with ambiguity review have evidence. The remaining mapped handoffs are listed below. |
| 3. Access and audit | **Pass** | Salted scrypt, expiring hashed sessions, server roles, audited denials and writes, session invalidation on role changes, and protected audit verification have passing evidence. |
| 4. Data reliability | **Fail** | Local backup, restore and member migration tests pass. Linked CSV/XLSX import can silently omit records. Operational-record import and reconciliation remain incomplete. The migration note correctly records that an authorized vendor export and confirmed 3.0 schema are unavailable. |
| 5. Operator experience and release | **Partial** | Korean UI, keyboard paths, original layouts, the one-command launcher, guides and clean installation have evidence. Required print and receipt variants remain open. The workflow and migration guides contain links to research files excluded from the ZIP. |
| 6. Verification and security | **Partial** | Both final suites passed, coverage met target, and the archive and code security checks passed within the inspected scope. The changed K18 assertion leaves the relinking regression uncovered. Several mapped variants still lack outcome evidence. |
| 7. Scale | **Pass** | The documented 10,000-member disk-backed run met all four limits. The independent in-memory probe corroborated the linked counts and handler results. |

### Pilot workflows and variants

| ID | Grade | Evidence or remaining work |
| --- | --- | --- |
| K01 | Partial | Local setup, recovery and member import pass. Offline support and exit backup workflow remain open, as does linked migration. |
| K02 | Partial | Lunar/solar and 일진 navigation, dated birthdays, expiry intervals and both direct SMS handoffs lack end-to-end evidence. |
| K03 | Partial | Calendar notes have CRUD. Event-derived reminders and mapped calendar print variants remain open. |
| K04 | Partial | Scenario A saves a household. Local address lookup, matched paperwork prefill, workplace/region and correction evidence are incomplete. |
| K05 | Partial | Scenario A saves family. Contact/date defaults, personal forms, count and correction variants remain open. |
| K06 | Partial | Scenario A saves the sponsor link. Reuse across related entries, calendar and title variants, count and correction evidence remain open. |
| K07 | Partial | Core search and activity links exist. Workplace and family-note search, split-family and counseling workflows remain open. |
| K08 | Partial | Standalone memorial search and code lookup, saved presets, tablet/tag sizes and orientations, A/B 천혼문, memorial prayer and mailing forms remain open. |
| K09 | Partial | Group selection reaches print and messaging. Saved queries, count and rename, clear versus confirmed delete, and group Excel coverage remain open. |
| K10 | Partial | Birthday search and preview work. Calendar, event-member and address filters, all sorts, age templates and recurring selection reuse remain open. |
| K11 | Partial | Placeholder. Saved birth-data prefill, missing-field review, year and birth-time variants, saved reading and print are open. |
| K12 | Partial | Scenario E covers 축원문. Search-to-print and outbox scope, range and order, combined prayer, lantern, memorial, stationery, roster and dues-card variants remain open. |
| K13 | Partial | Existing household context feeds some outputs. Shared settings, selected people, vertical fields, 화주, and individual output handoffs lack full evidence. |
| K14 | Partial | Core event setup exists. Prior-year draft reuse, recurring events, defaults, shared versus individual numbering, and renumbering effects remain open. |
| K15 | Partial | Scenario B covers 인등 and split payment. 복위 checks, 연등 and 영가 positions, recurring payment periods, matching incoming payments, and print/outbox variants remain open. |
| K16 | Partial | Core arrears views exist. Recurring-year and position lookup, four payment states, both number ranges, five sorts and deduplicated mailing remain open. |
| K17 | Partial | Placeholder. Automatic next term and new dues, plus audited edit, zero and cancel, remain open. |
| K18 | Fail | Saved fixtures and print evidence exist. Detached-patron relinking regressed. |
| K19 | Partial | Scenario D covers issue and preview. Donor reconciliation, item/selected/all-total choices, and reusable details remain open. |
| K20 | Partial | History, statement totals and void/reissue have evidence. Same-name donor selection and stale-review browser evidence remain open. |
| K21 | Fail | Two copies and correction passed. The issuer entry and correction step is missing. |
| K22 | Partial | Scenario C and event posting pass. Counterparty handling and matched local payment or invoice drafts remain open. |
| K23 | Partial | Daily close and ledger export have tests. Reconciliation queue, selected batch changes and filtered browser export remain open. |
| K24 | Partial | Period close, reopening and 계표 have evidence. Account maintenance is a placeholder. Report-scope presets and complete balance, resolution and general-ledger output evidence remain open. |
| K25 | Partial | Filtered birthday review and local archive pass. Checked-row carryover, general and special audiences, calendar handoffs, MMS images and selection reuse remain open. |
| K26 | Pass | The archived date-to-print workflow, linked schedule, correction and deletion passed. |

[Parity matrix](/workspace/vendor-hunt/next-run/run/kumgang/review-scratch/iter11/sol-b_vp53w2/kumgang/PARITY_MATRIX.md) · [Frozen workflow map](/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md)

## Proposed appendix entry

- **Observed — K25.** Lesson 03 at 00:12 shows a choice to exclude family members without a mobile number or use the household mobile number. At 00:42 it shows an MMS image preview. **Needs confirmation** How the fallback interacts with consent and duplicate recipients. [Timestamped research notes](/workspace/kumgang/work/notes/03.md)

## Must-fix

- K18: when the patron changes and the kept inscription contains the previous patron's name, or the previous member was deleted, show a review warning and require the operator to confirm or edit the text. Restore the original assertion in `test_k18_removed_member_excluded_from_rite_lookup_and_tablet`, which submits the prefilled inscription and expects the removed name to be gone. Then re-verify K18 and correct the ADMIN_GUIDE and USER_GUIDE scope.
- FOUNDATION M3: linked-rite CSV/XLSX import with a leap-month rite linked to a cancelled registration (dry run, commit and reconciliation).
- K11, K17 and K24: integrate or rebuild the iter10 and iter08 patches so they pass their own lane tests and have outcome captures.
- K25: when `start`/`end` are missing, reject or ignore filter-only birthday requests and keep the month scope. Finish the general-search and special-audience handoffs.
- Restore and bootstrap tests: give the 10-second subprocess timeouts headroom under CPU load so the clean-install and browser runs stop flaking.
- K26: make the 구분 dropdown read-only for 49재-linked entries to match the server rule.
- Fix K18 relinking so a removed patron’s unchanged inscription cannot silently become printable under a replacement. Restore coverage for the unchanged-field submission while preserving deliberate custom text during ordinary reassignment.
- Make linked CSV/XLSX imports reconcile and atomically save supported rites and registrations. Explicitly reject unsupported records before confirmation and exercise rollback in both formats.
- Complete K21 issuer entry and correction using saved fictional issuer data. Verify that both copies preserve the reviewed issuer details.
- Complete the remaining Tier 1 variants and handoffs, starting with K11 and K17 placeholders, K24 account maintenance, intake and closing reconciliation, and the required print and local messaging outputs.
- Update the guides and release evidence after re-verification. Reconcile matrix status, the final ZIP hash and the current screenshot hashes, replace broken research links with public locators, and rerun clean installation on the resulting archive.
