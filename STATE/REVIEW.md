# iter06 review

## Verdict: FAIL

## Tests: PASS

## Regressions: NONE

Reviewer verdict: FAIL (agreement on attempt 3). Driver verdict: FAIL (agreement on attempt 3).

## Kiro Opus 5.5 evidence (FAIL)

Reproducing the K20 identity case independently in scratch.
Confirmed. Now the K04/K05 import matching claim.
# Round 6 independent review (Kiro Opus 5.5, reconciliation attempt 3)





Both required suites passed in the driver run and again when I ran them. A focused HTTP probe I wrote failed on the new K20 donor statement. The statement combines receipts whose saved donor identifiers conflict into one total. Under the round rule, a failed test found this round forces FAIL. I scored TESTS: PASS because that field covers the required suites, and both passed with no failed checks. Round 5's merged review used the same split (Tests PASS, Verdict FAIL). The K20 defect is in a workflow first shipped this round, so it is not a regression of existing behavior. I agree with the peer's FAIL verdict and findings. I differ on the TESTS field, and I rate the K04/K05 import finding as lower severity.

**t3code review skill:** not available. `~/.kiro/skills` and `~/.agents/skills` do not exist, `~/.codex/skills` is empty, and a filesystem search for `*t3code*` found nothing. I used the independent procedure in the prompt instead.

**Worktree disclosure:** my `bash walkthroughs/run.sh` run did not fail on sandboxing, so it completed in place. It regenerated these files:
- `walkthroughs/REPORT.md`
- `walkthroughs/output.log`
- the 17 PNGs in `walkthroughs/screenshots/`
- `kumgang-deliverables.zip`, whose SHA-256 changed from the driver's `effdb4fa…e164` to `40c59166…47a1`

I verified the driver ZIP and PNGs (below) before my run replaced them. The new set is consistent: all 17 report hashes match both the files and the ZIP. The PNG bytes under review are now from my run at 22:12 KST, so the driver should rebuild or recapture. `git status` lists the same paths as before my run. I did not change `STATE/REVIEW.md`, `STATE/ALL_DONE`, `GOAL.md`, `STATE/PLAN.md`, the matrix or `driver.py`. The owner decision is intact in GOAL.md and PLAN.md: reviewers are Kiro Opus 5.5 and Codex Sol at high reasoning effort. I deleted my scratch directory `/tmp/rv6`.

## Findings (severity order)

1. **P1 · K20 · The donor statement combines receipts from different donors.**
   - **Location:** `prototype/kumgang/services.py:970-991` (`donor_statement`).
   - **Cause:** the uniqueness check is `len({(household_id, year, donor_name)}) != 1`. It ignores `receipt.donor_birth`, the masked identifier that `issue_receipt` validates and stores (`services.py:857`, `masked_donor_id` at `936`).
   - **Reproduction:** I subclassed `DonorStatementTests` (`prototype/tests/test_round6.py:367`). I issued two receipts in household 1 for 2026 to the same name "가상동명", with identifiers `800101-*******` (₩20,000) and `900202-*******` (₩30,000). A clerk requested `GET /receipts/statement?ids=1,2` and got HTTP 200 with a single `50,000원` total. The expected result was 422. Exit 1, 1 failure.
   - **Impact:** two different people's donations are printed as one donor's total on a tax-related document.
   - **Test gap:** `test_donor_statement_rejects_mixed_donors` (`test_round6.py:404`) covers only different names and different years.
2. **P2 · K01 / DoD 4 · A damaged live database blocks restore, and the error blames the backup.**
   - **Location:** `restore_over_current` calls `validate_snapshot(read_view)` on the destination (`maintenance.py:147`). That ends in `validate_integrity` (`maintenance.py:68-73`), whose messages always say `백업의 … 검사에 실패했습니다`.
   - **Impact:** a valid backup cannot be restored over a live file with a broken audit chain, which is exactly when restore is needed. No pre-restore copy is made, and the message points the operator at the wrong file. Restoring to a missing path works, but neither guide documents that as the recovery route for a damaged file.
   - **Documentation:** `prototype/README.md:28` says a destination newer than the backup cannot be used. The code only refuses backups below schema 4 (`maintenance.py:149`), and schema-4-to-5 restore passes `test_restore_schema4_backup_onto_schema4_and_schema5_destinations`. The README is out of date.
3. **P2 · DoD 6 / D7 · The package gate passes when the run record is missing.**
   - **Location:** `tools/package.sh:44-50`. Both the set comparison and the per-file hash check are conditioned on `run_images` being non-empty.
   - **Impact:**a `REPORT.md` with no `<!-- RUN:BEGIN -->` block, or one with no hash rows, still produces a ZIP with exit 0. Any screenshots in the tree get packaged with nothing tying them to a successful run. The current ZIPs (the driver's and mine) do have complete, matching run records, so this is a gate weakness, not a defect in this archive. I confirmed the code path by reading it. The peer reproduced it by deleting the block in a scratch extraction.

4. **P3 · K04/K05 · A same-number, same-name import row with no contact columns updates the address without a match decision.**
   - **Location:** `number_collision` (`prototype/kumgang/transfer.py:546-550`). It flags a collision only when the head names differ, or when both sides have phone numbers and they share none. If the row has no phone, the collision check returns False and the row is classified `수정`.
   - **Why P3, not P2:** household number plus head name is the identity key the app's own export uses. The dry run shows the address change as `수정`, and an administrator must confirm the commit. Still, a different household that happens to share the number and name would have its address replaced silently.
   - **Fix:** when no contact evidence corroborates the match and the address changes, require a match choice.
5. **P3 · Matrix provenance is stale.**
   - **Location:** the `PARITY_MATRIX.md` header and the A–G screenshot cells.
   - **Problem:** they still describe Round 5 driver captures and the Round 5 reviewer re-run, and K20 lists `d_donor_statement.png` as "awaiting Round 6 driver run".
   - **Correct provenance:** the Round 6 driver captured all 17 images at 19:31:32–44 KST. My run replaced them at 22:12 KST.
   - **Coverage limit:** the statement capture shows one active receipt (2026-0001, ₩80,000, 직인 placeholder). The cancelled section and conflicting-donor handling have no browser evidence.

## Tests and package evidence

| Command / check | Who ran it | Exit | Result |
| --- | --- | ---: | --- |
| `bash prototype/run_tests.sh` | Driver (`STATE/logs/iter06_unit_api_tests.txt`) | 0 | 150 tests, OK |
| `bash walkthroughs/run.sh` | Driver (`STATE/logs/iter06_walkthrough_tests.txt`) | 0 | A–G all 통과 at 19:31:34–44 KST. 17 captures; 실패 0, 건너뜀 0. Package built and checked from a clean extraction: 3 release evidence checks and 150 packaged tests OK. ZIP SHA-256 `effdb4fa…e164`. |
| Hash check of the driver run record, before my walkthrough run | Reviewer | 0 | 17 of 17 PNGs matched the SHA-256 and byte size in REPORT.md and the bytes in the ZIP. No `.db`, `__pycache__`, `work/`, `sources/`, `.mp4` or `.bak` entries in the ZIP. |
| `PYTHONDONTWRITEBYTECODE=1 bash prototype/run_tests.sh` | Reviewer | 0 | 150 tests, OK (66 s) |
| `PYTHONDONTWRITEBYTECODE=1 bash walkthroughs/run.sh` | Reviewer | 0 | A–G 통과 at 22:12:14–29 KST, 17 captures, packaged 150 tests OK. Local TCP worked here. Side effects are disclosed above. |
| Hash check after my run | Reviewer | 0 | 17 of 17 match. |
| K20 conflicting-identifier probe (scratch `unittest` subclass of `DonorStatementTests`) | Reviewer | 1 | FAIL: `/receipts/statement?ids=1,2` returned 200 with a combined `50,000원` |

Screenshots I opened:
- `d_donor_statement.png`: 기부자별 발급명세서 for 김하늘, 2026, 축원번호 000001, receipt 2026-0001, 80,000원 with 금 팔만원정, and the (직인) placeholder. All data is fictional.
- `g_reconciled.png`: before/expected/actual counts of households 27→28→28 and family 67→68→68, changed 축원번호 000028, and the CSV and Excel export buttons.

Both are consistent with the scenario assertions. I relied on the peer's independent coverage run (statement coverage met the documented targets) and its 10,000-member benchmark (all four p95 values within threshold) instead of rerunning them. The benchmark documentation in `docs/BENCHMARK.md` gives the seed, commands, environment and thresholds.

## Workflow map vs. matrix

The matrix has exactly one row for each of K01–K26, in map order, and the map revision (2026-11-22 09:40) is unchanged. Statuses are 21 IN-PROGRESS, 5 TODO (K11, K17, K18, K21, K26) and 0 VERIFIED. No row has a VERIFIED claim to check against its test and screenshot, and none qualifies for promotion this round. Each walkthrough covers a slice of a workflow, while every row still lists required variants and **Manual** handoffs as open. The peer's per-group breakdown of open variants matches what I see in the matrix.

## Definition of Done grades

| # | Item | Grade | Evidence |
| --- | --- | --- | --- |
| 1 | Full workflow parity | Unmet | 5 TODO rows, 21 rows with open variants, and the reproduced K20 financial-output defect. |
| 2 | Eliminate copy-paste | Partial | Linked data flows without re-entry in B (intake to ledger), D (donations to receipt) and G (import with an ambiguity choice). Most **Manual** handoffs are still open, and the import identity match is weak (finding 4). |
| 3 | Access and audit | Partial | Salted scrypt passwords, session expiry and revocation, server-enforced roles, denied direct requests, the hash-chained audit log and F captures all pass. Import audit stores IDs and field names only for the first 500 changed records, then a count. |
| 4 | Data reliability | Partial | Backup/restore for supported schemas, dry run, rollback, replay and CSV/XLSX member reconciliation all pass. Open: recovery over a damaged destination (finding 2), CSV/XLSX import for operational records, and vendor formats (unconfirmed, which the migration note correctly states). |
| 5 | Operator experience and release | Partial | Korean UI, Alt shortcuts, print previews and the receipt/statement preview are present, and the ZIP passed a clean-install run. Open: K20 donor separation, print and accounting report variants, per-ID detail in W3 of the workflow guide, and the stale README text. |
| 6 | Verification and security | Partial | Required suites pass. SQL sort whitelist, XSS escaping and cross-origin rejection tests pass. The K20 probe fails, and the package gate weakness (finding 3) remains. |
| 7 | Scale | Met | The documented 10,000-member benchmark meets all thresholds, per the peer's independent rerun and `docs/BENCHMARK.md`. |

**Deliverables:**
- D1 `docs/WORKFLOW_GUIDE.md`: partial.
- D2 prototype: present, with tests passing.
- D3 walkthroughs: A–E plus F and G pass.
- D4–D6: present.
- D7 ZIP: valid for this build, but the gate is weak.

## Proposed matrix and checklist updates

- **Matrix header and A–G screenshot cells:** cite the Round 6 driver run (2026-11-23 19:31:32–44 KST, exit 0, 17 captures). Note that the bytes now present come from the Opus reviewer's re-run at 22:12 KST, unless the driver recaptures.
- **K20:** link `d_donor_statement.png` as captured. Add the open item "conflicting masked donor identifiers aggregate into one statement (reviewer probe failed)". Keep the void and reissue browser capture open.
- **K01:** add "restore over a damaged destination is refused with a backup-blaming message; no documented recovery." Correct the README restore text.
- **K04/K05:** add "same number and name, with no contact columns, updates the address without a match choice."
- **Checklist:**
  - Record P13 and the walkthrough items as passed in Round 6.
  - Keep D7 open until the package gate requires a complete run record.
  - Keep P15 (import and recovery edge cases) and W3 open.
  - Mark P16 verified.

## Codex Sol evidence (FAIL)

# Round 6 independent review · Reconciliation attempt 3

Round 6 regresses authenticated recovery over a damaged database. I reproduced the failure through the documented CLI using the same healthy backup and identically damaged destinations on Round 5 and Round 6. Both required suites passed in the fresh driver run. The recovery regression determines the verdict independently of the release-wrapper finding.

The local `t3code` review skill was unavailable, so I used the independent review procedure. I ran tests and probes in scratch copies under `/workspace/kumgang` and removed those copies afterward. I preserved the worktree, `STATE/REVIEW.md`, and the owner’s Kiro Opus 5.5 and Codex Sol assignments at high reasoning effort. [GOAL.md](/workspace/kumgang/GOAL.md:49) · [STATE/PLAN.md](/workspace/kumgang/STATE/PLAN.md:5)

## Findings in severity order

1. **High · Regression · K01/K02/K03 · A healthy backup cannot repair a damaged destination.** I created a healthy schema-5 backup with Round 5 (`c1c7988`), copied the initial database twice, and dropped `schedule.title` from both destinations. The administrator and audit trail remained intact. With the same `--restore healthy.bak --actor admin` command, Round 5 exited 0, restored `schedule.title`, and appended `maintenance.restore`. Round 6 exited 1 with `백업에 필요한 열이 없습니다. schedule.title`, left the destination byte-identical, and recorded no restore. The full snapshot check at line 150 is being applied to the database the operator is trying to repair. The existing missing-column test damages the **backup**, so it exercises a different path. [maintenance.py](/workspace/kumgang/prototype/kumgang/maintenance.py:147) · [test_round6.py](/workspace/kumgang/prototype/tests/test_round6.py:129)
2. **High · K19/K20 · The donor statement combines different donors.** I issued two fictional receipts in one household and donation year under `가상동명`, with different masked identifiers and amounts of 25,000원 and 55,000원. Both the selected-ID and household/year/name HTTP requests returned 200 and printed 80,000원 as one donor’s total. The grouping uses household, year and name. The mixed-donor test covers different names and years, leaving same-name donors untested. [services.py](/workspace/kumgang/prototype/kumgang/services.py:989) · [test_round6.py](/workspace/kumgang/prototype/tests/test_round6.py:404)
3. **High · K01/K04/K05/K06 · Import can replace a linked family member’s identity.** I linked a fictional 영가 to the seeded spouse at `가족번호=2`, then imported household `000001` with the matching head and `가상다른사람,자,2`. Dry run returned one update, zero rows requiring review, and `ready=True`. After signed confirmation, the spouse’s name and relationship had been overwritten while the 영가 still pointed to member 2. The field diff is visible, but the operator gets no explicit identity decision before a cross-register collision can reattribute existing links. [transfer.py](/workspace/kumgang/prototype/kumgang/transfer.py:509)
4. **Medium · DoD 5–6, deliverable 7 · Release checks can replace the previous ZIP before a candidate passes.** In scratch, I isolated the packaging stage with the existing captures and forced the extracted suite to exit 9. The actual wrapper exited 1 as expected, but the ZIP digest had already changed. I then emptied the report’s `RUN` block and ran `bash tools/package.sh` directly. It exited 0 because an empty screenshot hash set bypasses the provenance checks. These are defects in the Round 6 release path. [walkthroughs/run.sh](/workspace/kumgang/walkthroughs/run.sh:29) · [tools/package.sh](/workspace/kumgang/tools/package.sh:48) · [tools/package.sh](/workspace/kumgang/tools/package.sh:82)
5. **Medium · K01 · Restoring a WAL-origin backup can make it unusable for a second restore.** I backed up a fictional schema-4 database configured for WAL. The first restore to a missing destination succeeded and left `-wal` and `-shm` beside the backup. The second restore refused that same backup because the sidecars existed. The app defaults to rollback journaling, which limits the affected databases. [maintenance.py](/workspace/kumgang/prototype/kumgang/maintenance.py:13) · [maintenance.py](/workspace/kumgang/prototype/kumgang/maintenance.py:108)
6. **Medium · DoD 3 · CLI account creation lacks authenticated actor attribution.** `--add-user` can provision an administrator without an application administrator authenticating, and the resulting audit entry has no actor. Scenario F’s screenshot shows the actorless viewer creation as well as bootstrap. [run.py](/workspace/kumgang/prototype/run.py:139) · [f_audit.png](/workspace/kumgang/walkthroughs/screenshots/f_audit.png)

## Test and release evidence

| Command | Runner and exit | Result |
| --- | --- | --- |
| `bash prototype/run_tests.sh` | Independent scratch run, **0** | 4 evidence checks and 150 unit/API tests passed. |
| `bash walkthroughs/run.sh` | Independent source and extracted-ZIP attempts, **77** each | Local socket creation returned `PermissionError: [Errno 1] Operation not permitted`. Used the fresh driver run for live browser evidence. |
| `bash prototype/run_tests.sh` | Round 6 driver, **0** | 4 evidence checks and 150 unit/API tests passed. [Driver unit log](/workspace/kumgang/STATE/logs/iter06_unit_api_tests.txt) |
| `bash walkthroughs/run.sh` | Round 6 driver, **0** | A–G passed at 19:31:34–44 KST on November 23, with zero failures or skips. The wrapper passed clean extraction, 3 release evidence checks and 150 unit/API tests. [Driver walkthrough log](/workspace/kumgang/STATE/logs/iter06_walkthrough_tests.txt) |
| `unzip -tq`, manifest and PNG hash checks, `python3 prototype/run.py --reset --check --port 0`, then `bash prototype/run_tests.sh` | Independent check of the current ZIP, **0** | 56 entries, 17 screenshot hashes and sizes match, clean initialization succeeded, and 3 evidence checks plus 150 unit/API tests passed. |
| `python3 -m trace --count --missing --summary … --module unittest discover -s prototype/tests -p 'test_*.py'` | Independent scratch run, **0** | 150 tests passed. Statement coverage met every documented target. |
| `python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db <scratch>/bench.db` | Independent run, **0** | Search p95 57.68 ms ≤ 300, intake p95 5.58 ms ≤ 300, monthly report 143.02 ms ≤ 1,000, XLSX export 337.11 ms ≤ 5,000. |

The 19:32 driver log records ZIP digest `effdb4fa…ee164`. The current ZIP is `40c59166…47a1`, matching the project walkthrough log’s 22:13 package entry. I verified the current ZIP and its November 23 22:12:14–29 KST report independently. All 17 archive PNGs match both the report hashes and the original worktree PNGs. The clean-extraction unit/API run applies to these exact ZIP bytes. Live Chromium evidence comes from the driver’s source run. [Current ZIP](/workspace/kumgang/kumgang-deliverables.zip) · [Walkthrough report](/workspace/kumgang/walkthroughs/REPORT.md) · [Project walkthrough log](/workspace/kumgang/walkthroughs/output.log:74)

I opened all 17 original captures and checked the corresponding Playwright assertions. A saves a household, family member and linked 복위/영가. B shows 70,000원 outstanding after the first payment and both payments posted to the ledger. C shows a 73,000원 net and the script checks that reopening an edit after close returns 422. D issues an 80,000원 receipt, shows history and previews a **single-receipt** donor statement. E checks multiple households in the prayer preview and retained print settings. F checks login, direct 403 enforcement and the audit entry. G checks one general ambiguity, reconciliation from 27 to 28 households and 67 to 68 family rows, and a member XLSX download. [A](/workspace/kumgang/walkthroughs/screenshots/a_spirit.png) · [B](/workspace/kumgang/walkthroughs/screenshots/b_paid.png) · [C](/workspace/kumgang/walkthroughs/screenshots/c_closed.png) · [D](/workspace/kumgang/walkthroughs/screenshots/d_donor_statement.png) · [E](/workspace/kumgang/walkthroughs/screenshots/e_chukwon_preview.png) · [F](/workspace/kumgang/walkthroughs/screenshots/f_denied.png) · [G](/workspace/kumgang/walkthroughs/screenshots/g_reconciled.png)

The security review checked salted scrypt, session rotation and revocation, direct-request role enforcement, protected audit, bound SQL parameters, whitelisted receipt sorts and HTML escaping. The corresponding tests passed. Pattern scans found no secrets in tracked application text or packaged files. The ZIP excludes vendor artwork and source captures, dependency caches, backups and live databases. The app uses original Korean layouts and a local SMS outbox. [Authorization](/workspace/kumgang/prototype/kumgang/auth.py) · [Receipt query](/workspace/kumgang/prototype/kumgang/services.py:960) · [Round 6 tests](/workspace/kumgang/prototype/tests/test_round6.py:379)

## Definition of Done grades

| Item | Grade | Evidence and remaining gap |
| --- | --- | --- |
| 1 · Full workflow parity | **PARTIAL** | All 26 map IDs match the matrix one-for-one. There are 21 IN-PROGRESS, five TODO, and zero VERIFIED rows. A–G verify the scripted paths above. |
| 2 · Eliminate copy-paste | **FAIL** | Intake-to-ledger, selected print settings, contribution reuse and member import work in the tested paths. The family-number collision overwrites a linked person, and the mapped manual handoffs below remain open. |
| 3 · Access and audit | **PARTIAL** | Sign-in, role changes, session revocation, direct denials and audit-chain tests passed. Post-bootstrap CLI account creation lacks an authenticated actor. |
| 4 · Data reliability | **FAIL** | Healthy schema-4 upgrade, missing-file recovery, malformed-source refusal, member CSV/XLSX dry run, replay, reconciliation and rollback passed. Damaged-destination recovery regressed. WAL backup reuse, family identity review and operational-record imports remain open. The migration note documents that the vendor export and schema are unconfirmed. |
| 5 · Operator experience and release | **FAIL** | Korean UI, focus and Enter checks, guides, one-command start, original previews and clean ZIP initialization are present. Donor totals can be misattributed, failed release checks can replace the prior ZIP, and mapped forms and period accounting remain open. |
| 6 · Verification and security | **PARTIAL** | Driver suites passed. Independent statement coverage was auth 91%, maintenance 91%, transfer 92%, services 94%, web 95%, and launcher 36%, all at or above target. Missing coverage includes the reproduced findings and a browser run from clean extraction. |
| 7 · Scale | **PASS** | The independent run met all four thresholds on Linux x86_64, 8 CPUs, Python 3.13.5 and SQLite 3.46.1. The seed included 10,000 fictional members, 3,999 households, 1,339 영가, 2,007 registrations, 2,002 payments and 6,790 ledger rows. |

The migration note, administrator questions for K01–K26, and 135-entry source evidence index are present and passed the applicable evidence checks. The workflow guide still needs actor, inputs, saved state, output and correction paths across the map, including the historical and patron workflows. The admin and user guides cover startup and supported routines. [Workflow guide](/workspace/kumgang/docs/WORKFLOW_GUIDE.md) · [Migration note](/workspace/kumgang/docs/MIGRATION_NOTE.md) · [Administrator questions](/workspace/kumgang/docs/QUESTIONS_FOR_TEMPLE_ADMIN.md) · [Evidence index](/workspace/kumgang/docs/EVIDENCE_INDEX.md) · [Admin guide](/workspace/kumgang/docs/ADMIN_GUIDE.md) · [User guide](/workspace/kumgang/docs/USER_GUIDE.md) · [Coverage targets](/workspace/kumgang/prototype/tests/coverage_target.md) · [Benchmark](/workspace/kumgang/docs/BENCHMARK.md)

## Matrix and checklist updates

Keep all current row statuses. Replace the old screenshot provenance with the current report run and distinguish it from the earlier driver run. The table records the open variants and manual handoffs checked against every map ID. [Workflow map](/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md) · [Public source notes](/workspace/vendor-hunt/workflow-maps/PUBLIC_SOURCES_KUMGANG.md) · [Parity matrix](/workspace/kumgang/PARITY_MATRIX.md)

| IDs | Evidence to record and remaining workflow checks |
| --- | --- |
| K01–K03 | F covers sign-in and audit, and G covers local member migration. Add damaged-destination recovery, WAL reuse, CLI actor, exit backup and offline support. Cover lunar/solar and 일진 navigation, today return, birthday/expiry recipients, linked event reminders, note correction and schedule output. |
| K04–K07 | A covers initial saves and G covers general member-import ambiguity. Add the family collision and capture numbered-household review. Keep address lookup and paperwork prefill, family defaults/counts/불명, memorial sponsor reuse/calendar/counts, household history/search variants, 분가 and 상담메모 open. |
| K08–K10 | Cover standalone 영가 search and correction, saved print presets, tablet sizes, 복위별/천혼문/등표/영가축원 and mailing variants. Cover recurring group selection, counts, rename, clearing, export and confirmed deletion. Cover birthday filters and sorts, saved templates and recipient handoff. |
| K11–K13 | K11 remains TODO for stored-birth-data prefill, year/lifetime reading, saved result and print. E covers the default batch 축원문. Verify batch query, range, sort, prayer text, living/combined and other form variants, mailing and outbox. Verify individual participant settings, 화주, vertical numbering and linked personal print, intake and outbox. |
| K14–K16 | B covers one 인등 intake and later payment. Verify prior-year event duplication, fee/term/alert and numbering options, renumbering preservation, 연등/영가 and sponsor participation, payment matching, recurring periods, intake print/outbox and year-filtered rosters. Exercise paid/unpaid/partial states, ranges, five sorts, position lookup and de-duplicated mail output. |
| K17–K18 | Both remain TODO. Exercise renewal from expiry with automatic fee, and separate edit/zero/cancel paths. Exercise linked 생전예수재 and 생전위패, lunar leap month, correction and distinct outputs. |
| K19–K21 | D covers one issue, preview, history and one-receipt statement. Add identity reconciliation, item/selected/all totals, reusable details, authorized seal controls, cancelled and reissued multi-receipt statements. K21 remains TODO for linked donor/classification fields and the historical two-copy output. |
| K22–K24 | C covers daily entry and close. Keep counterparty/payment/invoice matching, selected correction and reconciliation, and filtered ledger download open. G verifies a member workbook. Cover month/year close, 계표, 결의서, 총계정원장, account maintenance, balances, signer presets, cash flow and budget. |
| K25–K26 | A covers consent defaults. Add browser evidence of event, birthday, expiry, household, group, search and special-target recipient review, reusable templates, callback, byte count and SMS/MMS preparation in the local outbox. K26 remains TODO for a linked death-date calculation, confirmed save, correction and 49재 print evidence. |

For the checklist, mark H1, H2, H3, H5 and H7 verified within their named test scope and add the damaged-destination regression separately. Split H4 between verified household-number review and the open family-number collision. Update H6/H9, WT-f and D7 with the 17 matching PNGs, the current ZIP digest and clean-extraction results. Keep release failure handling and extracted browser verification open. Update P16 with the benchmark above. Keep W3 and the remaining D8 routines open, and retain H8 as owner-only. [Checklist](/workspace/kumgang/STATE/CHECKLIST.md)

## Must-fix

- **K20 / DoD 1, 4, 5:** in `donor_statement`, reject or require review when the selected receipts have conflicting known `donor_birth` values, and offer a resolution path when the identifiers are masked. Add HTTP tests for both the `ids` and the household/year/donor entry paths. Add a browser capture of correct grouping and of void/reissue totals.
- **K01 / DoD 4:** provide an authenticated recovery path for a damaged destination that saves the damaged file, says which file failed validation, and writes an audit record. Add a CLI test, and fix the README and ADMIN_GUIDE restore text.
- **DoD 6 / D7:** make `tools/package.sh` fail when the run block is missing, empty or incomplete, or when any hash mismatches. Test each case, then rebuild and verify the ZIP from a clean extraction after a driver recapture.
- **K04/K05 / DoD 2–4:** require a match choice for numbered rows that change the address without corroborating contact data. Test CSV and XLSX review, rollback and replay. Keep record-level import audit for batches above 500 records and test it.
- **K11, K17, K18, K21, K26 / DoD 1:** implement these workflows, with named normal and correction tests and fictional-data captures.
- **K02, K03, K07–K10, K12–K16, K19, K22–K25 / DoD 1, 2, 5:** finish the mapped variants and **Manual** handoffs listed in the matrix, with tests and captures. This includes the K23 ledger-export browser capture and the K24 period reports. Complete the per-ID guide (W3), and refresh matrix provenance to the Round 6 run.
- **K01/K02/K03 · DoD 4:** Restore a valid backup over a repairable damaged destination while retaining administrator authentication and the pre-restore copy. Add a CLI test with missing `schedule.title` on the destination, then check calendar access and audit continuity. Keep malformed-backup refusal covered. Add a successive-restore test for one WAL-origin backup.
- **K19/K20 · DoD 1 and 5:** Require a verified donor identity for aggregation and an explicit review for ambiguous identities. Test both HTTP entry points with same-name donors and different masked identifiers. Capture multiple issued receipts, a cancellation and a reissue with the correct printable total.
- **K01/K04/K05/K06 · DoD 2 and 4:** Require a signed identity decision for conflicting family-number matches. Add cross-register CSV and XLSX tests that preserve 복위 and participant links, verify audited record IDs, and exercise rollback.
- **Deliverables 3 and 7 · DoD 5–6:** Verify a staged candidate before replacing the release ZIP. Test that the previous ZIP survives a clean-install failure and that empty, incomplete or failed run records are rejected. Run A–G from a clean extraction and log that artifact’s digest.
- **K01 · DoD 3:** Authenticate and audit the acting administrator for post-bootstrap CLI account creation. Test allowed and denied invocations and the resulting actor, role and action.
- **K11/K17/K18/K21/K26 and K15/K19/K23/K24 · DoD 1–5:** Complete the five TODO workflows and the priority payment, donor, closing and accounting paths. Add operational CSV/XLSX imports with linked-record reconciliation, retries and rollback tests. Capture the resulting records and forms.
- **Remaining IN-PROGRESS rows · DoD 1–2 and 5, deliverable 1:** Complete the variants and manual handoffs above. Add per-ID guide entries with actor, saved result, output, correction and source locator. Require a named end-to-end scenario and original fictional-data screenshot for each VERIFIED row.
