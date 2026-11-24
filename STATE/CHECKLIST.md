# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-24 13:45 KST at Round 7 planning (next-round cutoff 2026-11-24 18:50:17 KST; packaging mode from 17:50:17). Inputs: STATE/REVIEW.md (Round 6: FAIL, both reviewers agree on attempt 3; Tests PASS; merged Regressions NONE, but Sol reproduced a damaged-destination restore regression vs Round 5 `c1c7988`, treated here as a regression), driver gate (unit_api exit 0, 4 evidence checks + 150 tests, `STATE/logs/iter06_unit_api_tests.txt`; walkthrough exit 0, A–G passed 19:31:32–44 KST, 17 captures, ZIP `effdb4fa…e164`, `STATE/logs/iter06_walkthrough_tests.txt`), Opus reviewer re-run 22:12:14–29 KST replaced PNGs and ZIP (`40c59166…47a1`, 17/17 hashes match REPORT.md), map K01–K26 (revision 2026-11-22 09:40, unchanged; ID `diff` vs matrix exit 0), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED; orchestrator applied the Round 6 reviewer updates at 13:40). Background jobs finished: work/media.log ends TRANSCRIBE_DONE, work/archive.log ends ARCHIVE_DONE 2339. Statuses apply to the scope of each row.

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

## Round 6 review findings → Round 7 status
| # | Finding (STATE/REVIEW.md, Round 6) | Map/DoD | Status | Round 7 plan step |
|---|---|---|---|---|
| I1 | REGRESSION (Sol): valid backup cannot be restored over a damaged destination (missing `schedule.title`); Round 5 exit 0, Round 6 exit 1, message blames the backup (`maintenance.py:147`, `validate_integrity` wording) | K01 K02 K03, DoD 4 | TODO | PLAN A1 |
| I2 | Donor statement aggregates receipts with different `donor_birth` under one name (`services.py:970-991`); reviewer probes on `ids=` and household/year/donor both returned 200 with a combined total | K19 K20, DoD 1/5 | TODO | PLAN A2 |
| I3 | `tools/package.sh` passes with missing/empty RUN block (`run_images` empty skips checks); ZIP replaced before clean-extraction check in `walkthroughs/run.sh` | D7, DoD 5/6 | TODO | PLAN A3 |
| I4 | Import: family row with an existing 가족번호 but different name/relationship overwrites a linked person without review (`transfer.py:509`) | K05 K06, DoD 2/4 | TODO | PLAN A4 |
| I5 | Import: same number + same head, no contact columns, address change classified 수정 without match choice (`transfer.py:546-550`) | K04, DoD 2/4 | TODO | PLAN A4 |
| I6 | WAL-origin backup leaves `-wal`/`-shm` beside the backup after restore; second restore refused | K01, DoD 4 | TODO | PLAN A5 |
| I7 | Post-bootstrap `--add-user` creates accounts (incl. 관리자) without an authenticated actor; audit actor empty | K01, DoD 3 | TODO | PLAN A5 |
| I8 | README restore text ("newer destination cannot be used") stale; ADMIN_GUIDE lacks damaged-destination recovery | D8, DoD 5 | TODO | PLAN A1 docs |
| I9 | Import audit lists record IDs/fields only for the first 500 records, then a count | DoD 3 | TODO (stretch S3) | Open; record in matrix |
| I10 | Matrix header and screenshot provenance stale (Round 5) | DoD 1 | VERIFIED (orchestrator, 13:40) | `grep -c '09:10 KST' PARITY_MATRIX.md` → 0; `grep -c 'Round 6 review (open)' PARITY_MATRIX.md` → 8; 26 rows, ID `diff` exit 0; 21 IN-PROGRESS / 5 TODO; every linked PNG exists |
| H8 | Driver tie-break / package-currency gate | DoD 6 | TODO (owner only) | Not agent work: only the owner may change driver.py |

Round 5 findings H1, H2, H3, H5, H7: VERIFIED within their named Round 6 tests (Sol, Round 6 review; 150 tests pass in driver run). H4: household-number review VERIFIED (`test_import_number_collision_requires_choice_and_shows_current_head`, `_xlsx`); family-number collision still open → I4; no-contact address case → I5. H6/H9: 17 PNGs bound to the REPORT run block and ZIP (driver 19:31 run; reviewer 22:12 run, 17/17 match); release failure handling still open → I3.

## Definition of Done (expanded)
| DoD | Requirement | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| 1 | Full workflow parity (K01–K26) | IN-PROGRESS | 0/26 VERIFIED, 21 IN-PROGRESS, 5 TODO (K11 K17 K18 K21 K26). A–G pass (Round 6 driver). I2 open on K20. Round 7 adds K17 (PLAN B) and K26 stretch. |
| 2 | Eliminate copy-paste | IN-PROGRESS | Intake→ledger, receipt-line reuse, group→print/outbox, import with ambiguity review tested. Open: I4 I5; the map's **Manual** handoffs (K03 K05 K06 K15 K19 K21 K23 K24 first). |
| 3 | Access and audit | IN-PROGRESS | Scrypt hashes, hashed expiring sessions, server roles, role-change invalidation, hash-chained audit, direct-request denial, missing-file recovery with backup admin (Round 6 tests). Open: I7, I9. |
| 4 | Data reliability | FAIL (Round 6, I1) → TODO | Open: I1 I4 I5 I6; operational-record (ledger/registration) CSV/XLSX import with reconciliation and rollback; legacy formats unconfirmed (docs/MIGRATION_NOTE.md). |
| 5 | Operator experience and release | IN-PROGRESS | Korean UI, Alt shortcuts, sanitized logs, receipt preview/history/statement, guides, one-command run, clean ZIP init (Round 6 driver). Open: I2 I3 I8; print variants K08/K12/K13; K24 계표/결의서/총계정원장. |
| 6 | Verification and security | IN-PROGRESS | Both suites exit 0 (Round 6 driver). Sol trace: auth 91, maintenance 91, transfer 92, services 94, web 95, run.py 36 (targets in `prototype/tests/coverage_target.md` met). Open: I3, reviewer probe I2 must become a passing test, browser run from clean extraction, H8 (owner). |
| 7 | Scale (10,000 members) | VERIFIED | docs/BENCHMARK.md; Sol Round 6 run `bench.py --members 10000 --seed 20261122`: search p95 57.68 ms (≤300), intake p95 5.58 ms (≤300), monthly report 143.02 ms (≤1000), XLSX 337.11 ms (≤5000); Linux x86_64, 8 CPU, Python 3.13.5, SQLite 3.46.1. |

## 0. Evidence base (inputs)
| # | Item | Status | Evidence / note |
|---|---|---|---|
| E1 | 12 videos + info.json | VERIFIED | sources/videos/*.mp4 (12) |
| E2 | Frames every 3 s | VERIFIED | work/frames/NN_* (414 frames) |
| E3 | Frames viewed + notes work/notes/01..12.md | VERIFIED | 12 files with frame refs |
| E4 | OCR → work/ocr/ | VERIFIED | 12 dirs + 12 NN_*.md |
| E5 | Transcripts | VERIFIED | work/media.log ends TRANSCRIBE_DONE (checked 13:30); near-empty, frames are primary |
| E6 | Archive snapshots fetched | VERIFIED | work/archive.log ends ARCHIVE_DONE 2339 (checked 13:30) |
| E6b | Archive snapshots converted/read | VERIFIED | 2,003 conversions, 2,329 snapshots |
| E7 | Boards data1/data2/notice/qna | VERIFIED | sources/boards/* |
| E8 | sources/INDEX.md gaps | VERIFIED | no "still in progress" |
| E9 | Product board print kinds/sizes | VERIFIED | WORKFLOW_GUIDE 인쇄 절 (EV-123~127) |
| E10 | Shared map + public source notes read | VERIFIED | KUMGANG_WORKFLOWS.md (09:40 rev, 26 IDs), PUBLIC_SOURCES_KUMGANG.md (2026-11-21 18:57) |

## 1. docs/WORKFLOW_GUIDE.md
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| W1 | Section per module | VERIFIED (draft) | `grep '^## '` |
| W2 | Exact Korean labels + EV ids | VERIFIED (draft) | 135 indexed claims (Sol, Round 6) |
| W3 | Who / inputs / saved / prints / correction path per K01–K26 | IN-PROGRESS | Both reviewers: per-ID account missing. PLAN C2 |
| W4 | Observed/Inferred/Needs confirmation tags | VERIFIED (draft) | every bullet tagged |

## 2. prototype/
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| P1 | One-command run, README | VERIFIED | `python3 prototype/run.py`; `--reset --check --port 0` from clean extraction (Sol, Round 6) |
| P2 | Own design, Korean UI, keyboard | IN-PROGRESS | A and G show focus/Tab/Enter and Alt shortcuts; other routes unverified |
| P3 | Fictional seed data | VERIFIED | seed.py |
| P4 | 축원 입력/수정/삭제/검색 + 가족·영가 | IN-PROGRESS | Scenario A; I4 I5 open |
| P5 | 행사설정 + 행사접수 + 등 위치 + 미수 + 입금 | IN-PROGRESS | Scenario B. K17 = PLAN B |
| P6 | 종무 일일 수입/지출 + 결산 + 현황 | IN-PROGRESS | Scenario C. Month/year close open (K24) |
| P7 | 기부금영수증 + print HTML + 직인 + 발급내역 + 명세서 | IN-PROGRESS | Scenario D incl. d_donor_statement.png (Round 6 driver). I2 open |
| P8 | Print previews 축원문/영가축원문/등표/위패/봉투·라벨 | IN-PROGRESS | Scenario E (축원문). Other variants open |
| P9 | 생일 검색 + 편지 | IN-PROGRESS | handler tests; K10 variants open |
| P10 | 모듬 일괄 | IN-PROGRESS | handler tests; K09 variants open |
| P11 | SMS stub outbox only | IN-PROGRESS | `test_sms_source_has_no_network_clients`; outbox browser capture open |
| P12 | 일정, 회계 월/년·계표, 신수보기, 전체신도검색 | IN-PROGRESS | K11, K26 TODO; K24 reports open |
| P13 | run_tests.sh exit 0 | VERIFIED (Round 6 tree) | driver `iter06_unit_api_tests.txt`: 150 OK, EXIT=0; both reviewers reran exit 0 |
| P14 | Sign-in, roles, sessions, audit | IN-PROGRESS | Round 4–6 tests + F. I7 I9 open |
| P15a | Local SQLite backup/restore | FAIL → TODO | Schema-4 backup/restore, missing-file recovery, missing-column refusal pass (Round 6). I1 (regression) and I6 open |
| P15b | CSV + XLSX import/export, dry run, reconciliation, rollback | IN-PROGRESS | G + Round 5/6 import tests. I4 I5 open; operational-record import open |
| P16 | 10k benchmark | VERIFIED | see DoD 7 |

## 3. walkthroughs/
| # | Scenario | Status | Evidence |
|---|---|---|---|
| WT-a | 축원 입력 + 가족 + 영가 | VERIFIED (scripted scope) | Round 6 driver 19:31 통과; a_*.png (bytes from 22:12 reviewer run, hashes in REPORT.md) |
| WT-b | 인등 접수 + 등 위치 + 미수 → 입금 | VERIFIED (scripted scope) | b_intake/b_paid.png. PLAN B adds b_extend.png |
| WT-c | 일일 수입지출 결산 | VERIFIED (scripted scope) | c_ledger/c_closed.png |
| WT-d | 기부금영수증 출력 + 명세서 | VERIFIED (scripted scope: one active receipt) | d_receipt_preview/d_receipt_history/d_donor_statement.png. Cancelled section + reissue capture = PLAN A2 |
| WT-e | 전체신도 인쇄/축원문 preview | VERIFIED (scripted scope) | e_print_hub/e_chukwon_preview.png |
| WT-f | log + screenshots + REPORT.md | VERIFIED (run block) / IN-PROGRESS (gate) | REPORT RUN block 22:12:14–29, 17 hashes. Gate I3 open |
| WT-g | Sign-in / role denial / audit (F) | VERIFIED (scripted scope) | f_*.png |
| WT-h | run.sh portable Python + SKIP 77 | VERIFIED | Sol Round 4; builder Round 6 exit 77 on socket PermissionError |
| WT-i | Scenario G · 가져오기 → 확정 → 내보내기 | VERIFIED (scripted scope: member import) | g_dryrun.png, g_reconciled.png (27→28 households, 67→68 family). I4/I5 not covered |

## 4–7. Other deliverables
| # | Item | Status | Evidence |
|---|---|---|---|
| D4 | docs/MIGRATION_NOTE.md | IN-PROGRESS | Vendor export/schema unavailable (stated). Update for I1 I4 I5 I6 |
| D5 | docs/QUESTIONS_FOR_TEMPLE_ADMIN.md | VERIFIED (document scope) | covers all 26 IDs (Sol) |
| D6 | docs/EVIDENCE_INDEX.md | VERIFIED (tree + release scope) | 135 rows; release-mode check passes |
| D7 | kumgang-deliverables.zip | IN-PROGRESS | Current ZIP `40c59166…47a1` valid (17/17 hashes, clean init + 150 packaged tests, Sol). Gate I3 open |
| D8 | Admin guide + user guide | IN-PROGRESS | Startup and supported routines covered; restore text stale (I8); remaining routines open |

## Open workflow work (deferred, ordered by reviewer priority)
TODO K11 K18 K21 (K17 = PLAN B, K26 = stretch S1) · K15 payment matching and recurring periods · K19 selected/all-total modes, seal controls · K23 closing reconciliation queue + ledger-export browser capture (stretch S2) · K24 month/year close, 계표, 결의서, 총계정원장, signer presets · print variants K08/K12/K13 · K02 calendar navigation · K25 recipient review/templates/outbox capture · operational CSV/XLSX import · W3 per-ID guide (PLAN C2) · I9 import audit cap.

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login to external services; SMS stub only; no decompiling; fictional data only; own layout and print forms; no passwords or secrets committed. driver.py, GOAL.md role assignment and LOOP_LOG.md untouched by agents.
