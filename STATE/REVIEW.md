# iter04 review

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer verdict: FAIL (agreement on attempt 2). Driver verdict: FAIL (agreement on attempt 2).

## Kiro Opus 5.5 evidence (FAIL)

Now an independent test run in a scratch copy, plus checks of the peer's key regression claims.
# Round 4 review (Kiro Opus 5.5, reconciliation attempt 2)





Both required suites passed this round, in the driver's run and in my own scratch run. I still reproduced three regressions in Round 4 code. Two of them break behavior that worked at `d56ceb6`, so the round fails. `kumgang-deliverables.zip` is absent, and no matrix row is VERIFIED.

**Review procedure.** No t3code review skill is installed: `~/.codex/skills` is empty and a filesystem search found nothing. I used the supplied independent procedure instead. I worked from a copy of the project under `/tmp`, used fictional data only, and deleted the copy afterwards. I made no tracked edits; the 40 modified entries in `git status` were already there before the review. I did not read any same-round reviewer logs.

**Owner decision.** The 2026-11-21 reviewer assignment is intact at `GOAL.md:49` and `STATE/PLAN.md:5`.

## Reconciliation with the peer review

I agree with the peer's FAIL verdict and with its regression findings. I reproduced the payer change, the read lock and the failed reset myself.

I disagree on TESTS. Both commands named in the Definition of Done exited 0 on the actual tree, for the driver and for me. The peer's release-layout failure is real, and I reproduced a version of it. It is a defect in how the suites will run from the package, which does not exist yet. It is not a failure of a required suite this round, so I record it as a must-fix.

## Findings, in severity order

1. **P1 regression (K22, K19, DoD 4): editing only the memo changes the stored payer.**
   - **Code:** `services.py` `update_ledger` blanks `payer_name` when `payer_defaulted` is set. The form at `web.py:1449` also sends a blank payer for defaulted rows. `ledger_values` (`services.py:658`) then fills the payer from the household head's *current* name.
   - **Repro:** I added an income row with a blank payer, which defaulted to `김하늘`. I renamed the head member, then edited only the memo. The payer became `가상새이름`.
   - **Baseline:** At `d56ceb6` the column did not exist and the payer was preserved.
   - **Impact:** Ledger provenance changes silently, and that history feeds 기부금영수증 issuance.

2. **P1 regression (K01, K07, DoD 3 and 7): every signed-in read now needs the write lock.**
   - **Code:** `auth.py:154` `session_user` runs `UPDATE session … RETURNING` inside `db.atomic`, which issues `BEGIN IMMEDIATE`.
   - **Repro:** While a second connection held `BEGIN IMMEDIATE`, the session lookup raised `database is locked`. A plain read on the same connection returned 25 households.
   - **Impact:** Search and print pages become unavailable during any routine write. Before Round 4 there was no session lookup, and these reads succeeded.

3. **P1 regression (K01, DoD 4): a failed `--reset` destroys the database and leaves no account.**
   - **Code:** `run.py:17–46` deletes the file (`path.unlink()`) before checking the administrator password.
   - **Repro:** I ran a reset with `KUMGANG_ADMIN_PASSWORD=x`. It raised `비밀번호는 10자 이상이어야 합니다.` Afterwards the schedule table had 0 rows (5 before) and there were 0 users.
   - **Impact:** An operator mistake leaves an empty database with no administrator.

4. **P1 (K19, DoD 2 and 4): the receipt confirmation is not tied to amounts or payer values.**
   - **Code:** `receipt_review_token` (`services.py:911`) signs the household, year, ledger IDs, donor name and user, but not amounts or payers. The `db.py:297` migration sets `payer_defaulted = 0` on legacy rows, so a legacy row whose payer was filled in automatically is treated as reviewed.
   - **Evidence:** I confirmed this by reading the code. The peer's two-step repro (a 25,000원 donation reviewed, the row edited, a 51,000원 receipt issued) is consistent with that code.

5. **P1 (K01, DoD 3): an upgraded database keeps its old file mode.**
   - **Code:** `run.py:31` applies `0600` only when it creates a new file. No code sets the mode on an existing database, which now holds password hashes and the receipt-review secret.
   - **Evidence:** A search for `chmod` matches only the snapshot paths in `maintenance.py:45` and `:71`.

6. **P1 (K01, DoD 4): restore accepts a backup with missing tables.**
   - **Code:** `maintenance.py` validation checks SQLite integrity, the seed marker, foreign keys and the audit chain. It does not check for a required table set, so `db.init` recreates missing tables empty.
   - **Evidence:** Confirmed by code inspection. The peer's missing-`schedule` repro matches.

7. **P1 (DoD 6, deliverable 7): `run_tests.sh` depends on research material that the release must exclude.**
   - **Repro:** My first scratch copy excluded `work/`. `bash prototype/run_tests.sh` exited 1 with 12 `test_notes_cover_each_tutorial` failures, and the unit/API tests never started.
   - **Peer:** The peer separately showed that excluding the vendor frames under `docs/evidence/` fails `check_evidence.py:54`.
   - **Impact:** The packaged suites cannot pass as currently written.

8. **P1, owner-only, not reproduced by me (`driver.py:111`, `:286`, `:391`).** The peer reports that the tie-break can accept completion despite a regression and with no package. I did not run that fixture. The owner should check it.

9. **P3 (deliverable 3): the report is out of date.** `walkthroughs/REPORT.md:16` still says Round 4 driver validation is pending, but the driver log shows A–F passed.

## Test evidence

| Command | Who ran it | Exit | Result |
|---|---|---:|---|
| `bash prototype/run_tests.sh` | Driver (`STATE/logs/iter04_unit_api_tests.txt`) | 0 | 97 tests OK |
| `bash walkthroughs/run.sh` | Driver (`STATE/logs/iter04_walkthrough_tests.txt`) | 0 | A–F passed, 21:39:27–35 KST |
| `bash prototype/run_tests.sh` | Me, full scratch copy | 0 | 4 evidence checks OK, 97 tests OK |
| `bash walkthroughs/run.sh` | Me, scratch copy | 0 | A–F passed, 23:01:57–02:05 KST. Browser runs worked in my sandbox. |
| `bash prototype/run_tests.sh` | Me, scratch copy without `work/` | 1 | 12 evidence failures (finding 7) |
| Python probes for the payer, lock and reset paths | Me | 0 | Findings 1–3 reproduced |
| `ls kumgang-deliverables.zip` | Me | 2 | Archive absent |

**Screenshots.** I opened `f_denied.png` and `d_receipt_preview.png`. `f_denied.png` shows 조회 user `viewer` on the 접근 제한 page with "이 작업을 할 권한이 없습니다." `d_receipt_preview.png` shows receipt 2026-0001 for 김하늘: 시주금 80,000원, the masked 주민등록번호 `******-*******`, the amount in words 금 팔만원정, and the (직인) placeholder. Both use original layouts and fictional data.

## Workflow matrix check

- The matrix has exactly one row for each of K01–K26: 21 IN-PROGRESS, 5 TODO (K11, K17, K18, K21, K26) and 0 VERIFIED.
- Scenarios A–F cover only the scripted paths. They leave open the variants, correction paths and **Manual** automations recorded in each row. I agree with the peer's per-ID gap table.
- No row qualifies for promotion this round.

## Definition of Done grades

| Item | Grade | Evidence |
|---|---|---|
| 1. Full workflow parity | Unmet | No VERIFIED rows, 5 TODO workflows, variants open |
| 2. Eliminate copy-paste | Partial | Intake-to-ledger and group handoffs work. Payer provenance regressed (findings 1 and 4). Import reconciliation is absent. |
| 3. Access and audit | Partial | scrypt passwords, hashed sessions, server-side roles and audit chain all tested, and F shows the denied path. Findings 2 and 5 remain. |
| 4. Data reliability | Partial | Rollback, slot locking and backup round trip pass. Findings 1, 3 and 6 remain. CSV/Excel import and export and failed-import recovery are absent. |
| 5. Operator experience and release | Partial | Korean UI, keyboard flow and receipt preview are in place. Accounting forms, admin and user guides, the ZIP and a clean install are missing. |
| 6. Verification and security | Unmet | Suites pass on the tree only (finding 7). The package has not been reviewed. Coverage is trace-only, and `maintenance.py` is at 18% per the peer. |
| 7. Scale | Unmet | No 10,000-member benchmark |

## Proposed matrix and checklist updates

- **Matrix header:** record the Round 4 driver run and my reviewer run (both exit 0). Keep every status unchanged.
- **K22 and K19:** add the payer-drift regression and the receipt confirmation's missing amount and payer values as open items.
- **K01 and K07:** add the session write lock, the failed-reset data loss, the incomplete-snapshot restore and the upgrade file mode as open items. Move F scenario evidence from "pending" to "captured Round 4".
- **Checklist (P15):** mark backup/restore IN-PROGRESS with these defects.
- **Checklist (D6/D7):** record that the suites depend on files the release must exclude.
- **Checklist (WT-f):** refresh `walkthroughs/REPORT.md`.

## Codex Sol evidence (FAIL)

# Round 4 review · reconciliation attempt 2





The required suites passed in the driver run. An independent comparison against the Round 3 baseline found that an ordinary ledger edit can silently change the stored payer after a household’s 대주 changes. I reproduced the change through the Round 4 HTTP handler as well. The regression forces the round verdict.

The local `t3code` review skill was unavailable. I used the independent procedure, reviewed the Round 4 diff and prior-round review, and checked the current workflow map against the local public-source notes. I used scratch copies and fictional databases. The worktree status was identical before and after the review. The reviewer assignment remains as recorded by the owner in both files. [GOAL.md](/workspace/kumgang/GOAL.md:49) · [STATE/PLAN.md](/workspace/kumgang/STATE/PLAN.md:5)

## Findings

1. **High · K22/K19 · A memo edit silently reassigns the stored payer.** Create a 시주 entry with the payer field blank, change the linked household’s 대주, then edit only the memo. The Round 3 baseline retained `가상기존대주`. Round 4 replaced it with `가상변경대주`. The HTTP form cleared the displayed payer and returned 303 after saving the new attribution. The ledger report and later donor reconciliation now use a name the operator never chose for that transaction. Preserve the recorded value and its defaulted provenance on unrelated edits. [Ledger update](/workspace/kumgang/prototype/kumgang/services.py:706) · [Ledger edit form](/workspace/kumgang/prototype/kumgang/web.py:1449)
2. **High · DoD 6 and deliverable 7 · The owner-only completion gate still permits an unresolved regression or missing package.** On a persistent disagreement the driver selects the Opus result, then grades that selected verdict against the driver suites and matrix. A regression reported by the other valid reviewer can remain in the merged findings without forcing failure. The gate also has no ZIP or clean-install check. The current matrix still blocks completion. [Review selection and merge](/workspace/kumgang/driver.py:286) · [Completion gate](/workspace/kumgang/driver.py:111)
3. **Medium · K19/K20 · Receipt confirmation survives a change to the reviewed transaction.** I opened a mismatch review for 25,000원, used the normal ledger edit to change that same row to 26,000원, then submitted the original confirmation. The handler returned 303 and stored a 26,000원 receipt. The confirmation authenticates the selected IDs, household, year, donor name and operator. It needs to bind the reviewed transaction values as well. Earlier rows also lack reliable payer-default provenance after upgrade. [Issue check](/workspace/kumgang/prototype/kumgang/services.py:853) · [Confirmation payload](/workspace/kumgang/prototype/kumgang/services.py:911) · [Migration](/workspace/kumgang/prototype/kumgang/db.py:297)
4. **Medium · K04/K12/K25 · A stale review can authorize changed contact data.** I opened a flagged household as a clerk, changed its mobile number through another session, then submitted the original 확인 form. Both writes returned 303, and the replacement number became eligible for the outbox. The confirmation carries no snapshot of the reviewed fields. Bind it to the saved consent, address and contact values shown to the operator. [Confirmation form](/workspace/kumgang/prototype/kumgang/web.py:530) · [Confirmation handler](/workspace/kumgang/prototype/kumgang/web.py:562)
5. **Medium · K01 and DoD 3 · An upgraded database can retain group or other read access after credentials are added.** A fictional Round 3 SQLite file with mode `0644` upgraded to schema 4 and gained a password hash while retaining mode `0644`. The `0600` creation path applies only to new files. Harden or reject overly permissive existing files before adding credential and audit data. [Database preparation](/workspace/kumgang/prototype/run.py:17)
6. **Medium · K01 and DoD 3–4 · Restore discards later audit history and records no operator.** I backed up a fictional database, recorded an administrative account creation, then restored the backup. The later event disappeared, the restore row had a null actor, and the chain verifier reported success. The application-level triggers protect rows from ordinary updates and deletes, while full-file replacement can also replace the chain. Preserve a protected pre-restore audit record and chain head, and identify the restoring operator. [Restore implementation](/workspace/kumgang/prototype/kumgang/maintenance.py:49) · [Audit verification](/workspace/kumgang/prototype/kumgang/auth.py:255)
7. **Low · DoD 3/5 · Failed sign-in persists the attempted identifier verbatim.** A fictional string entered in the 아이디 field was retained in the failure audit row after HTTP 401. An operator who enters a password in the wrong field can leave it in both the audit trail and the login-attempt table. Minimize retained login input while preserving rate limiting. [Sign-in handling](/workspace/kumgang/prototype/kumgang/auth.py:171)
8. **Low · DoD 5 and deliverable 3 · Error and evidence reporting need correction.** An authenticated request for a nonexistent screen now returns 403 and appends `access.denied`. The baseline returned a Korean 404. The walkthrough report still awaits Round 4 capture and attributes the current A–E images to Round 3. The migration note also lists all backup recovery as pending even though prototype SQLite backup and restore now have passing tests. [Route dispatch](/workspace/kumgang/prototype/kumgang/web.py:1847) · [Walkthrough report](/workspace/kumgang/walkthroughs/REPORT.md:12) · [Migration note](/workspace/kumgang/docs/MIGRATION_NOTE.md:27)

## Independent verification

| Runner and command | Exit | Result |
| --- | ---: | --- |
| Reviewer · `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` | 0 | Four evidence checks and 97 unit/API tests passed. The fixtures used the production HTTP handler through in-process byte streams after the sandbox denied TCP. |
| Reviewer · `PYTHONDONTWRITEBYTECODE=1 timeout 600 bash walkthroughs/run.sh` | 77 | The sandbox denied local socket creation before Chromium. The runner reported A–F unavailable. A separate `KUMGANG_PYTHON=/usr/bin/python3 bash walkthroughs/run.sh` check returned 77 with the missing Playwright explanation. |
| Driver · `bash prototype/run_tests.sh` | 0 | Four evidence checks and 97 unit/API tests passed. [Driver unit/API log](/workspace/kumgang/STATE/logs/iter04_unit_api_tests.txt) |
| Driver · `bash walkthroughs/run.sh` | 0 | A–F passed at 21:39:27–35 KST on 2026-11-22, with no driver skips, failures or timeouts. This is the browser run used for the verdict. [Driver walkthrough log](/workspace/kumgang/STATE/logs/iter04_walkthrough_tests.txt) |
| Reviewer · `PYTHONDONTWRITEBYTECODE=1 nice -n 10 python3 -m trace --count --missing --summary --coverdir coverage --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'` | 0 | 97 passed. Measured lines were services 94%, web 95%, auth 91%, DB 98%, seed 100%, maintenance 18% and launcher 36%. This measurement covers the unit/API process. |
| Reviewer · scratch Python diagnostics against `d56ceb6` and Round 4 | 0 | Recorded the payer regression, stale receipt and household confirmations, legacy file mode, audit loss on restore, login input retention and missing-route response. |
| Reviewer · `node --check prototype/kumgang/static/app.js`, `bash -n walkthroughs/run.sh`, scoped `git diff --check` | 0 each | Syntax and whitespace checks passed for the reviewed app, evidence and walkthrough paths. |

The suite exercised anonymous and role-denied direct requests, permitted clerk writes, role-change session invalidation, audit rollback, cross-origin write rejection and stored HTML escaping. I also reviewed bound SQL parameters and checked that fictional search text with an apostrophe or HTML markup was rendered escaped. The repository scan found no common credential patterns in the reviewed app and docs. The app uses its own HTML/CSS and fictional seed data, and the SMS workflow writes only to the local outbox. Vendor-derived reference stills are under `docs/evidence/`. The ZIP was unavailable for inspection. [HTTP tests](/workspace/kumgang/prototype/tests/test_round4.py) · [Seed data](/workspace/kumgang/prototype/kumgang/seed.py) · [Evidence index](/workspace/kumgang/docs/EVIDENCE_INDEX.md:3)

## Walkthrough and parity evidence

I read the A–F scripts and opened all 14 original linked captures. The scripts use the normal application forms and verify outcomes after submission.

| Scenario | Evidence confirmed |
| --- | --- |
| A · K04–K06, K25 | Keyboard focus, Tab and Enter, unchecked address/consent defaults, a saved household and spouse, and a saved 영가 with 성별 `여` and its named 복위. [Household](/workspace/kumgang/walkthroughs/screenshots/a_household.png) · [Family](/workspace/kumgang/walkthroughs/screenshots/a_family.png) · [영가](/workspace/kumgang/walkthroughs/screenshots/a_spirit.png) |
| B · K15–K16 | Position 2, an initial 30,000원 and outstanding 70,000원, followed by zero outstanding and both payments in the 인등 account. [Intake](/workspace/kumgang/walkthroughs/screenshots/b_intake.png) · [Posted payments](/workspace/kumgang/walkthroughs/screenshots/b_paid.png) |
| C · K22–K24 | 130,000원 income, 57,000원 expense and 73,000원 net, followed by daily close and an asserted 422 on reopening a closed entry for edit. [Ledger](/workspace/kumgang/walkthroughs/screenshots/c_ledger.png) · [Daily close](/workspace/kumgang/walkthroughs/screenshots/c_closed.png) |
| D · K19–K20 | Excluded prayer and 인등 fees, issued the 80,000원 시주 receipt, and verified the masked identifier, 직인 placeholder, Korean amount and history row. Evidence reaches HTML preview and history. [Receipt](/workspace/kumgang/walkthroughs/screenshots/d_receipt_preview.png) · [History](/workspace/kumgang/walkthroughs/screenshots/d_receipt_history.png) |
| E · K12 | Full-household 축원문 preview with head and family contents and retained scope and form on return. [Print setup](/workspace/kumgang/walkthroughs/screenshots/e_print_hub.png) · [Preview](/workspace/kumgang/walkthroughs/screenshots/e_chukwon_preview.png) |
| F · K01, K22 | Real browser login, a viewer’s ledger save denied with 403, and an administrator’s audit view showing the denied action and both sign-ins. [Login](/workspace/kumgang/walkthroughs/screenshots/f_login.png) · [Denial](/workspace/kumgang/walkthroughs/screenshots/f_denied.png) · [Audit](/workspace/kumgang/walkthroughs/screenshots/f_audit.png) |

The map and matrix match exactly, one row per ID in order. All 64 named tests cited by the matrix resolve, and the linked PNGs exist. There are 21 IN-PROGRESS rows, five TODO rows and zero VERIFIED rows. All 17 explicit manual markers match across the two files. Below are the implementation and evidence gaps I checked against the map. [Workflow map](/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md) · [Public-source notes](/workspace/vendor-hunt/workflow-maps/PUBLIC_SOURCES_KUMGANG.md) · [Parity matrix](/workspace/kumgang/PARITY_MATRIX.md)

| IDs | Remaining scope |
| --- | --- |
| K01–K03 | K01 needs offline support preparation, exit lifecycle and reconciled import. K02 needs lunar/solar/일진 navigation, date and expiry ranges and outbox handoffs. K03 needs a linked event reminder and schedule output. |
| K04–K07 | K04 needs address selection, paperwork prefill, workplace/region and archive/restore. K05 needs reusable family defaults, notes, 불명, continuation, counts and personal output. K06 needs sponsor reuse, date/calendar/title rules and counts. K07 needs additional searches, 분가 and 상담메모. |
| K08–K10 | K08 needs household/person views, 영가코드 and reusable print settings, including all tablet sizes, 복위 grouping, A/B 천혼문, lantern and 영가축원 variants, and mailing/roster outputs. K09 needs saved queries, membership filters, rename/count/clear, Excel and confirmed batch deletion. K10 needs age/range/calendar/address conditions, sorting, reusable templates and selected-recipient outbox handoff. |
| K11–K13 | K11 needs stored birth-data prefill, missing-data review, saved annual/lifetime readings and output. K12 needs search-to-output selection, range/sort/text, prayer, lantern, memorial, mail, roster and dues variants, and SMS. K13 needs shared participant settings, individual forms, vertical numbering, 화주 and a local messaging handoff. |
| K14–K16 | K14 needs prior-year drafts, recurring event, fee/term and numbering controls, and safe renumbering. K15 needs matching incoming payments, participant/sponsor rules, 연등/영가 location, recurring installments and print/outbox paths. K16 needs yearly/status views, position lookup, all dues statuses, ranges and sort modes, and de-duplicated mailing. |
| K17–K18 | K17 needs expiry-based renewal, new dues, edit/zero/cancel and audit history. K18 needs both patron records, lunar leap-month handling and respective outputs. |
| K19–K21 | K19 needs exact reconciliation, verified donor fields, per-item/selected/all-total forms, reusable details and controlled print/seal handling. K20 needs sorting, donor statement totals and correction evidence. K21 needs the linked historical 2.0 preparation and two-copy output. |
| K22–K24 | K22 needs a matched payment or invoice draft and counterparty handling. K23 needs reconciliation before confirmation, sorting, batch correction/close and Excel. K24 needs month/year closing, 계표, 결의서, 총계정원장, account/balance/signer controls, cash flow, budget and reusable presets. |
| K25–K26 | K25 needs all originating-list and confirmed special-target handoffs, recipient review, templates, callback, byte count and local SMS/MMS preparation. K26 needs a linked death-date draft, confirmation, correction and print. Video 03 shows the 49재 print option and fields, while the archive is evidence for automatic generation. The calculation rules remain open. [EV-024–026](/workspace/kumgang/docs/EVIDENCE_INDEX.md:32) |

## Definition of Done grades

| Item | Grade | Evidence |
| --- | --- | --- |
| 1 · Full workflow parity | IN-PROGRESS | A–F cover the named paths above. Five workflows are TODO, and every row has open variants or evidence. |
| 2 · Eliminate copy-paste | IN-PROGRESS | Intake posts linked payments to the ledger, and group selections reach print/outbox paths. The 17 marked handoffs remain open in whole or in part. Stale approvals leave consequential changes insufficiently checked. |
| 3 · Access and audit | PARTIAL | Salted scrypt, hashed expiring sessions, role denial and invalidation, and atomic business/audit writes passed. Upgrade file modes, login-input retention and restore accountability remain open. |
| 4 · Data reliability | FAIL | Local SQLite backup/restore and corrupt/newer-schema rejection pass, along with transaction rollback and concurrent slot/receipt tests. The payer regression and stale confirmations affect integrity. CSV/XLSX member and operations round trips, dry run, reconciliation and failed-import rollback are absent. Vendor legacy formats remain unconfirmed. |
| 5 · Operator experience and release | PARTIAL | Korean UI, selected keyboard paths, original HTML previews and receipt history are present. Mapped outputs, broader keyboard evidence, an installer or one-command deploy, guides and clean installation remain open. |
| 6 · Verification and security | PARTIAL | Both required suites passed via the evidence above. There is a proposed 80% line target for services/auth and a reviewer measurement. An adopted risk-based target, coverage of maintenance/launcher subprocesses, package scan and completion-gate correction remain open. |
| 7 · Scale | TODO | No reproducible 10,000-member linked seed, environment, thresholds or measurements for search, write/intake and reporting/export. |

Deliverable 1’s guide has Korean labels, public locators and evidence tags. W3 remains open for a consistent operator, inputs, saved result, output and correction account across K01–K26. Deliverable 2 is runnable and incomplete at the workflow level. Deliverable 3 has fresh original captures and logs and needs its report updated. Deliverables 4–6 exist at document scope. The migration note states the limits of the available export/schema evidence, the questions cover all 26 IDs, and the index maps 134 claims. Deliverable 7, `kumgang-deliverables.zip`, is absent. The current evidence suite requires local notes and vendor-derived stills, so clean-package verification needs a release-safe evidence check that retains the public locators. [Workflow guide](/workspace/kumgang/docs/WORKFLOW_GUIDE.md) · [Migration note](/workspace/kumgang/docs/MIGRATION_NOTE.md) · [Administrator questions](/workspace/kumgang/docs/QUESTIONS_FOR_TEMPLE_ADMIN.md) · [Evidence tests](/workspace/kumgang/prototype/tests/check_evidence.py:62)

## Proposed matrix and checklist updates

- Cite the driver’s Round 4 A–F run in the matrix header and affected rows. Replace pending F capture notes in K01/K22, describe B’s final image as the posted ledger, and keep all current row statuses. Add the payer regression to K22/K19, same-ID review invalidation and legacy provenance to K19/K20, stale confirmation to K04/K12/K25, and file mode plus audit continuity to K01.
- Mark F2 verified for both deletion refusal cases, including HTTP 422 and retained references. Mark F7 verified using `ARCHIVE_DONE 2339`, 2,329 snapshots and 2,003 text conversions. Keep F1 owner-only and open. Mark F3–F5 in progress, specifying the controls that pass and the gaps above. [Checklist](/workspace/kumgang/STATE/CHECKLIST.md:9) · [Source index](/workspace/kumgang/sources/INDEX.md:603)
- Refresh P13 and WT-a–e with the Round 4 results. Mark WT-g and WT-h verified for their scripted scope. Split F6 between runner portability, verified, and report provenance, open under WT-f. Split P15 between verified basic backup/restore, open audit continuity, and TODO operational import/export. Keep W3, D7, D8 and P16 open. [Checklist](/workspace/kumgang/STATE/CHECKLIST.md:52)

## Must-fix

- K22/K19, DoD 4: keep the stored payer on unrelated ledger edits. Add a test that edits only the memo after the head is renamed or reassigned.
- K01/K07, DoD 3 and 7: make session lookup work during a concurrent write, for example a read-only check with best-effort throttled `last_seen` updates. Keep expiry and revocation checks, and add a lock-contention test for household search.
- K01, DoD 4: validate reset inputs before deleting the file, or reset into a temporary file and swap it in. Add a test that a failed reset preserves the data.
- K19–K21, DoD 2 and 4: tie the receipt confirmation to each row's amount and payer and to the donor details. Mark migrated legacy payers as needing review. Add a test where two operators edit the same row, a real pre-upgrade fixture, and browser evidence of the review.
- K01, DoD 3 and 4: reject snapshots with missing tables before the destination is touched. Force `0600` on upgraded databases. Record the actor for CLI maintenance commands.
- DoD 6, deliverable 7: separate the research-evidence checks from the shipped test entry point so both suites pass from a clean extraction of the ZIP. Then build the ZIP, admin guide and user guide, and record the install, both suites, coverage and a secrets scan.
- Owner only, `driver.py`: check that the tie-break cannot accept completion with a reported regression or no package.
- K11, K17, K18, K21, K26 and all open variants and **Manual** items, DoD 1–2: each needs named end-to-end tests and an original fictional-data screenshot before VERIFIED.
- DoD 4: CSV/Excel round trips with dry run, ambiguous-match review, count reconciliation and rollback of a failed import.
- DoD 7: a reproducible benchmark with 10,000 fictional members, recording the environment, thresholds and timings for search, intake and export.
- Deliverable 3: refresh `walkthroughs/REPORT.md` with the Round 4 results.
- **K22/K19 and DoD 4.** Preserve the original payer and its provenance on unrelated ledger edits. Add service and HTTP regressions that change the 대주, save a memo edit and assert that ledger and receipt candidate attribution remain stable.
- **K19/K20, K04/K12/K25 and DoD 2–4.** Bind consequential confirmations to the reviewed values. Add two-operator HTTP and browser cases for same-ID ledger edits and changed household consent/contact data, asserting rejection and no receipt or outbox eligibility until re-review. Cover unresolved legacy payer provenance.
- **K01 and DoD 3–4.** Protect pre-existing database files before credential migration, minimize failed-login input retention, and preserve audit continuity and operator attribution on restore. Test a `0644` legacy fixture, a misentered fictional identifier and restore after a later audited change.
- **Owner only, DoD 6 and deliverable 7.** Preserve the reviewer assignments and tie-break while enforcing failure for an established regression or failed required check. Require verified package evidence before completion. Test disagreement with a reproduced regression, driver skip/timeout and a missing or invalid ZIP.
- **K01 and DoD 4.** Implement CSV and XLSX member and operational round trips with fictional fixtures for dry run, ambiguous-match resolution, count and totals reconciliation, repeat imports and rollback.
- **DoD 1–2.** Implement K11, K17, K18, K21 and K26. Close the open variants and all 17 manual handoffs, starting with K15 payment matching, K19 donor reconciliation and K23 pre-close reconciliation. Require a named normal-entry test, a correction-path assertion and an original outcome screenshot for each completed row.
- **DoD 5–6 and deliverables 1, 3 and 7.** Finish W3, correct the walkthrough and migration reports, restore the missing-screen 404 with an HTTP test, and ship the installer or one-command deploy, admin and user guides, and ZIP. Verify both suites from a clean extraction using release-safe evidence checks. Scan the ZIP for vendor media, caches, secrets, backups and databases, and capture the remaining print and report outcomes.
- **DoD 6–7.** Adopt and measure a risk-based coverage target that includes maintenance and launcher paths. Publish a reproducible benchmark for at least 10,000 fictional members with linked records, with environment, thresholds and measured results for search, intake or write, and reporting or export.
