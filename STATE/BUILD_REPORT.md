# Round 6 build report

Implemented schema-aware backup validation, authenticated missing-file recovery, safer CSV/XLSX import, and K20 donor statements. The working tree passed 4 evidence checks and 150 unit/HTTP checks. All 7 browser scenarios were skipped by the builder environment. The new release ZIP is awaiting the driver's browser capture and clean-extraction run.

## Work delivered

- A, K01–K03. Backup validation checks the snapshot's declared schema on disk and runs migration on a temporary copy. The migrated copy is checked for required tables and columns, SQLite integrity, foreign keys and the audit chain. The saved backup retains its source schema and bytes. Restoring a schema-4 backup over schema 4, 5 or 6 produces schema 6. Existing destinations require their own active administrator and save a pre-restore copy. A missing destination authenticates the backup administrator, clears old sessions and login attempts, creates a 0600 database and records the backup digest and recovery marker. Corrupt data is rejected before replacing the destination.
- B, K01/K04/K05. Schema 6 stores an applied hash for each accepted household group and member row. Byte-identical imports preserve subsequent edits and deletions made through the app. Existing schema-5 mappings use the recorded file digest. New file bytes go through ordinary matching. A numbered record with a different whitespace-normalized head or conflicting known phone numbers requires a signed review choice. The review shows escaped field diffs. The audit stores IDs, actions and field names for up to 500 changed records, plus a count beyond the limit. CSV and XLSX share the editor's 1–40 character relationship rule.
- C. Walkthroughs stage screenshots and update the report with run counts, KST timestamps and screenshot SHA-256 values and sizes after all scenarios pass. The package requires the full screenshot list and every referenced capture. It checks hashes against the generated report where present. The browser wrapper packages after a passing run, verifies the extracted manifest, initializes a clean database, runs the packaged tests and logs the ZIP SHA-256 when all checks pass.
- D, K20. Receipt history offers date, receipt-number and amount sorts. Staff can select entries from a single household, donor name and donation year for print preview. Active issue totals are shown in digits and Korean, with a seal placeholder. Cancelled entries appear separately and contribute zero to the total. Server roles limit statements to 관리자 and 종무원. Default sorting is newest first, with descending receipt number and amount for the other options.
- E. All 26 workflow IDs match the shared map. K01, K02, K03, K04, K05 and K20 cite the new tests and retain their evidence gaps. The matrix remains at 21 IN-PROGRESS, 5 TODO and 0 VERIFIED. The owner’s reviewer assignments remain intact in GOAL.md and STATE/PLAN.md. Driver code, commits, tags and pushes were left to their owners.

## Commands and outcomes

Each shell command ran from `/workspace/kumgang`. Detailed local command logs are in `STATE/logs/round6-*.log`.

| Step | Command | Exit | Recorded outcome |
| --- | --- | ---: | --- |
| A initial | `nice -n 10 bash prototype/run_tests.sh` | 1 | 4 evidence checks passed. 136 unit/HTTP checks ran with one fixture error. At that point the test enumerated the schema-5 destination twice. |
| A rerun | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 136 unit/HTTP checks passed after deduplicating destination versions. |
| B initial | `nice -n 10 bash prototype/run_tests.sh` | 1 | 4 evidence checks passed. 141 unit/HTTP checks ran with two failures from test form submissions missing the browser's 신도 구분 and 음양 values. |
| B rerun and C | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 143 unit/HTTP checks passed after submitting those values. The package missing-file and report digest tests passed. |
| D initial | `nice -n 10 bash prototype/run_tests.sh` | 1 | 4 evidence checks passed. 147 unit/HTTP checks ran with one failure because the walkthrough-label fixture consumed the receipt candidate before inspecting the issuance form. |
| D rerun | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 147 unit/HTTP checks passed after inspecting labels before issuance. |
| E final | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 150 unit/HTTP checks passed, including 20 Round 6 tests and the walkthrough selector check. |
| E focused | `nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_round6.py' -v` | 0 | 20 passed, 0 failed. |
| A manual backup | `python3 prototype/run.py --db prototype/data/round6-cli-m_uz6msa/v4.db --backup prototype/data/round6-cli-m_uz6msa/v4.bak` | 0 | Schema-4 fixture backed up. The test also checked the backup version and original SHA-256. |
| A manual recovery | `python3 prototype/run.py --db prototype/data/round6-cli-m_uz6msa/live.db --restore prototype/data/round6-cli-m_uz6msa/v4.bak --actor admin` | 0 | The target did not exist. The fixture administrator authenticated using a generated `KUMGANG_ACTOR_PASSWORD`. The test separately asserts the recovery audit, file mode, valid audit chain, successful HTTP sign-in and refusal with a wrong password. |
| Syntax | `python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py prototype/run.py walkthroughs/run_walkthroughs.py` | 0 | Python syntax checks passed. |
| Syntax | `node --check prototype/kumgang/static/app.js`, `bash -n walkthroughs/run.sh`, `bash -n tools/package.sh` | 0 each | JavaScript and both shell scripts parsed. |
| C/D browser | `nice -n 10 bash walkthroughs/run.sh` | 77 | 0 passed, 0 failed, 7 skipped. A direct Python socket check confirmed `PermissionError: [Errno 1] Operation not permitted` at TCP socket creation. No walkthrough servers remained. |
| C package | `bash tools/package.sh` | 1 | Correctly listed `walkthroughs/screenshots/d_donor_statement.png` as missing. The clean ZIP extraction suite and package digest log line await the driver's successful browser run. |
| C existing ZIP inspection | `unzip -tq kumgang-deliverables.zip` and `unzip -l kumgang-deliverables.zip \| grep -c 'walkthroughs/screenshots/.*\.png'` | 0 each | The pre-existing 07:28 ZIP passed the archive check and has 14 captures. A current release needs 17. |
| C clean source launcher | `python3 prototype/run.py --db prototype/data/round6-install-uaftif1t/clean.db --reset --check --port 0` | 0 | Generated-password environment, new temporary DB, mode 0600. This covered a fresh start from the current source tree. |
| Scale | `nice -n 10 python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db prototype/data/round6-benchmark.db` | 0 | Four thresholds met. Search p95 75.60 ms (≤300), intake p95 8.93 ms (≤300), monthly report 190.89 ms (≤1,000), and member XLSX 779.78 ms (≤5,000). This used 10,000 fictional members, 3,999 households and 6,790 starting ledger rows. |
| Secrets | `grep -rnIE "KUMGANG_(ADMIN\|NEW\|ACTOR)_PASSWORD=[^\\"$ ]\|password *= *['\\"][^'\\"]+['\\"]" prototype/kumgang prototype/run.py prototype/README.md walkthroughs docs tools` | 1 | No matching password literals. Admin-only import, statement role checks, HTML escaping, parameterized ID filters and sort rejection are covered by the HTTP tests. |
| Matrix | `rg -c '^\| K' PARITY_MATRIX.md` and `diff -u <(rg -o '^\| K[0-9]{2}' PARITY_MATRIX.md \| cut -c3-) <(rg -o '^### K[0-9]{2}' /workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md \| cut -c5-)` | 0 each | 26 rows and exact workflow ID order. |
| Diff | `git diff --check -- prototype walkthroughs docs PARITY_MATRIX.md STATE/BUILD_REPORT.md tools` | 0 | No whitespace errors. |

The manual fixture and clean-install paths above used workspace temporary directories that were removed after the checks. Passwords were generated in memory and omitted from command output.

## Statement coverage

`nice -n 10 python3 -m trace --count --missing --summary --coverdir STATE/logs/trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'` exited 0 with 150 tests passed. The initial 147-test measurement put maintenance at 85%. The final suite adds missing-file session invalidation, foreign-key and audit-chain corruption, and a failed migration of the scratch copy.

| Module | Measured | Target |
| --- | ---: | ---: |
| auth | 91% | 88% |
| db | 93% | — |
| maintenance | 91% | 88% |
| services | 94% | 90% |
| transfer | 92% | 88% |
| web | 95% | 90% |
| run.py | 36% | 35% |

The trace covers in-process Python statements. The CLI subprocess assertions are counted as tests and their process coverage is outside these figures.

## Test fixture updates

- Round 5 dry-run still asserts an update with no business writes. It now uses a changed address and a matching phone. The idempotence case explicitly chooses the existing household for a changed phone and continues to assert totals, audit, stale token rejection and replay behavior.
- Round 5 invalid-import coverage now rejects an empty relationship on a named family row. The earlier whitelist rejection was retired because valid free-text relationships are required. Invalid phone/date and blocked confirmation checks are preserved.
- Round 3's browser selector test now exercises the receipt history checkbox, statement button, preview heading and named total group. It inspects the existing issuance-form selectors before issuing the receipt. In-process HTTP tests also assert the Korean total and printed values.

## Files changed

- Runtime: `prototype/kumgang/auth.py`, `db.py`, `maintenance.py`, `services.py`, `transfer.py`, `web.py` and `prototype/run.py`.
- Tests: `prototype/tests/test_round3.py`, `test_round5.py`, `test_round6.py`, `fixtures/schema_v4.sql` and `coverage_target.md`.
- Release and evidence: `tools/package.sh`, `walkthroughs/run.sh`, `run_walkthroughs.py`, `REPORT.md` and `output.log`, `PARITY_MATRIX.md` and this report.
- Guides: `docs/ADMIN_GUIDE.md`, `EVIDENCE_INDEX.md`, `MIGRATION_NOTE.md`, `QUESTIONS_FOR_TEMPLE_ADMIN.md`, `USER_GUIDE.md` and `WORKFLOW_GUIDE.md`.

## Pending and uncertain

- Round 6 A–G captures and the matching generated run block, current ZIP, SHA-256 log line and clean ZIP installation results await the driver. The historical `g_dryrun.png` was visually inspected. It shows a fictional row with **검토 필요**, an unselected decision and the **선택 검토** action. It predates the new numbered-collision diff. The new `d_donor_statement.png` awaits the driver. The amount and seal placeholder were verified through the HTTP handler.
- K20's exact 3.0 print fields, same-name donor identification, cancellation and reissue rules remain open. The statement currently groups by household, stored donor name and year. Prototype CSV/XLSX remains a local documented interchange format. Vendor formats and operational-record imports are open.
- Stretch S1–S3 were deferred while core browser and package verification remains outstanding. H8 remains owner-only. The existing parity gaps and checklist were preserved.

SUMMARY: Round 6 recovery, import and K20 changes passed 150 unit/HTTP tests and 4 evidence checks. Browser captures and the current ZIP await the driver because local TCP is blocked.
