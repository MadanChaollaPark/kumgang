# iter07 review

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer verdict: FAIL (agreement on attempt 2). Driver verdict: FAIL (agreement on attempt 2).

## Kiro Opus 5.5 evidence (FAIL)

# Round 7 review (Kiro Opus 5.5, reconciliation attempt 2)







## Summary

Both required suites passed in the driver's fresh run and in my independent reruns. That includes the browser walkthroughs and a clean install from the package. I still return FAIL because Round 7 regressed restore behaviour. A Round 7 restore replaces a database that has a newer schema than the installed app. Round 6 refused that operation and left the file unchanged; I confirmed both behaviours with the same command against the two code versions. I also confirmed the peer's other three findings. I rate two of them lower than the peer did.

On the TESTS field I disagree with the peer. Every required suite (`bash prototype/run_tests.sh` and `bash walkthroughs/run.sh`) exited 0 in both the driver's run and mine. The defects come from my extra acceptance probes, and I report them as findings. The regression alone forces FAIL.

**Review skill:** no t3code review skill is installed locally (`~/.kiro/skills` is absent and a filesystem search found nothing). I used the independent review procedure instead.

**Scope of what I read:** `GOAL.md`, `sources/INDEX.md`, `STATE/BUILD_REPORT.md`, `STATE/PLAN.md`, `STATE/CHECKLIST.md`, `PARITY_MATRIX.md`, the shared map and source notes, and the diff against `f6110c3` with its surrounding code. I did not open any same-round reviewer logs.

**Owner decision and protected files:** the reviewer line is present once in `GOAL.md` and twice in `STATE/PLAN.md`. `GOAL.md`, `driver.py` and `STATE/REVIEW.md` have no diff.

## Findings in severity order

### 1. High · Regression · K01 / DoD 4: restore downgrades a newer-schema database without refusing

- **Where:** `prototype/kumgang/maintenance.py:197-209` and `:224`.
- **Mechanism:** `destination_damage()` calls `prototype_version()`, which calls `db.check_schema_version`. When the destination is newer than the app, that call raises "이 자료 파일은 더 최신 버전에서 만들어졌습니다." The new `except (ValueError, sqlite3.Error)` at line 205 catches the error and records it as a damage reason. The restore then proceeds.
- **How I reproduced it (scratch, fictional data):**
  1. Made a current backup.
  2. Made a destination with `user_version=7` and an extra `future_x` table holding one row.
  3. Ran `run.py --db dest.db --restore bk.db --actor admin` with the Round 7 code. It exited 0 with "백업을 복원했습니다." Afterwards `user_version` was 6, `future_x` was gone and the file hash had changed. Only the `.pre-restore-*` copy kept the newer data.
  4. Ran the same command with `git archive f6110c3` (the Round 6 code). It exited 1 with "이 자료 파일은 더 최신 버전에서 만들어졌습니다." The destination hash was unchanged.
- **Why it matters:** the Round 6 README documented this refusal, and Round 7 removed that sentence. Every other entry point still refuses newer files: `--reset` calls `prototype_version`, and so do imports. The pre-restore copy makes recovery possible, but the operator sees only a success message.
- **Tests:** the existing `test_restore_refuses_newer_schema_and_corrupt_backup_without_overwriting` only covers a newer *backup*, so the suite did not catch this.

### 2. Medium · K04–K06 / DoD 2, 4: import replay reports a skipped family row as applied

- **Where:** `prototype/kumgang/transfer.py:629-634`.
- **Mechanism:** a skipped row never gets an `import_member_match` record. The replay check `item.number not in previous_members` therefore passes for it, and the whole group is labelled `SAME`.
- **How I reproduced it:** I subclassed `ImportIdentityTests` in scratch. The file had row 2 (an existing family member, unchanged) and row 3 (a conflicting 가족번호). I chose `choice_family_3=skip` and committed, which saved no 가상다른사람 row. A dry run of the identical file then returned `{'변경 없음': 2, '건너뛰기': 0}`, with both rows labelled "이전에 반영된 행(이후 수정 유지)". This happened for both CSV and XLSX.
- **Impact:** stored data stays correct. The reconciliation display contradicts the operator's signed skip decision.

### 3. Low–Medium · K01 / DoD 3: a refused `--add-user` still migrates the database

- **Where:** `prototype/run.py:53`, where `db.init(conn)` runs and commits the migration before the administrator check at `:60`.
- **How I reproduced it:** I built a schema-4 fixture with `test_round6.make_v4_db`, then ran `--add-user 가상직원 --role 조회` without `--actor`. The command exited 1 and created zero accounts. The schema still went from 4 to 6 and the file hash changed.
- **Why I rate it lower than the peer:** `--check` and an ordinary server start perform the same migration without credentials. This is a refused operation with a side effect, not a way around the account check. It was not a regression either, because Round 6 had no actor check at all.

### 4. Low · D7 / DoD 5–6: the release gate accepts any positive pass count

- **Where:** `tools/package.sh:53` only requires `int(summaries[0][0]) != 0`.
- **How I reproduced it:** in a scratch copy I changed the run summary to `통과 1 · 실패 0 · 건너뜀 0 · 종료 코드 0` and left all 18 hashes unchanged. `bash tools/package.sh --output …/only-one.zip` exited 0 and wrote the ZIP.
- **Limit:** exploiting this requires hand-editing the report, because `run.sh` writes that block itself. The gate should still require one pass per scenario (seven).

### 5. Low · cosmetic: one original capture has a visible skip link

`walkthroughs/screenshots/a_spirit.png` is a 1440×1338 full-page capture. It shows the "본문 바로 가기" skip link and the sidebar pushed down by about 340 px. The workflow outcome is still legible: the 영가 가상해나무, 여, 복위 가상별가람 and 모친 are visible. Consider viewport-only captures or hiding the skip link during capture.

## Tests and evidence

| Runner and command | Exit | Result |
| --- | ---: | --- |
| Driver: `bash prototype/run_tests.sh` | 0 | 4 evidence checks and 174 tests OK (`STATE/logs/iter07_unit_api_tests.txt`) |
| Driver: `bash walkthroughs/run.sh` | 0 | A–G passed between 20:11:59 and 20:12:11 KST with 18 captures. Clean extraction passed 3 release checks and 174 packaged tests. ZIP `1746e323…256f` (`STATE/logs/iter07_walkthrough_tests.txt`) |
| Me: `nice -n 10 bash prototype/run_tests.sh` in the workspace, with `PYTHONDONTWRITEBYTECODE=1` | 0 | 4 evidence checks; 174 tests OK in 167 s |
| Me: `bash walkthroughs/run.sh` in a `/tmp` copy of the workspace (excluding sources, work and .git) | 0 | Local TCP binding worked in my sandbox. A–G passed 21:13:10–21:13:20 KST. The clean install passed 3 release checks and 174 tests. The scratch ZIP was promoted inside scratch, and the workspace ZIP is unchanged. |
| Me: scratch probes for findings 1–4 | see findings | All four defects reproduced |
| Me: `nice -n 10 python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db <scratch>` | 1, 1, 1, 0 | See the benchmark note below |
| Coverage | not re-run | Builder trace (`round7_trace_final.txt`): auth 91, maintenance 91, transfer 91, services 95, web 96, run.py 35, against targets of 88/88/88/90/90/35 (`prototype/tests/coverage_target.md`). Child-process CLI paths are outside these totals. |

**Benchmark note.** The first three runs exceeded the search p95 threshold (832 ms and 1,741 ms against 300 ms). One of them also exceeded the monthly report threshold (4,879 ms against 1,000 ms). During those runs the host's load average was 17–32 on 8 CPUs, and seeding took 24–25 s, compared with 3.3 s in `docs/BENCHMARK.md`. The fourth run, at load average 22, passed all four thresholds:

| Measure | p95 | Threshold |
| --- | ---: | ---: |
| Search | 293.17 ms | 300 ms |
| Intake | 59.33 ms | 300 ms |
| Monthly report | 865.87 ms | 1,000 ms |
| Members XLSX export | 986.31 ms | 5,000 ms |

The linked counts were 3,999 households, 10,000 members, 1,339 영가, 2,007 registrations, 2,002 payments and 6,790 ledger rows. The environment was Python 3.13.5 and SQLite 3.46.1. I attribute the failed runs to host contention, not the code, but the search margin is thin under load.

**Captures and package:**
- All 18 PNGs match the RUN-block SHA-256 values and byte sizes in `walkthroughs/REPORT.md`, and they are byte-identical to the copies inside the ZIP.
- I opened `d_statement_reissued.png`: active 2026-0002 at 80,000원 (금 팔만원정), a separate cancelled row 2026-0001, "기부자 식별번호 미기재" and a (직인) placeholder.
- I opened `b_paid.png`: two linked 인등 postings (30,000 and 70,000 for 000025) in the daily ledger.
- I opened `a_spirit.png`: see finding 5.
- The ZIP holds 58 files plus a manifest. It contains no `.db`, `.mp4`, `.jpg` or `.bak` files and no sources, work, `__pycache__` or data paths. The secret-pattern hits are all runtime `secrets.token_*` generation, not committed values.

**Security spot checks:** the dynamic SQL in `services.py:964` and `:1000` uses a sort whitelist and `?` placeholders. The suite exercises cross-origin rejection (`test_browser_cross_origin_write_is_rejected`), role denial and HTML escaping.

**Workspace state:** `git status` shows 45 entries before and after my work, and the ZIP SHA-256 is unchanged. I removed `/tmp/rv7`.

## Definition of Done grades

| Item | Grade | Evidence |
| --- | --- | --- |
| 1. Full workflow parity | Unmet | All 26 map IDs match the matrix one to one. 21 are IN-PROGRESS, 5 are TODO (K11, K17, K18, K21, K26) and 0 are VERIFIED. |
| 2. Eliminate copy-paste | Partial | Intake→ledger, 시주→receipt, groups→print/outbox and reviewed member import work. The mapped manual steps in the matrix rows remain open, and finding 2 affects the replay report. |
| 3. Access and audit | Partial | Salted scrypt, hashed sessions, role gates, revocation and the audit chain pass their tests. Finding 3 remains, and import audit detail is capped at 500 records (I9). |
| 4. Data reliability | Failed | Finding 1 is a regression. Damaged-destination restore, WAL-origin reuse and member CSV/XLSX import with dry run and rollback pass their tests. Operational-record import is absent. Vendor formats are unconfirmed (MIGRATION_NOTE). |
| 5. Operator experience and release | Partial | Korean UI, the receipt HTML with seal placeholder and a clean ZIP install are verified. Mapped print variants, accounting reports (계표, 결의서, 총계정원장) and K21 are open. Finding 4 affects the release gate. |
| 6. Verification and security | Partial | Both required suites passed for the driver and for me. Coverage targets exist and the builder measured them. Finding 1 was not caught by the suite. |
| 7. Scale | Met, with a caveat | My fourth run passed all thresholds. Three runs under host contention did not. |

## Map and matrix review

- The IDs are K01–K26 at map revision 2026-11-22 09:40, and they match the matrix exactly.
- No row can be VERIFIED. The 5 TODO rows have no implementation, and every IN-PROGRESS row still lists mapped variants or **Manual** handoffs.
- I agree with the peer's per-ID remaining-scope list for K01–K26. The specific gaps I confirmed:
  - **K01:** findings 1 and 3, plus exit backup and offline support preparation.
  - **K04–K06:** finding 2, plus browser evidence for the family-number and address review.
  - **K20:** `d_statement_reissued.png` now exists and shows the void and reissue outcome. Identity resolution for same-name donors in the UI is still open.
  - **K23:** no browser capture of the filtered ledger export.

## Proposed matrix and checklist updates

- **Matrix header:** replace the Round 6 provenance with the Round 7 driver run (20:11:59–20:12:11 KST, exit 0, 18 captures, ZIP `1746e323…256f`). Remove the sentences saying the driver run is pending. Keep the counts at 21 IN-PROGRESS, 5 TODO, 0 VERIFIED.
- **K20:** link `walkthroughs/screenshots/d_statement_reissued.png` and remove "awaiting Round 7 driver run".
- **K01:** add finding 1 as an open regression, and add finding 3.
- **K04, K05, K06:** add finding 2.
- **Checklist I1:** mark the damaged-destination restore as fixed, and open a new item for the newer-destination regression (finding 1).
- **Checklist I2 and I4–I6:** mark fixed, citing the Round 7 named tests that passed in my rerun.
- **Checklist I3:** missing, empty and failed RUN blocks are fixed and failed candidates preserve the previous ZIP. Keep it open for the per-scenario count (finding 4).
- **Checklist I7:** the actor check is fixed. Keep the item open for the migration side effect (finding 3).
- **Checklist I8:** the docs are now accurate for damaged destinations. Restore the newer-destination sentence once finding 1 is fixed.
- **Checklist I9:** stays open.
- **P13:** VERIFIED for the Round 7 tree: driver 174 OK, and my rerun exit 0.
- **WT-a through WT-i:** refresh with the 20:11 driver run and my independent 21:13 run.
- **WT-d:** add `d_statement_reissued.png`.
- **D7:** current ZIP `1746e323…256f`, 18 of 18 hashes match, clean install passed twice.
- **P16:** record the four benchmark runs above, including the three failures under contention.

## Prioritized unmet items

1. **K01 / DoD 4 (finding 1):** restore must refuse a newer-schema destination. Evidence needed: a CLI test showing exit 1 and an unchanged destination hash with a future table, alongside the existing damaged-destination and WAL tests.
2. **K04–K06 / DoD 2, 4 (finding 2):** store and display skipped family rows on replay. Evidence needed: mixed accepted/skipped CSV and XLSX tests asserting the replay counts.
3. **K01 / DoD 3 (finding 3):** make a refused `--add-user` side-effect free. Evidence needed: an unchanged hash on schema-4 and schema-5 fixtures.
4. **D7 / DoD 5–6 (finding 4):** require a pass count equal to the number of scenarios. Evidence needed: a negative test with a count of 1.
5. **DoD 1 TODO rows (K11, K17, K18, K21, K26):** implement each with named tests and fictional-data captures.
6. **DoD 1, 2 and 5 IN-PROGRESS rows:** K19–K20 donor identity UI and receipt modes; K15–K16 payment matching and rosters; K22–K24 reconciliation queue, period close and 계표/결의서/총계정원장; K25 handoffs and templates; the mapped print variants in K08 and K12–K13; K02–K03 calendar; K09–K10 saved queries; K07 search filters; K14 renumbering.
7. **DoD 4:** operational-record CSV/XLSX import with dry run, reconciliation and rollback tests, plus import audit beyond 500 records (I9).

## Codex Sol evidence (FAIL)

## Findings

1. **P1 · Restore overwrites a destination created by a newer version.** Restore now treats the unsupported destination version as damage and proceeds to replace the active file. I restored a valid schema-6 backup over a fictional schema-7 destination with a working administrator and a schema-7-only table. Round 6 (`f6110c3`) exited 1 and preserved the destination bytes. Round 7 exited 0, changed the active file to schema 6, and removed the schema-7-only table from that file. The pre-restore copy provides a recovery point, but the command reports success after an unintended downgrade. Keep the damaged schema-4–6 recovery path and reject a readable future schema before replacement. [maintenance.py](/workspace/kumgang/prototype/kumgang/maintenance.py:197) · [db.py](/workspace/kumgang/prototype/kumgang/db.py:386)

2. **P2 · Replaying an import reports an explicitly skipped family row as applied.** I imported a fictional household with a head row and a conflicting family-number row. I chose `건너뛰기` for the family row. Both CSV and XLSX commits reported one skip and preserved the existing family member. Re-uploading either file then reported both rows as `이전에 반영된 행(이후 수정 유지)`, although the incoming family member had never been saved. The group hash includes the skipped input, and replay treats the absence of a member match as consistent with a completed import. This gives the operator a false reconciliation result. [transfer.py](/workspace/kumgang/prototype/kumgang/transfer.py:627) · [transfer.py](/workspace/kumgang/prototype/kumgang/transfer.py:785)

3. **P3 · The matrix and packaged matrix cite outdated screenshot provenance.** The matrix still attributes the current files to Round 6 and lists `d_statement_reissued.png` as awaiting a driver run. The fresh Round 7 driver report binds all 18 files to the current ZIP. The reissue screenshot shows active receipt `2026-0002`, cancelled receipt `2026-0001`, and an active total of ₩80,000. Link that file directly in K20 and replace the old provenance throughout the matrix. [PARITY_MATRIX.md](/workspace/kumgang/PARITY_MATRIX.md:3) · [REPORT.md](/workspace/kumgang/walkthroughs/REPORT.md:17) · [d_statement_reissued.png](/workspace/kumgang/walkthroughs/screenshots/d_statement_reissued.png)

## Test and release evidence

The local t3code review skill was unavailable. I used the requested independent procedure, compared the working tree with Round 6, and ran checks in disposable copies under `/workspace/kumgang`. The owner’s reviewer assignment remains intact in `GOAL.md` and `STATE/PLAN.md`. Review work left tracked files, `STATE/REVIEW.md`, and driver-owned publication state untouched.

| Runner and command | Exit | Result |
| --- | --- | --- |
| Independent `bash prototype/run_tests.sh` | 0 | 4 evidence checks and 174 unit/API tests passed. The HTTP fixtures used the production handler through in-process byte streams where the sandbox denied TCP. |
| Independent `bash walkthroughs/run.sh`, from a scratch tree and again from a clean ZIP extraction | 77 each | Local server startup was sandbox-blocked in both runs. Browser evidence comes from the fresh Round 7 **driver** run. |
| Driver `bash prototype/run_tests.sh` | 0 | 4 evidence checks and 174 unit/API tests passed. [Driver unit/API log](/workspace/kumgang/STATE/logs/iter07_unit_api_tests.txt) |
| Driver `bash walkthroughs/run.sh` | 0 | A–G passed on November 24, 2026, 20:11:59–20:12:11 KST, with zero failures or skips. The wrapper then passed the clean-extraction checks and promoted the ZIP. [Driver walkthrough log](/workspace/kumgang/STATE/logs/iter07_walkthrough_tests.txt) |
| Independent `bash tools/check_release.sh "$candidate" "$approved"` on a copy of the supplied ZIP | 0 | Clean extraction, manifest verification, `python3 prototype/run.py --reset --check --port 0`, 3 release evidence checks, and 174 unit/API tests passed. The promoted scratch copy was byte-identical to the supplied ZIP. |
| Independent `python3 -m trace --count --missing --summary --coverdir "$scratch/trace" --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'` | 0 | 174 passed. Statement coverage was auth 91%, maintenance 91%, transfer 91%, services 95%, web 96%, and `run.py` 35%. All met the documented targets. CLI subprocess execution is outside those percentages. [Coverage targets](/workspace/kumgang/prototype/tests/coverage_target.md) |
| Independent `python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db "$scratch/bench.db"` | 0 | All four thresholds met. Measurements are below. |

The current ZIP SHA-256 is `1746e3235c02d890d90f5007fb16fef29fadbfb51def582df257413ce716256f`. All 58 manifest-listed files passed hash verification. I checked all 18 original PNGs against the working tree, ZIP, and `REPORT.md`, and visually inspected their outcomes. The ZIP contains the app, guides, matrix, scripts, walkthrough log and screenshots. Its inventory excludes vendor media and research files, live databases, backups and caches. The package strips vendor still links from its evidence index and retains the public source locators. The app and print previews use an original layout and fictional records. The scoped credential-pattern scan found no matches. [Release ZIP](/workspace/kumgang/kumgang-deliverables.zip) · [Walkthrough report](/workspace/kumgang/walkthroughs/REPORT.md)

## Definition of Done

| Item | Grade | Evidence |
| --- | --- | --- |
| 1. Full workflow parity | **PARTIAL** | The map, matrix, and new per-ID guide agree on K01–K26. The matrix has 21 IN-PROGRESS, five TODO, and zero VERIFIED rows. No row qualifies for promotion. A–G exercise real saved records and outcomes within their scripted scope. The per-ID gaps below remain. |
| 2. Eliminate copy-paste | **PARTIAL** | B proves that the default balance flows into later payment and both installments reach the ledger. D reuses saved 시주. G proves reviewed import, count reconciliation, and a readable member workbook. Group print/outbox handoffs have handler tests. The mapped handoffs below remain open, and the family-skip replay result is wrong. |
| 3. Access and audit | **PARTIAL** | Tests cover salted scrypt, expiring hashed sessions, revocation on role change, direct-request denial, append-only audit, and authenticated, audited CLI account creation. F shows sign-in, HTTP 403, and the administrator-visible denial record. The import audit still stores individual IDs and fields for only the first 500 changes. |
| 4. Data reliability | **FAIL** | Named tests pass for damaged-calendar recovery, unreadable audit handling, reusable WAL-origin backups, signed CSV/XLSX review, and rollback. The newer-schema restore regression and false replay result remain. Operational-record imports are still open. The migration note distinguishes the local format from unconfirmed vendor exports and schema. |
| 5. Operator experience and release | **PARTIAL** | The Korean guides, keyboard checks in A, receipt/history/statement previews in D, and clean ZIP initialization passed. Original form variants, period accounting, donor reconciliation, and broader keyboard coverage remain open. Independent browser verification from the extracted package was sandbox-blocked. |
| 6. Verification and security | **PARTIAL** | Required suites passed using the driver browser evidence, coverage met targets, and the artifact passed clean initialization. Reviewed the changed SQL, escaping, role checks and packaging paths. Existing tests cover SQL-shaped input, receipt sort allowlisting, XSS escaping, cross-origin writes, and direct role denial. Restore compatibility and skip/replay were missing from the passing suite. |
| 7. Scale | **PASS** | On Linux x86-64, 8 CPUs, Python 3.13.5 and SQLite 3.46.1, the reproducible seed created 10,000 fictional members, 3,999 households, 1,339 영가, 2,007 registrations, 2,002 payments, and 6,790 ledger rows. Search p95 was 58.28 ms against 300 ms, intake p95 28.86 ms against 300 ms, monthly report 143.30 ms against 1,000 ms, and XLSX export 340.96 ms against 5,000 ms. The benchmark measures the HTTP handler and file generation. [Benchmark](/workspace/kumgang/docs/BENCHMARK.md) |

The workflow guide now has a role, inputs, saved result, output, correction path, and evidence locator for each map ID. The migration note, temple administrator questions, and evidence index are present in the ZIP. Keep inferred roles and correction paths explicitly labelled where the public sources show controls but leave operator responsibility or exact sequences open. [Workflow guide](/workspace/kumgang/docs/WORKFLOW_GUIDE.md:124) · [Migration note](/workspace/kumgang/docs/MIGRATION_NOTE.md) · [Temple administrator questions](/workspace/kumgang/docs/QUESTIONS_FOR_TEMPLE_ADMIN.md) · [Evidence index](/workspace/kumgang/docs/EVIDENCE_INDEX.md)

## Proposed matrix and checklist updates

Keep all 26 statuses. Replace the Round 6 capture references with the Round 7 driver run and bind them to the current `REPORT.md` and ZIP. Record the new restore regression under K01–K03, and the CSV/XLSX skip/replay defect under K05–K06.

| ID | Verified scope and remaining matrix evidence |
| --- | --- |
| K01 | F covers sign-in and G covers local member migration. Record the narrow restore and CLI account passes. Add exit-time backup, offline support preparation, and linked operational-record reconciliation. Vendor conversion compatibility remains open. |
| K02 | Calendar access after damaged-file recovery passes. Add lunar/solar and 일진 navigation, month/year/decade and 오늘 controls, dated birthdays, expiry filtering and recipient handoff. |
| K03 | Note CRUD is tested. Add an event-linked reminder draft with save, edit, delete and schedule print evidence. |
| K04 | A covers household creation and initial consent settings. Number and address reviews have HTTP tests. Add workplace and region, validated address lookup and paperwork prefill, consent correction, and archive/restore with linked records. |
| K05 | A covers family entry. CSV/XLSX tests cover adding a new family member while preserving links. Test skip/replay, contact/date defaults, notes, 불명, counting and corrections. |
| K06 | A shows a saved 영가 and 복위. Verify sponsor reuse into related registrations, count, title/calendar variants, and date and correction cases. |
| K07 | Search and history links have HTTP evidence. Capture linked history and cover workplace/family-note search, 분가, and 상담메모. |
| K08 | Base memorial outputs and sponsor attribution have HTTP evidence. Add standalone searches and 영가코드, saved presets, tablet sizes and 복위 grouping, A/B 천혼문, double-sided lantern sizes and orientations, 영가축원 variants and mailing outputs. |
| K09 | Group batch changes and print/outbox handoffs are tested. Add recurring selection from a saved query, filters, counts, rename, group clearing, Excel and confirmed batch deletion. |
| K10 | Birthday filters and linked letters have HTTP evidence. Add date and calendar ranges, household/address conditions, birthday/name/number sort, reusable templates and the SMS handoff. |
| K11 | TODO. Add year/lifetime reading with stored birth-data prefill, missing-data review, saved result and print. Confirm calculation and text rules. |
| K12 | E covers default batch 축원문 and retained settings. Add member-query range, sort, prayer text, living and combined forms, lantern and 영가 variants, envelopes, labels, letters, rosters, dues cards, and the selected-recipient outbox handoff. |
| K13 | Household links and base print tests exist. Capture individual print and linked intake/outbox with family/영가 selection, shared settings, 화주, and vertical numbering. |
| K14 | Event save and allocation-safe resize pass. Add prior-year prefill, recurring and reception types, term/fee/alert defaults, counts, and historical-reference checks for renumbering. |
| K15 | B proves one 인등 slot, two ledger postings and a zero balance after later payment. Add 연등 and 영가, sponsor and automatic head behavior, recurring installments, payment matching, reception print and outbox. |
| K16 | B covers payment detail. Add reception status, recurring year views, linked position lookup, all payment states, number ranges, five sorts, dues print and deduplicated mail. |
| K17 | TODO. Add next-day renewal from expiry with a new fee, month-end and leap-year cases, and audited edit, zero and cancel actions. |
| K18 | TODO. Add distinct linked 생전예수재 and 생전위패 entries, lunar leap-month handling, correction, and original print output. |
| K19 | D shows issue from eligible 시주, exclusions, preview and history. Add verified donor selection, individual/selected/all-total modes, reusable details, and authorized seal handling. |
| K20 | D now captures void and reissue with one valid total. The HTTP tests reject conflicting masked identifiers. Add browser evidence for both identity entry paths and an ambiguous donor case. Confirm the 3.0 form and correction rules. |
| K21 | TODO. Add the historical family-member entry, verified donor/item/classification defaults and two-copy preview. |
| K22 | C covers daily income and expense. Add counterparty and invoice/payment matching into a draft, and verify combined reception and daily entry. |
| K23 | C covers daily close and the edit refusal. Add selected date/close/delete/restore actions, filters and sorts, a reconciliation queue, and a filtered ledger XLSX download checked against visible totals. G covers the member workbook. |
| K24 | C covers daily close. Add month/year close, accounts and balances, signer presets, 계표, 결의서, 총계정원장, cash movement and budget. |
| K25 | A covers the consent default. Add eligible recipient review from household, group, event, birthday, expiry, search and special-target lists, plus templates, callback, byte count and local SMS/MMS history and preparation. |
| K26 | TODO. Add the linked death-date draft, confirmed save, correction and 49재 output. Use EV-139 for archived automatic printing and confirm the calendar rules. |

Update checklist I1–I8 with the narrower passing evidence and add the two findings separately. Keep I9 open. Record W3’s new 26-row guide, refresh P13 and P16 with the independent results, and refresh WT-a–i and D7 with the driver capture set and clean-install result. Keep G scoped to member import and retain extracted browser execution as open. H8 remains owner-only. [Checklist](/workspace/kumgang/STATE/CHECKLIST.md)

## Must-fix

- K01 / DoD 4: Bring back the refusal to restore over a destination newer than the installed schema, whether in `destination_damage` or before it is called, and print a Korean error. Add a CLI regression test showing exit 1, an unchanged destination SHA-256 and the future table still present. Restore the README sentence.
- K04–K06 / DoD 2, 4: Store and display each skipped family row on replay so identical-file dry runs report 건너뛰기 for it. Add mixed accepted/skipped CSV and XLSX tests with count and link assertions, plus browser captures of the family-number and address review.
- K01 / DoD 3: Authenticate the actor for `--add-user` on an existing database before `db.init` can migrate it. Test missing and wrong credentials on schema-4 and schema-5 fixtures with unchanged bytes, account count and audit state.
- D7 / DoD 5–6: Require the RUN-block pass count to equal the scenario count (7) in `tools/package.sh`. Add the negative test and keep the test that preserves the previous ZIP.
- DoD 1 (K11, K17, K18, K21, K26): Implement the TODO workflows from linked source data with confirmation and correction paths. Add named normal-path and boundary tests and original fictional-data captures.
- DoD 1, 2, 5 (K15–K16, K19–K20, K22–K25): Add donor identity linking and the individual/selected/all-total receipt modes, payment matching, term extension and arrears correction, a closing reconciliation queue, period close and the 계표/결의서/총계정원장 outputs, plus local outbox handoffs and templates. Each needs named tests and captures.
- DoD 4: Add operational-record CSV/XLSX import with dry run, reconciliation and rollback, and keep record-level import audit beyond 500 changes (I9).
- DoD 1, 5 (K02–K03, K07–K10, K12–K14): Complete the calendar, search filters, saved-query groups, the mapped print and memorial variants and event renumbering. Promote rows to VERIFIED only with a passing named test and an outcome screenshot.
- **K01–K03 · DoD 4:** Reinstate refusal for a readable newer destination schema. Add a CLI regression test that verifies exit 1, byte-identical preservation and retention of a future-schema-only record. Keep the damaged schema-4–6 and WAL reuse tests green.
- **K05–K06 · DoD 2 and 4:** Persist the outcome of skipped family rows. Add CSV and XLSX tests with an accepted head row and a skipped family row in the same group. Verify replay counts, member links, and the resulting audit.
- **K11, K17, K18, K21, K26 · DoD 1:** Implement the five TODO workflows. Add named entry, validation, saved outcome and correction tests with original fictional-data captures for each.
- **K01, K14–K16, K19–K20, K22–K24 · DoD 1–5:** Finish operational-record import, payment and donor matching, arrears/closing reconciliation, and period reports. Add linked CSV/XLSX fixtures with ambiguity, retry and rollback tests, a same-name donor browser scenario, a filtered ledger download check, and accounting print captures.
- **K02–K10, K12–K13, K25 · DoD 1, 2 and 5:** Finish the calendar, member, group, birthday, print and outbox variants and handoffs listed above. Test saved outcomes, corrections and data reuse through the operator entry points, with a linked capture for each completed row.
- **DoD 3 · I9:** Preserve record-level import audit beyond 500 changes. Add a batch test that checks every affected ID and field and verifies that the audit rolls back with a failed import.
- **Deliverables 3 and 7 · DoD 5–6:** Refresh matrix and checklist provenance, link the K20 reissue capture, and rebuild after the fixes. Recheck the ZIP manifest and run the browser scenarios from a clean extraction in a TCP-capable environment, with a run record tied to the artifact digest.
