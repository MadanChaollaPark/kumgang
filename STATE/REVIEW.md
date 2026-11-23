# iter05 review

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer verdict: FAIL (agreement on attempt 2). Driver verdict: FAIL (agreement on attempt 2).

## Kiro Opus 5.5 evidence (FAIL)

Now a direct probe of the replay and restore-missing-column behaviors in scratch.






# Round 5 review, reconciliation attempt 2 (Kiro Opus 5.5)

## Summary

The verdict is FAIL. Both required suites passed in the driver run and in my own run. I reproduced two Round 5 backup and recovery regressions against Round 4 code, and two import paths that silently change existing records. The release ZIP is older than the current browser evidence. No matrix row qualifies as VERIFIED.

I rechecked the peer review's findings myself. I agree with its verdict. I reproduced findings 1–6 and 8 by running them or reading the code. I lowered one severity, explained under finding 3.

**Review skill:** no t3code review skill is installed locally. There is nothing under `~/.kiro/skills` and a filesystem search found nothing. I used the independent review procedure from the brief instead.

**Owner decision:** the reviewer assignment (Kiro Opus 5.5 and Codex Sol, high effort, owner decision 2026-11-21) is intact. I did not edit `GOAL.md`, `STATE/PLAN.md`, `driver.py`, `STATE/REVIEW.md` or `STATE/ALL_DONE`.

**Disclosure: my walkthrough run overwrote evidence files.**
- I expected my `bash walkthroughs/run.sh` to be blocked by the sandbox, as it was for the builder. This time TCP binding was allowed, so A–G ran for real and wrote over the screenshots in the worktree.
- 14 of the 16 PNGs came out byte-identical in size to the driver's 07:31 capture. `c_closed.png` and `f_audit.png` differ slightly, likely because they show timestamps. I could not restore the driver's exact bytes for those two, because they were never committed.
- My run also appended lines to `walkthroughs/output.log`. I removed exactly the appended lines, so the log ends at the driver's G line (07:31:35) again.
- The next plan should refresh the captures in a driver run before packaging.

## Tests

| Command | Runner | Exit | Result |
| --- | --- | --- | --- |
| `bash prototype/run_tests.sh` | Driver (`STATE/logs/iter05_unit_api_tests.txt`) | 0 | 130 tests OK |
| `bash walkthroughs/run.sh` | Driver (`STATE/logs/iter05_walkthrough_tests.txt`) | 0 | A–G passed, 07:31:25–35 KST; no SKIP, failure or timeout |
| `bash prototype/run_tests.sh` | Me, independently | 0 | 130 tests OK in 28.7 s |
| `bash walkthroughs/run.sh` | Me, independently | 0 | A–G passed, 09:10:42–53 KST (see disclosure above) |
| Round 4 code (`git archive ebbcaa8`): `run.py --reset`, then `--backup` | Me, in scratch | 0 | Round 4 backs up its own database |
| Round 5 `run.py --backup` on that same Round 4 database | Me, in scratch | **1** | `백업에 필요한 테이블이 없습니다. import_match, import_member_match` |
| Round 5 `--restore <valid backup> --actor admin` to a missing database file | Me, in scratch | **1** | Restore refused and no destination file created; the Round 4 code allowed this |
| Probe: import a CSV, edit the household mobile, then dry-run and commit the same bytes | Me, in scratch | 0 | Dry run reported `수정: 1`, and commit wrote the file's old mobile back over the later correction |
| Probe: restore a backup after `ALTER TABLE schedule DROP COLUMN title` | Me, in scratch | 0 | `restore_database` accepted it and replaced the destination |

I deleted all scratch files.

## Findings, in severity order

1. **P1 regression · K01 · The Round 5 backup command fails on an unchanged Round 4 database.**
   - Cause: `maintenance.py:27-33`. `validate_snapshot` now requires every table in the current schema (`db.REQUIRED_TABLES`, `db.py:308`). That set includes the two import tables added in Round 5, and the check runs on the snapshot before any migration.
   - Impact: the documented upgrade path is to back up first. Using the new launcher, that step now fails (reproduced above).
   - A related effect: `restore_database` validates before `db.init(copy)`, so a schema-4 backup can no longer be restored directly. `ADMIN_GUIDE.md:28` now tells operators to upgrade a copy first. That documents the change but does not fix it.
   - Fix: check required tables against the snapshot's own schema version, and add a test that uses a real schema-4 fixture.

2. **P1 regression · K01 · Recovery to a missing database is refused.**
   - Cause: `maintenance.py:67` requires the current database file to exist. Admin authentication then reads that file (`restore_over_current`, lines 89–91).
   - Impact: Round 4 restored to a fresh destination. Round 5 exits 1 when the database file has been lost. Requiring an admin on restore was a deliberate Round 4 fix (`test_restore_requires_admin_actor`), but it left no authenticated way to recover from total loss.
   - Fix: authenticate against the admin account stored in the backup, or require an explicit offline recovery step. Test it starting from an empty destination.

3. **P1 · K01, K04 · Re-importing the same file undoes later corrections.**
   - Cause: `transfer.py:506-525`. When a file's digest has been seen before, the stored mapping picks the target household, but the row's values are compared against current data. Any later edit therefore shows as `수정`, and confirming writes the old values back.
   - Reproduced above: the mobile number went from `010-0000-2222` back to `010-0000-1111`.
   - This contradicts `MIGRATION_NOTE.md:37`, which says previously applied rows show `변경 없음`. `test_import_commit_reconciles_counts_and_is_idempotent` only re-imports when nothing changed in between.
   - Severity: I rate this P1, while the peer review ranked finding 3 (backup) higher. It is a defect in a new feature rather than a regression, but it destroys data.

4. **P1 · K01, K04, K05 · An import can overwrite unrelated households.**
   - Cause: `transfer.py:523-524` matches a household on `chukwon_no` alone. A file exported from another workspace whose numbers overlap is classified as an ordinary `수정` and renames records in place.
   - The audit record does not identify which records changed. `transfer.py:640-645` stores counts and the file hash only, while `household_numbers` is computed and then shown in the UI without being audited.
   - I confirmed this from the code. The peer review reproduced it end to end.

5. **P1 · K01, K02, K03 · Restore accepts structurally incomplete backups.**
   - Cause: `validate_snapshot` checks only that tables exist, not their columns. My probe with `schedule.title` dropped was accepted. The peer review found that the calendar then crashes (`web.py:1125`).
   - `test_restore_refuses_snapshot_missing_table_without_touching_destination` only covers a missing table.

6. **P1 · Deliverable 7 · The ZIP is stale.**
   - `kumgang-deliverables.zip` was built at 07:28:07, before the 07:31 driver run.
   - It has 14 screenshots and no G captures. Its archived `a_household.png` and `c_closed.png` differ by hash from the current files.
   - `walkthroughs/REPORT.md:13,19` still says the G captures are "드라이버 캡처 대기" (waiting for the driver).

7. **P2 · K05 · The member export cannot always be re-imported.**
   - Cause: `transfer.py:383` limits relationships to the `RELATIONS` list. `services.py:239` accepts any relationship text up to 40 characters.
   - Impact: a family member saved with a valid relationship such as `외손녀` is exported, then rejected by its own CSV dry run.

8. **P2 · DoD 6, owner-only · The completion gate has gaps.**
   - On a persistent split, `driver.py:293-294` selects the Opus review without checking whether the other review reported a regression.
   - The completion path has no check that the package is present and current.
   - Only the owner may change the driver. Recorded for the owner.

**Security:** I found no new problems in the Round 5 diff. SQL is parameterized. Import cells are escaped and spreadsheet formulas are neutralized (`test_export_neutralizes_formula_cells`). Import and export are role-gated (`test_import_and_export_role_gates`). The SMS module has no network clients.

## Definition of Done grades

| # | Item | Grade | Evidence |
| --- | --- | --- | --- |
| 1 | Full workflow parity | Unmet | K01–K26 each appear exactly once in the matrix: 21 IN-PROGRESS, 5 TODO (K11, K17, K18, K21, K26), 0 VERIFIED. |
| 2 | Eliminate copy-paste | Partial | B links payment to ledger, D links a 시주 line to the receipt, G imports with ambiguity review. Most rows marked **Manual** are still open, and import identity matching is unsafe (findings 3–4). |
| 3 | Access and audit | Partial | Scrypt password hashes, sessions, server-enforced roles and the audit hash chain pass their tests, and F shows sign-in, denial and the audit log. Import audit entries do not identify the records they changed. |
| 4 | Data reliability | Fail | Findings 1–5 and 7. Operational-record import and confirmed legacy formats are still open. |
| 5 | Operator experience and release | Partial | Korean UI with Alt shortcuts (visible in the G screenshots), receipt preview and history, guides and one-command setup are present. Print variants, the donor statement, accounting forms and a current ZIP are missing. |
| 6 | Verification and security | Partial | Both suites pass. There is no maintained risk-based coverage target, and the release gate is open. |
| 7 | Scale | Met (per peer measurement; I did not re-run it) | `docs/BENCHMARK.md` documents 10,000 fictional members. Search p95 is about 83 ms and intake p95 about 7 ms (300 ms limit each), the monthly report about 242 ms (1,000 ms limit) and XLSX export about 574 ms (5,000 ms limit). |

## Walkthrough evidence

There are no VERIFIED rows to confirm. I opened both G screenshots:
- `g_dryrun.png` shows one fictional row in `검토 필요` with a choice selector.
- `g_reconciled.png` shows households going from 27 to 28 and family records from 67 to 68, expected equal to actual, with the changed number 000028.

Scenario G is real evidence for K01, K04 and K05 import. It is not evidence for K23 ledger export, because the G download is the member workbook.

## Proposed matrix and checklist updates

- Cite the Round 5 driver run (2026-11-23 07:31:25–35 KST, exit 0) for the A–G screenshots.
- Mark G as captured under K01, K04 and K05. Remove G as ledger-export evidence from K23.
- Attach findings 1, 2 and 5 to K01 (K02 and K03 for finding 5), findings 3 and 4 to K01, K04 and K05, and finding 7 to K05.
- Keep every row's status as it is. None can be promoted.
- Checklist:
  - The six Round 4 findings are fixed in the scope of their named tests.
  - Restore (G8) stays partial because of findings 1, 2 and 5.
  - Mark the package (D7) stale.
  - Mark Scale (DoD 7) met.
  - The driver gap (G12) stays open for the owner.

## Codex Sol evidence (FAIL)

# Round 5 independent review · Reconciliation attempt 2







Both required suites passed. I independently reproduced a backup and restore regression against Round 4. I also found that a CSV import can overwrite the head of an existing household without showing the operator whose record will change. The release ZIP passed clean initialization and unit/API testing, but predates the Round 5 browser run and omits both scenario G screenshots.

The local `t3code` review skill was unavailable. I used the independent procedure, reviewed the Round 5 diff and surrounding code against `ebbcaa8`, and used scratch copies for testing. I made no tracked edits. The owner’s reviewer assignment is present in both governing files. [GOAL.md](/workspace/kumgang/GOAL.md:49) · [STATE/PLAN.md](/workspace/kumgang/STATE/PLAN.md:5)

## Findings

1. **High · K01 · Round 5 cannot back up or restore an intact Round 4 database.** I created a fictional schema 4 database with the Round 4 code and ran its backup and restore commands successfully. On copies of the same database and backup, Round 5 `--backup` and `--restore … --actor admin` both exited 1 because `import_match` and `import_member_match` were missing. The restore code checks for every schema 5 table before running the migration. This blocks a pre-upgrade backup with the current launcher and recovery of a valid schema 4 snapshot onto a schema 4 destination. The rejected database retained its 65 fictional members. The missing-table test covers a damaged current snapshot. A valid prior-version fixture is also needed. [Snapshot validation](/workspace/kumgang/prototype/kumgang/maintenance.py:27) · [Restore order](/workspace/kumgang/prototype/kumgang/maintenance.py:77) · [Current test](/workspace/kumgang/prototype/tests/test_round5.py:218)

2. **High · K01/K04/K05 · An import can overwrite an unrelated household on a number collision.** Through the production HTTP handler, I uploaded a fictional CSV whose `000001` belonged to a different household. The preview offered `확정` and classified the row as `수정` without displaying the existing head or offering a match choice. Confirming returned HTTP 200, replaced the current head’s name in place, and left the existing ledger entry linked to that household. The importer treats a supplied 축원번호 as sufficient identity, and its review renders the incoming head and target number only. The audit records the file digest and counts, which did not identify the renamed household or the changed fields. [Number matching](/workspace/kumgang/prototype/kumgang/transfer.py:519) · [Review screen](/workspace/kumgang/prototype/kumgang/web.py:1641) · [Import audit](/workspace/kumgang/prototype/kumgang/transfer.py:645)

3. **Medium · K05 · A valid family relationship can block reimport of the app’s own export.** I saved a fictional family member with `외손녀`, a value accepted by the normal family editor and service. I exported the member list as CSV and XLSX and uploaded both files through the admin import route. Each showed `관계 값을 확인해 주세요.` and withheld confirmation. The application accepts free-text relationships while the importer enforces a fixed vocabulary. One supported family record can therefore block a full-file migration. [Family save](/workspace/kumgang/prototype/kumgang/services.py:227) · [Import validation](/workspace/kumgang/prototype/kumgang/transfer.py:381)

4. **Medium · DoD 5/6 and deliverables 3/7 · The ZIP and walkthrough report are stale.** The 49-entry archive has a valid CRC and manifest. Its matrix references `g_dryrun.png` and `g_reconciled.png`, both absent from the ZIP. All 14 packaged A–F images and `output.log` differ from the current files. The packager permits G to be absent, and the release evidence checks validate listed files without requiring the matrix’s screenshot targets. The current report still calls G pending. I opened all 16 workspace PNGs. The timestamps visible in C and F are around 09:10 KST, while the designated driver log records 07:31 KST. The images show the expected outcomes, but the exact captures need to be archived with the log from their run. [Packaging rules](/workspace/kumgang/tools/package.sh:30) · [Release checks](/workspace/kumgang/prototype/tests/check_evidence.py:98) · [Walkthrough report](/workspace/kumgang/walkthroughs/REPORT.md:17) · [Driver log](/workspace/kumgang/STATE/logs/iter05_walkthrough_tests.txt)

## Independent verification

| Command or check | Exit | Result |
| --- | ---: | --- |
| `bash prototype/run_tests.sh` in the source scratch copy | 0 | 4 evidence checks and 130 unit/API tests passed. HTTP tests used the production handler with in-process byte streams. The first scratch invocation exited 1 because I omitted the `work/notes` reference. It passed after I restored that reference in the scratch copy. |
| `bash walkthroughs/run.sh` in the source scratch copy | 77 | Local TCP binding was denied before browser startup. All seven scenarios reported the environment skip. |
| Driver `bash prototype/run_tests.sh` and `bash walkthroughs/run.sh` | 0 and 0 | The driver ran both suites. Its unit/API log records 130 tests passed. Its Chromium log records A–G passing at 07:31:25–35 KST, with zero failures or skips. [Unit/API log](/workspace/kumgang/STATE/logs/iter05_unit_api_tests.txt) · [Browser log](/workspace/kumgang/STATE/logs/iter05_walkthrough_tests.txt) |
| `unzip -tq kumgang-deliverables.zip`, then extraction into a fresh directory | 0 | All 49 entries passed CRC. I independently recomputed every manifest hash, including the packaged screenshots. |
| Clean extraction `python3 prototype/run.py --reset --check --port 0` with a generated admin password, then `bash prototype/run_tests.sh` | 0 and 0 | First-run database initialization passed. The extracted artifact passed 3 release evidence checks and 130 unit/API tests. Packaged Chromium execution remains unverified. |
| `nice -n 10 python3 -m trace --count --missing --summary --coverdir trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'` | 0 | 130 passed. Measured statement coverage was auth 91%, database 93%, maintenance 88%, services 94%, transfer 90%, web 95%, launcher 36%. The trace excludes CLI subprocess execution. |
| `nice -n 10 python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db <new-scratch-db>` | 0 | Seeded 10,000 members, 3,999 households, 1,339 영가, 2,007 registrations, 2,002 payments and 6,790 ledger records. Search p95 was 67.72 ms against 300 ms. Intake p95 was 5.93 ms against 300 ms. Monthly reporting took 171.31 ms against 1,000 ms and XLSX export took 448.32 ms against 5,000 ms. Linux x86_64, 8 CPUs, Python 3.13.5, SQLite 3.46.1. [Benchmark method](/workspace/kumgang/docs/BENCHMARK.md) |
| Credential-pattern scans of committed application paths, current source and ZIP, plus scoped `git diff --check` | 1 / no matches, ZIP scan clean, diff 0 | No matching credentials or private keys. ZIP inspection found no vendor media or source tree, dependency caches, backups, or live databases. The unscoped diff check found trailing whitespace on the existing driver-owned loop log change. [LOOP_LOG.md](/workspace/kumgang/LOOP_LOG.md:81) |

The code review and passing tests covered salted scrypt hashes, hashed expiring sessions, role-change invalidation, direct-request denial, append-only audit checks, parameter-bound application queries, escaped upload/HTML output, local Host and Origin checks, and spreadsheet formula handling. I used fictional fixtures and local sources throughout. [Authorization tests](/workspace/kumgang/prototype/tests/test_round4.py:290) · [Transfer security tests](/workspace/kumgang/prototype/tests/test_round5.py:554)

## Workflow and matrix evidence

The current map and matrix match one-for-one across K01–K26. The matrix has **21 IN-PROGRESS, 5 TODO, and zero VERIFIED**. I checked all 17 workflows explicitly marked for manual automation in the map, plus the linked search, print and outbox handoffs. The implementation and evidence below warrant keeping every row at its current status. [Workflow map](/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md) · [Public source notes](/workspace/vendor-hunt/workflow-maps/PUBLIC_SOURCES_KUMGANG.md) · [PARITY_MATRIX.md](/workspace/kumgang/PARITY_MATRIX.md)

| ID | Exercised scope and remaining evidence |
| --- | --- |
| K01 | F exercises sign-in, a denied direct write and the audit view. G exercises member import and XLSX download. Prior-schema recovery, exit backup, offline support preparation and linked operational migration remain open. |
| K02 | Dashboard schedule and solar birthday count have tests. Lunar/solar and 일진 views, month/year/decade/오늘 navigation, expiry intervals and birthday/expiry outbox handoffs need browser coverage. |
| K03 | Schedule add/edit/delete is tested. Linked event reminder drafts, correction without re-entry and ritual schedule print remain open. |
| K04 | A saves a household and proves unchecked consent defaults. HTTP covers stale flag confirmation and deletion guards. Address lookup/paperwork reuse, workplace and region fields, archive/restore, and browser correction remain open. G does not exercise the number collision. |
| K05 | A saves a linked spouse. G adds a household with a head. Family contact/date defaults, 불명, notes, continued entry, counts and safe CSV/XLSX reimport remain open. |
| K06 | A saves an 영가 with the selected 복위 and gender. Sponsor carry-forward, calendar and title variants, count, date validation and browser correction remain open. |
| K07 | Search, history links and reads during a write lock have HTTP coverage. Workplace/family-note filters, 분가, 상담메모 and browser search-to-history evidence remain open. |
| K08 | HTTP tests cover linked memorial data and selected previews. Standalone household/person views, 영가코드, scope/sort presets, three tablet sizes and 복위별 위패, A/B 천혼문, 양면등표 sizes and orientations, 영가축원 variants and roster/mail forms remain open. |
| K09 | Batch grouping and selected print/outbox handoffs have tests. Recurring saved queries, membership filters, group naming/counts, flag clearing, confirmed batch deletion and Excel output remain open. |
| K10 | Birthday filtering and selected letters have HTTP coverage. Household/address and annual/calendar variants, three sort orders, editable templates, saved runs and an outbox handoff remain open. |
| K11 | TODO. Implement linked birth-data prefill and missing-field review, year/lifetime selection, saved reading and print preview. Calculation and text rules need confirmation. |
| K12 | E exercises full-household 축원문 preview and retained selection. Query and range/sort handoff, prayer text, living-only/combined forms, lantern and memorial variants, mail/letter/roster/dues forms, and outbox selection remain open. |
| K13 | Household links supply context for selected print and intake paths. Individual output variants, shared participant settings, vertical numbers, 화주 and a household outbox handoff remain open. |
| K14 | HTTP covers event creation and slot resizing. Recurring categories, term/alert/link-number defaults, ordinary versus individual lamp modes, prior-year draft, counts and reference-safe renumbering remain open. |
| K15 | B exercises 인등 at position 2, two payments and automatic posting to the ledger. 연등/영가 cases, sponsor and automatic head handling, recurring installments, bank/payment matching and print/outbox handoffs remain open. |
| K16 | B exercises payment history and arrears. Dedicated intake and recurring-year views, linked position navigation, paid/unpaid/part-paid roster and reception/member ranges, five sort modes and de-duplicated mail output remain open. |
| K17 | TODO. Renew from prior expiry and test regenerated dues, date boundaries, edit/zero/cancel and audit history. |
| K18 | TODO. Test linked 생전예수재 and 생전위패 records, lunar leap month, correction and distinct output. |
| K19 | D issues from an eligible 시주 and checks the masked identifier, amount and seal placeholder. HTTP covers stale review and mismatched payer. Donor identity reconciliation, per-item/selected-total/all-total modes, reusable donation details, local print verification and source-confirmed forms remain open. |
| K20 | D opens issued history. HTTP covers void and reissue. Donor statement totals, sort variants and a browser correction history remain open. |
| K21 | TODO. The historical family-linked receipt needs donation-classification prefill and a two-copy local print test. |
| K22 | C records income and expense. B proves payment-to-ledger posting. HTTP covers the corrected memo-only payer path. Combined operator view and an approved matched payment/invoice draft remain open. |
| K23 | C exercises date-wide close and blocked editing. HTTP covers filtered CSV/XLSX ledger exports. G downloads a member workbook. Filtered ledger browser download, selected date/close/cancel actions, sorting and the pre-close reconciliation queue remain open. |
| K24 | C exercises daily close. Month/year close, account maintenance and reversals, posted name/number search, balance and payment-date choices, signer presets, 계표, 결의서, 총계정원장, cash flow and budget remain open. |
| K25 | HTTP checks eligibility and local-only outbox storage, and A checks the consent default. Source-list handoffs, permitted special targets, recipient review, templates, callback/byte count, MMS preparation and a saved outbox capture remain open. |
| K26 | TODO. Generate a saved 49재 draft from the linked death date, with boundary checks, confirmation, correction and print evidence. The archived workflow is observed. Its 3.0 equivalent needs confirmation. |

The browser scripts exercise production workflows. A saves and reopens linked family and 영가 data. B verifies the 70,000원 arrears and then zero balance before capturing the two ledger postings. C verifies changed totals and a Korean 422 after close. D issues and previews the receipt, then checks history. E checks two households in preview and returns with the selection intact. F verifies viewer denial and the audit entry. G shows one ambiguous row, creates one household and head, reconciles both counts, and reads the downloaded workbook back. [Browser assertions](/workspace/kumgang/walkthroughs/run_walkthroughs.py:128) · [A](/workspace/kumgang/walkthroughs/screenshots/a_spirit.png) · [B](/workspace/kumgang/walkthroughs/screenshots/b_intake.png) · [C](/workspace/kumgang/walkthroughs/screenshots/c_closed.png) · [D](/workspace/kumgang/walkthroughs/screenshots/d_receipt_preview.png) · [E](/workspace/kumgang/walkthroughs/screenshots/e_chukwon_preview.png) · [F](/workspace/kumgang/walkthroughs/screenshots/f_audit.png) · [G review](/workspace/kumgang/walkthroughs/screenshots/g_dryrun.png) · [G reconciliation](/workspace/kumgang/walkthroughs/screenshots/g_reconciled.png)

## Definition of Done grades

| Item | Grade | Evidence |
| --- | --- | --- |
| 1. Full workflow parity | **PARTIAL** | Complete 26-ID matrix inventory and seven passing scripted slices. Five workflows remain TODO and the remaining 21 have open paths or variants. |
| 2. Eliminate copy-paste | **FAIL** | Linked intake-to-ledger posting, selected print context and G’s ambiguous-name review work. The explicit-number import bypasses meaningful identity review, and the mapped manual handoffs above remain open. |
| 3. Access and audit | **PARTIAL** | Sign-in, role enforcement, session revocation, direct denial, current-schema restore actor and audit chain passed. Bulk import audit cannot identify the records and fields modified in the reproduced overwrite. |
| 4. Data reliability | **FAIL** | Current-schema backup/restore, signed dry run, rollback and count reconciliation passed. Valid prior-schema recovery regressed, a number collision can overwrite a linked household, and a normal family value can block reimport. Operational CSV/XLSX import and vendor format validation remain open. The migration note records the unavailable authorized export and schema. [Migration note](/workspace/kumgang/docs/MIGRATION_NOTE.md) |
| 5. Operator experience and release | **PARTIAL** | Korean UI, keyboard checks in A, local logs, original previews, receipt history, and admin/operator guides are present. The ZIP’s clean initialization passed. Complete print outputs, further keyboard evidence, accounting forms and a current packaged browser run remain open. [Admin guide](/workspace/kumgang/docs/ADMIN_GUIDE.md) · [User guide](/workspace/kumgang/docs/USER_GUIDE.md) |
| 6. Verification and security | **PARTIAL** | Both driver suites passed, with independent source/package unit checks and measured coverage. The risk-based coverage target is still unadopted. Release checks did not catch missing G files and the packaged browser run remains unverified. |
| 7. Scale | **PASS** | Independent 10,000-member run met all four published thresholds using the documented production-handler benchmark. |

The workflow guide and evidence index contain Korean labels, evidence tags, and 134 indexed claims. The administrator/vendor questions cover all 26 IDs. Guide coverage remains incomplete for an operator’s role, saved result, correction and print path on every mapped workflow. [Workflow guide](/workspace/kumgang/docs/WORKFLOW_GUIDE.md) · [Evidence index](/workspace/kumgang/docs/EVIDENCE_INDEX.md) · [Administrator questions](/workspace/kumgang/docs/QUESTIONS_FOR_TEMPLE_ADMIN.md)

## Proposed matrix and checklist updates

- Cite the Round 5 driver run in the matrix and refresh A–F provenance after matching the archived PNGs to their run. Record G as captured for the member-import slice of K01/K04/K05. Under K23, retain the passing HTTP ledger-export tests and require its own browser download evidence.
- Record passing regression tests for G1–G4, G6, G7 and G9 within their tested scope. Split G5 between verified stale-review handling and the unresolved provenance of records already migrated in Round 4. Split G8 between verified current-schema safeguards and the new schema 4 compatibility regression. Record G10 as verified for the clean-extraction test entry point. Keep G11 open for current walkthrough provenance and G12 with the owner.
- Update P13, WT-a–e, WT-g and WT-i with the Round 5 driver results for their scripted scope. Mark P16 verified with the independent benchmark. Keep P15a/P15b, WT-f, W3 and D7 open. Record D8 guides as present and exercised for startup, with coverage of remaining routines still open. [Checklist](/workspace/kumgang/STATE/CHECKLIST.md)

## Must-fix

- **K01 (regression):** Back up and restore databases from earlier schema versions using the current launcher. Add a real schema-4 fixture test for backup, restore and upgrade.
- **K01 (regression):** Provide an authenticated recovery path when the database is missing or unusable. Test it from an empty destination, including login afterwards and continuity of the audit chain.
- **K01, K04:** Make re-importing a file a no-op when the destination has been corrected since. Add a test that imports, edits the record, and imports the same file again.
- **K01, K04, K05:** Refuse household-number collisions or require an explicit identity match. Show proposed field changes before confirmation, and record the affected record IDs and fields in the `import.commit` audit entry. Add a cross-workspace collision test.
- **K01, K02, K03:** Check required columns and constraints before replacing the database on restore. Add a missing-column refusal test that confirms the destination is untouched.
- **K05:** Accept every relationship the app can save when importing, or validate both paths the same way. Add a CSV and XLSX round-trip test with `외손녀`.
- **Deliverable 7, DoD 5–6:** Refresh the driver captures and `walkthroughs/REPORT.md`. Rebuild `kumgang-deliverables.zip` after the final driver run with all 16 screenshots. Verify the manifest and hashes from a clean extraction and run both suites there.
- **Owner only (DoD 6):** Make the driver refuse completion when either valid review reports a regression, or when the package is missing or stale.
- **K11, K17, K18, K21, K26 and all IN-PROGRESS rows:** Build the open variants, correction paths and outputs listed in each row. Each needs a named passing test and an original fictional-data screenshot before it can be VERIFIED. This includes the donor-level statement (K20) and period accounting forms (K24).
- **DoD 2 and 4:** Automate the remaining **Manual** handoffs with confirmation steps. Add CSV and XLSX import and export for operational records with reconciliation and rollback tests.
- **DoD 5–6, deliverable 1:** Add per-ID actor, input, saved-state, output and correction notes to `docs/WORKFLOW_GUIDE.md`. Add keyboard and print-output checks, and adopt a measured risk-based coverage target.
- **K01 / DoD 4:** Make snapshot validation schema-aware and verify migration before replacement. Add a Round 4 fixture that passes pre-upgrade backup and authorized restore, alongside current-version missing-table, corrupt, newer-schema, audit continuity and rollback tests.
- **K01/K04/K05 / DoD 2–4:** Surface household and family identifier conflicts before commit. Show current and incoming records, require an explicit mapping decision, and audit affected record IDs and changed fields. Add CSV and XLSX HTTP tests using independent fictional registers with colliding keys and existing ledger links.
- **K05 / DoD 4:** Align import with valid family editor values. Test export/reimport of a fixture with `외손녀` and other supported free-text relationships in both formats, including migration into a separate fictional database.
- **DoD 5/6 / deliverables 3 and 7:** Bind all A–G screenshots and the walkthrough log/report to one successful run. Rebuild the ZIP with both G captures, require matrix screenshot targets at packaging time, and verify hashes, clean initialization, unit/API tests and browser execution from the final extracted artifact.
- **K02–K26 / DoD 1–2 and 5:** Implement the remaining mapped paths and manual handoffs listed above. Prioritize K15 payment matching, K19/K20 donor reconciliation and statement output, K23 closing reconciliation, K24 accounting outputs, and the five TODO workflows. For each ID, require a named end-to-end scenario covering saved state, correction and applicable output, with original fictional-data captures.
- **DoD 4/6 and deliverables 1/4:** Exercise operational CSV/XLSX import with reconciled linked counts, totals and rollback. Keep vendor formats marked unconfirmed until an authorized sample exists. Complete the per-ID workflow guide and adopt measured coverage targets for maintenance, import, authorization and launcher failure paths.
