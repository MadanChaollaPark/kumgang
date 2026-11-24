# Round 7 BUILD_REPORT

Builder completed plan A and C. The workspace clock had passed the 17:20 KST feature cutoff when A finished at 18:02 KST. The plan's time-box fallback applies to B. K17 remains TODO, and the K26, K23 export capture and import-audit stretch work remain open. The round continued through verification after the next-round cutoff.

## Changes

| Step | Outcome | Files |
| --- | --- | --- |
| A1 | A compatible backup can replace a damaged destination after the destination's active administrator authenticates. The original bytes are preserved in a 0600 pre-restore file. The restore audit records structural and audit-chain damage, with a null prior audit count when the hashes cannot be read. A destination with an unreadable administrator table keeps its bytes and reports the move-aside recovery path. Tests cover schema 4 damage, current calendar-column loss and HTTP 200 after recovery. | `prototype/kumgang/maintenance.py`, `prototype/README.md`, `docs/ADMIN_GUIDE.md` |
| A2 | Both statement entry paths guard against mixing donor identifiers. The household/year/name path offers links for the masked identifiers in a conflicting group. Empty or fully masked identifiers count as unknown. The statement prints the masked identifier or 미기재 and keeps cancelled issues separate from the active total. Scenario D now scripts void, reissue on the same donation, and a statement showing both. | `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round3.py`, `walkthroughs/run_walkthroughs.py`, `walkthroughs/REPORT.md`, `docs/USER_GUIDE.md` |
| A3 | Packaging requires a successful RUN block with a complete matching PNG hash list. `--output` selects the candidate path. The walkthrough wrapper installs and tests the clean extraction before promotion. Failure tests cover the RUN block, a wrong hash, and preservation of the previous ZIP after a failed candidate check. | `tools/package.sh`, `tools/check_release.sh`, `walkthroughs/run.sh` |
| A4 | CSV and XLSX review now requires a choice for conflicting family numbers and uncorroborated household address changes. The family comparison shows the existing name, relationship and counts of linked 영가 and event participants. Signed choices preserve both links when creating a new family row. Stale choice, forced rollback and replay checks pass. A combined file can carry distinct household and family choices for the same row. | `prototype/kumgang/transfer.py`, `prototype/kumgang/web.py`, `prototype/run.py`, `prototype/tests/test_round6.py`, `docs/MIGRATION_NOTE.md`, `docs/ADMIN_GUIDE.md` |
| A5 | The restore procedure works from a private backup copy, and two restores from a WAL-origin backup preserve its SHA-256 and create no sidecars beside the original. Existing databases now require an authenticated administrator for `--add-user`. The audit records actor ID and username, the new username and role, or the bootstrap marker during initialization. The walkthrough setup supplies its own temporary administrator credentials. | `prototype/kumgang/maintenance.py`, `prototype/kumgang/auth.py`, `prototype/run.py`, `walkthroughs/run_walkthroughs.py`, `prototype/README.md`, `docs/ADMIN_GUIDE.md` |
| C | Updated all eight affected parity rows with named tests, screenshot provenance and remaining gaps. The K01–K26 workflow table adds roles, inputs, saved results, outputs, correction paths and evidence tags. The K17 question now explicitly covers month-end and leap-year boundaries. | `PARITY_MATRIX.md`, `docs/WORKFLOW_GUIDE.md`, `docs/EVIDENCE_INDEX.md`, `docs/QUESTIONS_FOR_TEMPLE_ADMIN.md` |

The A1–A5 tests are in `prototype/tests/test_round7.py`. The original import-audit test now makes a signed household choice before confirmation because its changed address arrives without corroborating contact. Its audit and escaping assertions are retained. The existing in-process selector check now recognizes level-three headings and prepares an initial, a voided and a reissued receipt for the new browser selectors. The prior scenario G fixture was used unchanged. The two local browser attempts appended SKIP entries to `walkthroughs/output.log`.

Research used `GOAL.md`, `sources/INDEX.md`, both shared read-only references, the local official notices (including data1 posts 68, 79, 80, 81 and 84), the 2004-09-23 archive text and a visual check of official video 10 at 00:27. The guide cites the source locators. Vendor schema, customer exports and regulatory forms remain unconfirmed.

## Commands and results

Each A-step run below used `nice -n 10 bash prototype/run_tests.sh` from the repository root. Logs are local under `STATE/logs/`.

| Run | Exit | Evidence passed | Unit and API passed | Failures | Log |
| --- | ---: | ---: | ---: | ---: | --- |
| A1 first run | 1 | 4 | 153 | 2 | `round7_a1.txt` |
| A1 retry | 0 | 4 | 155 | 0 | `round7_a1_retry.txt` |
| A2 | 0 | 4 | 159 | 0 | `round7_a2.txt` |
| A3 | 0 | 4 | 164 | 0 | `round7_a3.txt` |
| A4 first run | 1 | 4 | 167 | 1 | `round7_a4.txt` |
| A4 retry | 0 | 4 | 168 | 0 | `round7_a4_retry.txt` |
| A5 | 0 | 4 | 173 | 0 | `round7_a5.txt` |
| Final | 0 | 4 | 174 | 0 | `round7_final.txt` |

The A1 retry restored compatible lower-version error wording and used a fresh buffered HTTP connection for the calendar request. The A4 retry updated the existing audit test to take the new signed review path.

- `nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_round7.py' -v` exited 0. All 24 Round 7 tests passed. `STATE/logs/round7_named.txt`.
- `python3 prototype/tests/check_evidence.py` exited 0 with 4 passed. Both the matrix ID diff and the per-ID guide diff against the read-only map exited 0. The matrix has 21 IN-PROGRESS, 5 TODO and 0 VERIFIED.
- `nice -n 10 bash walkthroughs/run.sh` exited 77 on both attempts. The runner reported 0 passes, 0 failures and 7 skips per attempt because the launcher could not bind local TCP in the sandbox. The in-process HTML label test passed in the final suite. No Round 7 PNG was generated. `STATE/logs/round7_walkthroughs_final.txt`.
- `bash tools/package.sh --output "$PWD/STATE/logs/k7.zip"` exited 1 because the required `d_statement_reissued.png` was absent. There was no candidate at that path. The missing RUN block fixture also returned nonzero and produced no ZIP, as asserted by `test_package_rejects_missing_run_block`. Used a path inside the workspace for this acceptance command.
- `nice -n 10 bash tools/check_release.sh "$candidate" "$approved"` exited 0 on a temporary copy of the previous Round 6 ZIP. The clean extraction matched the manifest, `--reset --check --port 0` succeeded, and its 3 release evidence checks and 150 unit/API tests passed. The promoted copy matched the previous ZIP byte for byte. `STATE/logs/round7_previous_install.txt`. Round 7 still needs the fresh browser run for a current clean-install result.
- `sha256sum kumgang-deliverables.zip` reported the same previous-release digest before and after the current package rejection, `40c59166546217bb195165775d7d4fd070ca4d13367f67392514bf3950ae47a1`.
- The prescribed password-pattern scan exited 1 with no matches. Inspected the changed request paths for server-side authorization, SQL bindings and escaped output. The suite exercises wrong roles and direct requests, SQL-shaped input, an HTML-like donor name and escaped import fields. Shell syntax checks exited 0. Scoped `git diff --check -- PARITY_MATRIX.md docs prototype tools walkthroughs` exited 0. The full-tree whitespace check reported a pre-existing trailing space in the driver-owned `LOOP_LOG.md` at line 128.
- `grep -c 'Reviewers are Kiro Opus 5.5 and Codex Sol' GOAL.md STATE/PLAN.md` exited 0 with counts 1 and 2. The assignment line is intact in both files. The owner retains the driver, checklist and release verdict.

### Trace coverage

```sh
nice -n 10 python3 -m trace --count --missing --summary --coverdir STATE/logs/trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'
```

Exit 0 with all 174 tests passing. `STATE/logs/round7_trace_final.txt`.

| Module | Measured | Target |
| --- | ---: | ---: |
| auth | 91% | 88% |
| maintenance | 91% | 88% |
| transfer | 91% | 88% |
| services | 95% | 90% |
| web | 96% | 90% |
| run.py | 35% | 35% |

Coverage is statement tracing. CLI paths tested in child processes do not enter the trace totals.

## Pending verification

- The driver needs to rerun A–G, refresh the 17 prior captures and create `d_statement_reissued.png`. Expected capture count is 18. The package gate requires all 18 hashes before a Round 7 candidate can be checked and promoted.
- K17 renewal and arrears correction are deferred. The terms, date boundaries and correction behavior are documented as evidence and open questions. The schema remains at version 6.
- New address and family identity reviews and the conflicting-donor selection paths have in-process HTTP evidence. Their browser captures remain open. The parity matrix retains the previous successful screenshots and other gaps for review.
- No new 10,000-member benchmark was run in this round. The Round 6 benchmark remains the recorded scale evidence.
- No local prototype server process was left running.

SUMMARY: Round 7 fixes A1–A5 and passes 174 unit/API tests and 4 evidence checks. K17 is deferred, and the browser run and current ZIP await the driver.
