# Round 5 build report

Builder implemented the Round 5 regressions, integrity fixes, release evidence mode, and local transfer workflow. Reviewer assignments and driver-owned files were left with their owners. The parity matrix has 26 rows awaiting reviewer verification.

| Step | Command | Exit | Observed result |
| --- | --- | ---: | --- |
| A initial | `nice -n 10 bash prototype/run_tests.sh` | 1 | 4 evidence checks passed. 104 unit/API ran with 1 failure and 1 error. The donation fixture selected the parent account, and the HTTP edit path needed to preserve omitted fields. |
| A retry | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 104 unit/API passed. |
| B initial | `nice -n 10 bash prototype/run_tests.sh` | 1 | 4 evidence checks passed and 114 unit/API ran with 1 failure. The exact receipt form-control assertion needed the new masked-identifier field. |
| B retry | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 114 unit/API passed. |
| C | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 116 unit/API passed. |
| C release-like tree | `nice -n 10 python3 -`, copying prototype, walkthroughs, docs and matrix into a workspace TemporaryDirectory and invoking `bash prototype/run_tests.sh` | 0 | 3 release evidence and 116 unit/API passed. |
| D focused | `nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_round5.py' -v` | 0 | 29 passed. |
| D full | `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence and 126 unit/API passed, including G's selector check. |
| E browser | `nice -n 10 bash walkthroughs/run.sh` | 77 | 0 passed, 0 failed, 7 skipped. Local TCP bind denied. G screenshots await the driver. |

The round uses an explicit second review after an ambiguous choice. It signs the choice and current record state before confirmation. A local file digest and stored match decisions allow exact re-uploads to reuse the selected household. Old databases that already ran the Round 4 provenance migration cannot recover that provenance from existing records. Existing append-only login audit events from older databases remain in their recorded form.

### Prior assertions updated for the requested behavior

- Existing Round 4 authorization now expects signed-in 404 for nonexistent paths. Route test samples also unescape periods used by the download routes.
- Failed sign-in test expects the Korean placeholder for an unknown account and still checks generic login responses and password exclusion.
- Flag-confirmation test submits the reviewed token and keeps the viewer denial, successful confirmation, audit, label and SMS assertions.
- Restore tests now authenticate an administrator and verify the `maintenance.restore` audit action. Existing restore integrity and preservation assertions remain.
- Receipt form exact matching includes the new masked-ID control. The browser-label check also exercises G's uploaded, reviewed and reconciled pages.


## Delivered

- Fixed memo-only payer edits, signed-in search and print during a concurrent write, failure-safe reset and the Korean 404. A reset uses a private same-directory candidate file and swaps it into place only after initialization succeeds.
- Bound receipt review to the reviewed transaction rows and donor fields. Bound household flag confirmation to the current contact, postal/address fields and flags. Validated existing-file and sidecar permissions, and masked unknown login identifiers.
- Restore checks the full table set, SQLite integrity, foreign keys and the audit chain. It authenticates the current administrator, saves the current database as a separate owner-only pre-restore copy and stages the restore audit record before swapping so the replacement and audit record become visible together. When the account postdates the backup, its current identity is kept in audit details and the restored foreign key may be empty.
- Added admin household/family CSV and XLSX imports with upload limits, row errors, a dry run, explicit choices for ambiguous matches, signed confirmation, rollback, reconciliation and exact-file replay. Added role-gated member and filtered ledger exports. Member contact columns are omitted in clerk downloads, and exports log row counts.
- Added walkthrough G and verified its selectors and workflow via the production HTTP handler with in-process byte streams. Updated the roadmap's affected workflow rows and kept their open items visible.
- Added the original release archive, packaging command, benchmark, administrator guide and operator guide. The package has the prior driver’s 14 original A–F captures and the scripted G workflow. Browser evidence for G awaits the driver.

## Changed files

| Area | Files |
| --- | --- |
| Application | `prototype/kumgang/auth.py`, `db.py`, `maintenance.py`, `services.py`, `transfer.py`, `web.py`, and `prototype/run.py` |
| Tests and benchmark | `prototype/tests/check_evidence.py`, `test_round3.py`, `test_round4.py`, `test_round5.py`, `test_web.py`, and `prototype/bench/bench.py` |
| Walkthrough | `walkthroughs/run_walkthroughs.py`, `REPORT.md` and `output.log` |
| Guides and bookkeeping | `README.md`, `prototype/README.md`, `docs/ADMIN_GUIDE.md`, `USER_GUIDE.md`, `MIGRATION_NOTE.md`, `BENCHMARK.md`, `PARITY_MATRIX.md`, and this report |
| Release | `tools/package.sh` and the gitignored `kumgang-deliverables.zip` |

I read the shared workflow map and public source ledger as local references. The Lesson 12 frame near 01:15 shows Excel변환 and a completed close, and the 2024 update describes standalone Excel saving. The migration guide records the still-unconfirmed vendor interchange formats. I viewed the prior driver’s fictional-data permission denial screenshot before packaging. [Lesson 12](https://www.twotwocom.co.kr/bbs/board.php?bo_table=kumgang&wr_id=12) · [2024 update](https://www.twotwocom.co.kr/bbs/board.php?bo_table=data1&wr_id=84)

## Final commands and outcomes

| Command | Exit | Observed result |
| --- | ---: | --- |
| `nice -n 10 bash prototype/run_tests.sh` | 0 | 4 evidence checks and 130 unit/API tests passed. `STATE/logs/round5_builder_acceptance_full.log` |
| `nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_round5.py' -v` | 0 | 33 passed. `STATE/logs/round5_builder_acceptance_focused.log` |
| `python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py prototype/run.py prototype/bench/bench.py walkthroughs/run_walkthroughs.py` | 0 | All files parsed. |
| `node --check prototype/kumgang/static/app.js`, `bash -n walkthroughs/run.sh`, `bash -n tools/package.sh` | 0 | All syntax checks passed. |
| `bash walkthroughs/run.sh` | 77 | 0 passed, 0 failed, 7 skipped at 07:12:53–54 KST. TCP binding was denied before browser startup. `STATE/logs/round5_builder_walkthrough_final.log` |
| `nice -n 10 bash tools/package.sh` | 0 | Built 48 files and the release manifest. The allowlist, credential-pattern check, archive checksums and member CRCs passed. |
| `unzip -tq kumgang-deliverables.zip` and `unzip -Z1 kumgang-deliverables.zip` | 0 | Integrity passed and 49 entries were listed. `STATE/logs/round5_builder_zip_list.log` |
| Clean extraction with `unzip -q /workspace/kumgang/kumgang-deliverables.zip -d .` in a workspace TemporaryDirectory | 0 | Archive extracted. |
| Clean startup `python3 prototype/run.py --reset --check --port 0` with `KUMGANG_ADMIN_PASSWORD` set to a runtime-generated value | 0 | SQLite integrity `ok`, 1 active administrator, 65 fictional members, mode 0600, schema 5. |
| Clean `bash prototype/run_tests.sh` | 0 | 3 release evidence and 130 unit/API tests passed. `STATE/logs/round5_builder_clean_install.log` |
| `git check-ignore kumgang-deliverables.zip` | 0 | Archive is ignored. |
| `rg -c '^\| K' PARITY_MATRIX.md` | 0 | 26 rows, 21 IN-PROGRESS, 5 TODO, no builder verification. |
| `git diff --check -- prototype walkthroughs docs PARITY_MATRIX.md STATE/BUILD_REPORT.md tools` | 0 | No whitespace errors. |

The source credential-pattern scan used the planned grep and returned 1 for no matches.

```sh
grep -rnIE "KUMGANG_(ADMIN|NEW|ACTOR)_PASSWORD=[^\"$ ]|password *= *['\"][^'\"]+['\"]" prototype/kumgang prototype/run.py prototype/README.md walkthroughs docs
```

The release SHA-256 is `477071954e803db0d4ae6de4e8b34bd71d481f392b962572b8d585a277fcd8c8`. Source and package review covered role and endpoint checks, parameter-bound SQL, HTML escaping, workbook formula neutralization, and ZIP exclusions. The new transfer test `test_import_review_escapes_head_and_search_treats_sql_as_text` exercises an uploaded HTML string and direct malicious search/report input. `test_xlsx_reads_a_shared_string_and_rejects_a_formula` tests a supported Excel input path and formula rejection.

### Benchmark

`nice -n 10 python3 prototype/bench/bench.py --members 10000 --seed 20261122 --db prototype/data/round5-benchmark-final.db` exited 0. The 10,000-member dataset included 3,999 households, 1,339 memorial records, 2,007 registrations and 6,790 ledger records before measured intake. The measured p95 was 69.63 ms for 100 searches and 10.63 ms for 50 intakes. The report took 317.73 ms and XLSX export 688.87 ms. Each met its proposed threshold. The first run hit a seeded closed date and exited 1. The dates were moved to the open part of the month. A subsequent passing run recorded one 10.411-second intake outlier, which did not recur in the final measurement. An overlapping focused test run also timed out one CLI subprocess at 10 seconds. The isolated rerun with a 30-second subprocess allowance passed all 33 cases. [Reproduction details](../docs/BENCHMARK.md)

### Line coverage

```sh
nice -n 10 python3 -m trace --count --missing --summary --coverdir prototype/data/round5-trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'
```

Exit 0 and 130 tests passed. Statement coverage reported by trace was auth 91% (218 measured statements), services 94% (822), maintenance 88% (105), transfer 90% (549), web 95% (1,747) and launcher 36% (144). The launcher figure measures the traced process. CLI subprocess execution is covered by its separate functional tests and is outside those trace counters. `STATE/logs/round5_builder_trace.log`

### Pending and uncertain

- The driver needs to run the actual Chromium A–G scenarios and capture `g_dryrun.png` and `g_reconciled.png`. The current archive contains the A–F captures. The packaging command includes both G files when available.
- The matrix retains unresolved workflow variants and manual handoffs, including K11, K17, K18, K21 and K26. Vendor export, DBF field schemas and true production import compatibility remain unconfirmed. This round implements local member/family import and ledger export. Ledger, memorial and other entity import remains open.
- The risk-based coverage target and driver tie-break/package gate remain with the plan’s deferred and owner-only work. The reviewer assignments are intact in GOAL and PLAN.


SUMMARY: Round 5 fixes and transfer workflows built, 130 unit/API tests passed in source and clean release, and Chromium A–G with G screenshots await the driver after TCP bind denial.
