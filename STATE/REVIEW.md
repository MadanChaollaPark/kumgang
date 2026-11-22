# iter03 review

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer verdict: FAIL (agreement on attempt 2). Driver verdict: FAIL (agreement on attempt 2).

## Kiro Opus 5.5 evidence (FAIL)

Running the browser suite on a scratch copy so screenshots under review stay intact.




# Round 3 review: Kiro Opus 5.5, reconciliation attempt 2

**Skill availability:** The local t3code review skill is not installed. There is no `~/.kiro/skills`, and a filesystem search for `t3code` found nothing. I used the independent review procedure in the prompt instead.

**Owner decision:** The reviewer assignment (Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, owner decision 2026-11-21) is unchanged at GOAL.md:49 and STATE/PLAN.md:83.

## Summary

I re-ran both required suites and both exited 0. My own browser run also passed, so the A–E results no longer depend only on the driver log.

The verdict is FAIL because of one regression. The uncommitted change to `driver.py` removed a test-and-regression check that the committed driver had. I re-checked the peer's other high findings myself. They are real defects or unmet requirements, but I do not classify them as regressions: the behaviour they describe never worked in an earlier round. Several Definition of Done items are still unmet, and the release ZIP does not exist.

## Findings, in severity order

1. **High · Regression in the driver gate (DoD 6, D7; only the owner can fix this).**
   - In committed `HEAD:driver.py:103-121`, `review_grade` returned FAIL unless the review had exactly one `## Tests: PASS` line and exactly one `## Regressions: NONE` line.
   - In the working tree, `review_grade` (`driver.py:111-116`) only checks the driver's own `tests_ok` flag and `matrix_blocker()`.
   - `dual_review` (`driver.py:286-300`) then takes the chosen review's verdict. It copies that review's `tests` and `regressions` fields into the report without acting on them.
   - **Impact:** A PASS that is chosen by agreement or by the Opus tie-break goes through even when the chosen review, or the other review, says `TESTS: FAIL` or `REGRESSIONS: FOUND`. Nothing checks that the ZIP exists or is valid.
   - **Exposure this round:** Low. No matrix row is VERIFIED, so `matrix_blocker` would still cap a PASS at PARTIAL. The safeguard has still been lost.
   - **Evidence:** `git show HEAD:driver.py | grep -n -A8 "def review_grade"` compared with the current lines 111-116.
   - **Fix:** Owner action only. Keep the Opus tie-break, restore the field checks and add a ZIP check.

2. **Medium-High · The donor confirmation for a receipt is not tied to what was reviewed (K19–K20, DoD 2 and 4).**
   - `services.issue_receipt` (`services.py:838-845`) accepts a bare `donor_confirmed=True` for whatever transactions are submitted.
   - `web.py:548` sets that flag whenever `donor_confirmed=1` is in the request.
   - **Direct request:** A direct POST that includes `donor_confirmed=1` skips the review step entirely, because the server never checks that the checkbox was shown for those transactions and that payer.
   - **Normal form:** After the HTTP 422 response, the checkbox at `web.py:573-574` has a generic label. If the operator changes which donations are selected, or changes the donor name, the earlier confirmation still applies.
   - **Comparison with the peer review:** I reached this from the code. I did not repeat Codex Sol's handler probe, but my reading agrees with its result. This feature is new in Round 3 and never worked correctly before, so I count it as a defect, not a regression.

3. **High · There is no access control or audit trail (DoD 3).**
   - `grep -niE "auth|cookie|login|hash|audit" prototype/kumgang/*.py` finds nothing.
   - Every route can be reached without signing in, including ledger writes, receipt issue and deletion.
   - This requirement has been unmet since Round 1.

4. **Medium · Old consent and address flags are not reviewed after upgrade (K04, K12, K19, K25, DoD 4).**
   - The Round 2 forms ticked `sms_ok` and `addr_unknown` by default. Round 3 fixes the forms but adds no migration and no review queue for records already saved (`db.py:242-260`).
   - As a result, records the earlier build saved with consent ticked by default can still be selected for the outbox.

5. **Medium · The release depends on this workspace, and the report is out of date (DoD 5–6, D3, D7).**
   - `walkthroughs/run.sh:5` hard-codes `/workspace/venv/bin/python`.
   - `walkthroughs/REPORT.md:13` still says "not run by builder" and describes the Round 2 intermediate images. The driver's run and mine have both since passed.
   - `kumgang-deliverables.zip` does not exist.

6. **Low.** `git diff --check` exits 2 because of trailing whitespace in `LOOP_LOG.md`. That file is owned by the driver, so I made no change.

## Commands and results

| Command | Who ran it | Exit | Result |
| --- | --- | --- | --- |
| `PYTHONDONTWRITEBYTECODE=1 bash prototype/run_tests.sh` | Reviewer | 0 | 4 evidence checks and 65 unit/API tests ran: `Ran 65 tests … OK` |
| `bash walkthroughs/run.sh`, on a scratch copy in `/tmp` (since deleted) | Reviewer | 0 | A–E all passed, 21:06:17–21 KST |
| `STATE/logs/iter03_unit_api_tests.txt` | Driver | 0 | 65 tests, OK |
| `STATE/logs/iter03_walkthrough_tests.txt` | Driver | 0 | A–E passed, 20:55:50–54 KST, with no skips or timeouts |
| `git diff prototype/tests` checked for removed tests | Reviewer | — | No test functions removed. `test_web.py` still has 12 tests, the same as `HEAD` |
| `git grep` for secrets in prototype, walkthroughs and docs | Reviewer | 1 | No matches |
| `ls kumgang-deliverables.zip` | Reviewer | 2 | The file is absent |

The only file I added to the workspace was a scratch walkthrough copy in `/tmp`, which I deleted. The number of entries in `git status` did not change.

## Matrix and screenshots

- **Workflow IDs:** All 26 IDs (K01–K26) appear in both the map and the matrix. The matrix has 21 IN-PROGRESS rows, 5 TODO rows (K11, K17, K18, K21, K26) and 0 VERIFIED rows, so there are no VERIFIED rows to check.
- **Manual handoffs:** All 17 handoffs the map marks as manual still carry their **Manual** marker in the matrix. That is correct, because none is fully automated.
- **Screenshots:** I opened `d_receipt_preview.png` and `b_paid.png`. They show original fictional-data screens, not vendor material.
  - `d_receipt_preview.png` shows 김하늘, an 80,000원 시주금, the amount in words (금 팔만원정), the 직인 placeholder and a masked ID number.
  - `b_paid.png` shows both 인등 payments, 30,000원 and 70,000원, posted to the same account. Daily totals read 180,000원 income, 45,000원 expense, 135,000원 net and 4 transactions.

### Proposed matrix updates

- Replace each "pending driver" note with "Round 3 driver and reviewer runs passed 2026-11-22" on these rows: K04–K06 (scenario A), K15–K16 (B), K22–K24 daily close (C), K19–K20 (D) and K12 (E).
- Keep every one of those rows IN-PROGRESS. Their variants and manual handoffs are still open.
- Add these open items to K19 and K25:
  - K19: tie the donor confirmation to what was reviewed (finding 2).
  - K19 and K25: review consent and address flags saved by the earlier build (finding 4).

### Proposed checklist updates

- Mark WT-a through WT-e verified for their scripted scope.
- Leave D1 (workflow guide) and D2 (prototype) IN-PROGRESS.
- Mark D4–D6 (migration note, admin questions, evidence index) verified for document scope.
- Leave D7 (ZIP) TODO.

## Grades per Definition of Done item

| Item | Grade | Evidence |
| --- | --- | --- |
| 1. Full workflow parity | IN-PROGRESS | No row is VERIFIED and 5 rows are TODO. Scenarios A–E cover only parts of their workflows. |
| 2. Eliminate copy-paste | IN-PROGRESS | Intake now posts to the ledger automatically, and group handoffs work. All 17 manual handoffs are still open, and the receipt confirmation is not tied to what was reviewed. |
| 3. Access and audit | FAIL | There is no sign-in, no roles and no audit trail. |
| 4. Data reliability | FAIL | Slot locking, rollback on payment failure and receipt concurrency are tested. Backup/restore, CSV and Excel import/export, and dry-run reconciliation are all missing, and old consent flags carry over unreviewed. |
| 5. Operator experience and release | IN-PROGRESS | The Korean UI, keyboard flow and HTML previews are present. Print variants, the admin and user guides, an installer and the package are missing. |
| 6. Verification and security | FAIL | Both suites pass. The driver gate has a regression, there is no risk-based coverage target, and there is no package security check. |
| 7. Scale | TODO | There is no 10,000-member fixture, threshold or measured result. |

**Deliverables:**
- D1 workflow guide and D2 prototype: IN-PROGRESS.
- D3 walkthroughs: verified for the five scripted scenarios, but REPORT.md is out of date.
- D4–D6: done for document scope.
- D7 ZIP: absent.

## Codex Sol evidence (FAIL)

The required suites passed in the driver’s fresh run. The Round 3 diff regresses the HTTP response for refused household deletion and allows the driver’s tie-break to override a reported regression. The release package is also absent, and zero of 26 workflows meet the full parity requirement.

## Findings

1. **High · The driver can accept a non-failing verdict despite a reproduced regression.** The reconciliation code takes Opus’s entire status on a persistent disagreement, then copies both reviewers’ findings into the report. An isolated fixture with three identical disagreements produced `PARTIAL` while retaining the reproduced defect in the merged must-fix list. The same fixture with a failed driver test correctly returned `FAIL`. The owner’s tie-break applies to unresolved judgments. The separate GOAL rule requires a round failure when a regression or failed check has been established. [driver.py](/workspace/kumgang/driver.py:286) · [GOAL.md](/workspace/kumgang/GOAL.md:38)
2. **High · Operator access and audit are missing.** A sessionless request to the household search returned HTTP 200. The same request dispatcher exposes receipt issue and void, closing, and deletion after local Host and Origin checks. There is no sign-in, salted password storage, server-enforced role policy, or protected actor-and-change audit. [web.py](/workspace/kumgang/prototype/kumgang/web.py:1466) · [web.py request dispatcher](/workspace/kumgang/prototype/kumgang/web.py:1535)
3. **High · Receipt confirmation can authorize a different transaction from the one reviewed.** I submitted a fictional donation with a payer mismatch. The handler returned 422 and identified only the selected transaction. I then changed the selection to a second mismatched donation and submitted the confirmation checkbox. The handler issued the receipt with HTTP 303. The checkbox is a single Boolean and has no connection to the reviewed donor or transactions. A separate fixture also showed that a blank payer becomes the household head in the ledger and can then pass as a matching donor without review. [web.py receipt form](/workspace/kumgang/prototype/kumgang/web.py:545) · [services.py receipt issuance](/workspace/kumgang/prototype/kumgang/services.py:838) · [services.py payer default](/workspace/kumgang/prototype/kumgang/services.py:649)
4. **High · The release gate still accepts a passing review without the ZIP.** With a synthetic matrix pass and no archive, the isolated gate returned `PASS`. This is the prior R8 gap. The worktree has no `kumgang-deliverables.zip`, and package contents and clean installation remain unverified. The browser entry point also depends on an absolute `/workspace/venv/bin/python` path. The current evidence checks require vendor-derived frames, which the release must exclude. [driver.py release gate](/workspace/kumgang/driver.py:111) · [walkthrough runner](/workspace/kumgang/walkthroughs/run.sh:5) · [evidence checks](/workspace/kumgang/prototype/tests/check_evidence.py:64)
5. **Medium · A refused deletion now reports HTTP success for an existing rejection case.** In isolated copies of `HEAD` (`85c7824`) and Round 3, I created a fictional household with an active unpaid event registration and confirmed it had zero ledger and payment rows. The normal deletion POST returned 422 at `HEAD` and 200 in Round 3. The Korean rejection and intact household were identical. The new status override applies to every deletion rule error, including the existing registration guard outside the A4 financial-record case. A caller that uses HTTP status now sees success for a refused action. The new financial refusal also directs operators to `보관 처리`, which has no available action. [web.py deletion handler](/workspace/kumgang/prototype/kumgang/web.py:401) · [services.py deletion guards](/workspace/kumgang/prototype/kumgang/services.py:188)
6. **Low · The regenerated source index lost verified archive evidence.** The index now says the fetch was still in progress. The local log ends with `ARCHIVE_DONE 2339`, and a fresh count found 2,329 snapshots, 2,003 text conversions and the inventory file. The generator reads the stale paragraph from `work/index_gaps.md`, so editing only the generated index would recur on refresh. [sources/INDEX.md](/workspace/kumgang/sources/INDEX.md:603) · [work/index_gaps.md](/workspace/kumgang/work/index_gaps.md:9) · [index generator](/workspace/kumgang/work/make_index.py:54)

## Independent verification

The local `t3code` review skill was unavailable in the project and local skill directories. I followed the brief’s independent procedure and read the Round 2 review from `HEAD`. The owner’s reviewer assignment remains intact in [GOAL.md](/workspace/kumgang/GOAL.md:49) and [STATE/PLAN.md](/workspace/kumgang/STATE/PLAN.md:83). I used scratch copies and disposable fictional databases. Tracked files and `STATE/REVIEW.md` stayed intact.

| Command or check | Exit | Result |
| --- | ---: | --- |
| `PYTHONDONTWRITEBYTECODE=1 bash prototype/run_tests.sh` | 0 | Four evidence checks and 65 unit/HTTP tests passed with no skips. The HTTP fixtures exercised the production handler through in-process byte streams after loopback was denied. |
| `PYTHONDONTWRITEBYTECODE=1 bash walkthroughs/run.sh` in an isolated copy | 77 | Loopback startup was denied before Chromium. All five scenarios were unavailable in this sandbox. |
| Loop driver · `nice -n 5 bash prototype/run_tests.sh` | 0 | Four evidence checks and 65 tests passed. [Driver unit/API log](/workspace/kumgang/STATE/logs/iter03_unit_api_tests.txt) |
| Loop driver · `bash walkthroughs/run.sh` | 0 | A–E passed without failures, timeouts or skips at 20:55:50–54 KST. Eleven original PNGs were written. [Driver browser log](/workspace/kumgang/STATE/logs/iter03_walkthrough_tests.txt) |
| Local `python3 -` diagnostics using isolated driver functions and the production HTTP handler | 0 | Reproduced the gate, deletion-status and receipt findings above. The driver fixture used synthetic reviews. Two initial HTTP fixture setup attempts exited 1 and were corrected before the recorded diagnostic results. |
| Local HTTP diagnostic with a fictional name containing an apostrophe and angle brackets | 0 | Search returned the literal matching record, excluded a different name and escaped the rendered value. The suite also passed its cross-origin rejection and stored HTML-escaping checks. |
| `python3 -m coverage --version` and `/workspace/venv/bin/python -m coverage --version` | 1 each | Neither interpreter has the module. The project has no recorded coverage measurement or target. |
| `node --check prototype/kumgang/static/app.js`, `bash -n` on both entry points, and scoped `git diff --check` | 0 | JavaScript, shell and reviewed diff checks passed. |

I traced A–E through their real application entry points and opened all eleven original driver captures.

| Scenario | Confirmed scope |
| --- | --- |
| A · K04–K06, K25 | Keyboard focus, Tab and Enter, unchecked initial address/consent flags, saved household and spouse, and 영가 with 성별 `여` and the saved 복위. [Household](/workspace/kumgang/walkthroughs/screenshots/a_household.png) · [Family](/workspace/kumgang/walkthroughs/screenshots/a_family.png) · [영가](/workspace/kumgang/walkthroughs/screenshots/a_spirit.png) |
| B · K15–K16 | The script assigned 인등 position 2, posted 30,000원, asserted 70,000원 outstanding and then zero after the second payment. The final capture shows both linked ledger rows. [Intake](/workspace/kumgang/walkthroughs/screenshots/b_intake.png) · [Payments](/workspace/kumgang/walkthroughs/screenshots/b_paid.png) |
| C · K22–K24 | Daily income and expense changed the totals to 130,000원 income, 57,000원 expense and 73,000원 net. The script confirmed closing and asserted a 422 Korean error on a closed-row edit. [Ledger](/workspace/kumgang/walkthroughs/screenshots/c_ledger.png) · [Daily close](/workspace/kumgang/walkthroughs/screenshots/c_closed.png) |
| D · K19–K20 | 기도 and 인등 fees were excluded. The script issued an 80,000원 시주 receipt and checked the masked identifier, Korean amount, seal placeholder and history row. The evidence ends at HTML preview and history. [Receipt](/workspace/kumgang/walkthroughs/screenshots/d_receipt_preview.png) · [History](/workspace/kumgang/walkthroughs/screenshots/d_receipt_history.png) |
| E · K12 | The script selected 전체신도 and 축원문, checked head and family content on two sheets, and verified that return preserved both settings. [Print hub](/workspace/kumgang/walkthroughs/screenshots/e_print_hub.png) · [Preview](/workspace/kumgang/walkthroughs/screenshots/e_chukwon_preview.png) |

## Matrix and manual handoffs

The current map and matrix contain exactly one row for each of K01–K26, in order. All cited test names resolve and all linked walkthrough PNGs exist. There are 21 IN-PROGRESS, five TODO and zero VERIFIED rows. The table records remaining variants and checks each of the map’s 17 explicit manual handoffs. [Current workflow map](/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md) · [Public source notes](/workspace/vendor-hunt/workflow-maps/PUBLIC_SOURCES_KUMGANG.md) · [Parity matrix](/workspace/kumgang/PARITY_MATRIX.md)

| IDs | Remaining work and evidence |
| --- | --- |
| K01–K03 | K01 needs local onboarding, offline support and a validated, reconciled import. K02 needs solar/lunar/일진 navigation, date and expiry filters, and list-to-outbox handoffs. K03 needs linked event reminders and routine schedule outputs. |
| K04–K07 | K04 needs address selection, paperwork prefill, workplace/region and archive/restore. K05 needs reusable family defaults, notes, count, continuation and personal outputs. K06 needs reusable sponsor links, count and date/calendar/title cases. K07 needs workplace/family-note search, 분가 and 상담메모, with correction paths confirmed. |
| K08–K10 | K08 needs the standalone household/person memorial views, 영가코드, saved print settings and the three 위패 sizes, 복위 grouping, A/B 천혼문, lantern-tag, prayer and mail variants. K09 needs saved group queries, rename/count/clear, Excel and deliberate batch deletion. K10 needs reusable ranges/templates/recipients, annual/lunar/address options, sorting and local SMS handoff. |
| K11–K13 | K11 needs linked birth-data prefill, missing-data review and saved reading/print. K12 needs member search carried into range/sort, prayer text, other prayer/tag/roster/mail/dues forms and SMS selection. K13 needs individual forms, shared participant settings, vertical numbers, 화주 and local SMS. |
| K14–K16 | K14 needs prior-year event drafts, recurring and reception-type rules, alert/term/linked numbers and reference-safe renumbering. K15 needs payment matching and the 연등/영가, participant, sponsor, recurring and print/outbox paths beyond B. K16 needs status/year views, position-to-household lookup, dues status/range/sort choices, and de-duplicated mailing. |
| K17–K18 | Both TODO. K17 needs expiry-based renewal, a new unpaid amount, and separate edit/zero/cancel with auditable history. K18 needs both linked patron workflows, lunar leap-month handling and their applicable outputs. |
| K19–K21 | K19 needs transaction-bound identity reconciliation, form/type and per-item/selected/all-total variants, reusable details and print/seal controls. K20 needs sorting and donor statements with totals and correction history. K21 needs linked family/donor/classification details and the historical two-copy output. |
| K22–K24 | K22 needs local matched payment/invoice import and counterparties. K23 needs a reconciliation queue, selection-aware date/close/cancel, sorting and Excel. K24 needs report/signatory presets, monthly/yearly close, balances, 계표, 결의서, 총계정원장, account maintenance, cash flow and budgets. The bank/terminal handoff remains a source question. |
| K25–K26 | K25 needs list-specific recipient handoffs, templates, callback and byte count, SMS/MMS image preparation, saved selection and confirmed outbox review. K26 is TODO and needs linked death-date calculation, calendar boundaries, corrections and a printed 49재 schedule. |

## Definition of Done grades

| Item | Grade | Evidence |
| --- | --- | --- |
| 1 · Full workflow parity | Unmet | Zero complete rows. A–E substantiate individual paths, with required variants and historical workflows still open. |
| 2 · Eliminate copy-paste | Partial | Tests demonstrate intake-to-ledger posting, remaining-balance defaults, receipt-line reuse and group-to-print/outbox handoffs. The mapped gaps above still require implementation and ambiguous-match tests. |
| 3 · Access and audit | Unmet | Sessionless search and direct mutation routes. No operator or role lifecycle, denial tests, or protected audit. |
| 4 · Data reliability | Partial | Tests cover transaction rollback, concurrent slot and receipt writes, closed-row preservation and additive schema migration. Backup/restore and CSV/Excel round trips, import validation, reconciliation and failed-import recovery are open. The migration note records the unconfirmed legacy formats. |
| 5 · Operator experience and release | Partial | Korean controls, keyboard flow, focused errors, query/body redaction and original previews have evidence. Reconciled receipts, printable output coverage, mapped reports, operator guides, deployable ZIP and clean installation are open. |
| 6 · Verification and security | Partial | Required suites passed. I inspected parameter binding, escaping, sessionless routing, and local outbox behavior. The scoped code scan found no matching credential patterns or tracked database files. Coverage targets and package security verification are absent. |
| 7 · Scale | Unmet | No reproducible 10,000-member seed, linked workload benchmark, thresholds or measurements. |

The workflow guide and evidence index document public observations and uncertainties. The index has 134 claim rows and passed the four structural checks. The guide still needs a systematic operator, saved result, output and correction account across the map. The migration note and administrator/vendor questions meet their document scopes. The prototype and walkthroughs have working evidence as graded above. The ZIP deliverable is missing. The application uses its own layouts and fictional fixtures. Packaged documentation needs to retain vendor locators while excluding the vendor-derived evidence frames. [Workflow guide](/workspace/kumgang/docs/WORKFLOW_GUIDE.md) · [Migration note](/workspace/kumgang/docs/MIGRATION_NOTE.md) · [Administrator questions](/workspace/kumgang/docs/QUESTIONS_FOR_TEMPLE_ADMIN.md) · [Evidence index](/workspace/kumgang/docs/EVIDENCE_INDEX.md)

## Proposed checklist updates

Record the driver’s successful A–E run in the matrix header, the linked rows and the walkthrough report. Keep those workflow rows IN-PROGRESS and attach the scenario assertions to the specific variants exercised. Remove the stale pending annotations for K04–K06, K12, K15–K16, K19–K20 and K22–K25. Update K11 and K18 to reference the current route table. [Parity matrix](/workspace/kumgang/PARITY_MATRIX.md:3) · [Walkthrough report](/workspace/kumgang/walkthroughs/REPORT.md:13)

Update P13 and WT-a–f with the fresh suite and screenshot evidence, with D scoped to preview/history and E to the implemented print hub. Mark the D4 and D5 documents present and keep operational migration verification open under DoD 4. Keep D7 and the owner’s R8 item open. Record the new deletion-status, receipt-confirmation and driver-gate findings beside the fixes that passed their Round 3 checks. [Checklist](/workspace/kumgang/STATE/CHECKLIST.md:62)

## Must-fix

- **Owner, DoD 6 and D7:** Restore the `review_grade` checks that require `TESTS: PASS` and `REGRESSIONS: NONE` from both valid reviews, keeping the Opus tie-break. Make completion require a ZIP that exists and is valid. Add driver fixture tests for a disagreement where one review reports a failed check, and for a missing or invalid ZIP.
- **K19–K20:** Tie the donor confirmation to the reviewed transaction IDs and donor name, for example with a server-side token or by checking that the submitted set matches what was shown. Reject `donor_confirmed` on a first-submit direct POST. Add HTTP and browser tests for a changed selection, a changed donor and a direct POST.
- **DoD 3:** Add sign-in with salted password hashes, session expiry and invalidation, server-enforced roles and a protected audit log recording actor, time, action and changes. Test anonymous, denied and allowed direct requests, and role changes.
- **DoD 4, K04/K25:** Add a migration step that marks ambiguous `sms_ok` and `addr_unknown` values saved by the Round 2 build for review, and keep them out of the outbox until reviewed. Test it with a Round 2 database fixture. Add backup/restore and CSV/Excel import/export with dry run, reconciliation and rollback tests.
- **DoD 1–2:** Implement K11, K17, K18, K21 and K26, and close the 17 manual handoffs and the open variants, each with a browser scenario and an original screenshot before any row is promoted to VERIFIED.
- **DoD 5, D3, D7:** Make `walkthroughs/run.sh` find Python without hard-coding `/workspace/venv`. Update REPORT.md with the Round 3 pass results. Write the admin and user guides. Build `kumgang-deliverables.zip`, check that it excludes vendor files and databases, and test it from a clean extraction.
- **DoD 7:** Add a reproducible 10,000-member seed and benchmark, and publish the environment, thresholds and measured times for member search, intake and report/export.
- **Round gate and DoD 6.** Have the owner correct `driver.py` so a confirmed regression or failed check forces failure while preserving the reviewer assignments and tie-break rule. Add isolated tests for persistent disagreement, driver failure, missing/invalid ZIP and missing clean-install evidence.
- **K04, K07, K15–K16.** Restore the pre-existing HTTP 422 rejection for active unpaid registrations. Add a direct POST test for status, Korean alert and retained references. Supply an archive/restore path with history preservation or replace the unavailable action in the error.
- **DoD 3.** Implement local sign-in with salted password hashes, safe sessions, server-enforced roles and protected actor/time/change auditing. Test anonymous and role-denied direct requests, permitted writes, role changes, session invalidation and audit access.
- **K19–K21 and DoD 2/5.** Bind receipt confirmation to the exact reviewed donor and transaction records, retain the provenance of payer defaults, and require review for unresolved identity. Test changed selections, changed donors, blank payer, direct POSTs and void/reissue. Add donor statements, issue variants and fictional printable output evidence.
- **K01 and DoD 4.** Add backup/restore and CSV/Excel round trips for members and operations, with validated dry run, ambiguous-match review, reconciliation, repeat import and injected failure/rollback tests. Document confirmed formats separately from historical candidates.
- **DoD 1–2.** Implement the five TODO workflows K11, K17, K18, K21 and K26 and close the outstanding choices, correction paths, output variants and manual handoffs listed in the matrix audit. Require named workflow tests and original outcome screenshots before promoting rows.
- **DoD 5–6 and deliverable 7.** Ship the admin and user guides, one-command deploy and `kumgang-deliverables.zip`. Verify the clean install, both test entry points, K08/K12 print variants, K24 accounting outputs and a content scan for secrets, vendor assets, caches, backups and databases. Record measured risk-based coverage.
- **DoD 7.** Add and run a reproducible 10,000-member fictional benchmark with linked records, environment, thresholds and measurements for search, intake or write, and reporting or export.
- **Evidence and checklist.** Record the fresh A–E results, correct the archive-index generator input, and complete the guide’s K01–K26 operator, saved-result, output and correction coverage with public locators and explicit source uncertainty.
