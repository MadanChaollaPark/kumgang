# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-26 07:25 KST at Round 8 planning (next-run round 1; contract-first, 8 lanes in `STATE/logs/iter08_lanes.json`). Inputs: STATE/REVIEW.md (Round 7: FAIL, both reviewers; Tests PASS; restore regression), `STATE/logs/iter08_review_sol.log` (first Round 8 attempt: no plan produced, PARTIAL, no code change), driver pre-review runs 2026-11-25 (unit/API 174 OK; walkthroughs A–G passed 08:46:32–47 KST, 18 captures, ZIP `a1422951…e976`), map K01–K26 (revision 2026-11-22 09:40, unchanged; ID diff exit 0), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED). Planner baseline after freezing contracts: `bash prototype/run_tests.sh` exit 0 (187 tests); `bash walkthroughs/run.sh` exit 0 in a scratch copy (07:17:17–27 KST).

Reviewer policy (GOAL.md): Kiro Opus 5.5 and Codex Sol audit at high reasoning effort every third next-run round and in packaging mode; a single reviewer otherwise.

## Round 7 review findings → Round 8 status
| # | Finding | Map/DoD | Status | Evidence / plan |
|---|---|---|---|---|
| J1 | REGRESSION: restore replaced a newer-schema destination (`maintenance.py` destination_damage) | K01, DoD 4 | FIXED by planner, awaiting driver run | `test_restore_refuses_newer_schema_destination_without_changes` passes (planner run) |
| J2 | Import replay reports a skipped family row as applied (`transfer.py:627-634`) | K04–K06, DoD 2/4 | TODO | PLAN 3.1 lane foundation-import |
| J3 | Refused `--add-user` still migrated the file (`run.py`) | K01, DoD 3 | FIXED by planner, awaiting driver run | `test_refused_add_user_leaves_older_schema_files_unchanged` |
| J4 | Release gate accepted any positive pass count (`tools/package.sh:53`) | D7, DoD 5/6 | FIXED by planner, awaiting driver run | `test_package_rejects_pass_count_below_scenario_count`; gate now uses discovered scenario count and PNG list |
| J5 | `a_spirit.png` full-page capture shows the skip link (cosmetic) | WT-a | OPEN (frozen walkthrough; next planner) | — |
| J6 | Matrix provenance stale; K20 reissue capture unlinked | DoD 1 | VERIFIED (planner) | Header cites 2026-11-25 08:46 driver run; K20 links `d_statement_reissued.png`; ID diff exit 0 |
| J7 | First Round 8 attempt produced no plan; reviewer-policy check stale | process | VERIFIED (planner) | Fresh STATE/PLAN.md; acceptance 7 greps the current GOAL.md phrase |
| I9 | Import audit lists record IDs only for the first 500 | DoD 3 | TODO | PLAN 3.1 (`import_change`) |
| H8 | Driver tie-break / package-currency gate | DoD 6 | TODO (owner only) | Not agent work |

Round 7 plan items I1–I8 are VERIFIED within their named Round 7 tests (both reviewers reran 174 tests, exit 0). The exceptions are I1, whose newer-destination part is J1, I3, whose count part is J4, and I7, whose side-effect part is J3.

## Round 8 lanes (TODO → IN-PROGRESS when the lane's named tests pass; VERIFIED only after the driver run and reviewer check)
| Lane | Workflow | Status | Named tests / capture |
|---|---|---|---|
| foundation-import | FOUNDATION (K04–K06, I9) | TODO | PLAN 3.1 · `foundation_skip_replay.png` |
| k17-term | K17 | TODO | PLAN 3.2 · `k17_extended.png`, `k17_adjusted.png` |
| k26-49jae | K26 | TODO | PLAN 3.3 · `k26_plan_print.png` |
| k11-sinsu | K11 | TODO | PLAN 3.4 · `k11_reading.png` |
| k18-rites | K18 | TODO | PLAN 3.5 · `k18_rite_print.png` |
| k21-member-receipt | K21 | TODO | PLAN 3.6 · `k21_two_copies.png` |
| k24-accounting | K24 | TODO | PLAN 3.7 · `k24_closed.png`, `k24_schedule.png` |
| k25-messaging | K25 | TODO | PLAN 3.8 · `k25_review.png`, `k25_archived.png` |

## Shared contracts (frozen at Round 8 planning)
| # | Contract | Status | Evidence |
|---|---|---|---|
| C1 | Schema 7 + version-aware snapshot structure | VERIFIED (planner) | `test_schema7_*`, `test_snapshot_structure_does_not_require_schema7_parts_from_older_files`, `test_term_columns_backfill_from_event_on_upgrade`; Round 6/7 restore tests still pass |
| C2 | Lane routes, roles, audit, menus, entry links | VERIFIED (planner) | `test_domain_routes_have_roles_handlers_and_no_core_overlap`, `test_anonymous_domain_requests_redirect_or_401`, `test_denied_domain_requests_are_403_and_audited`, `test_core_pages_render_lane_entry_links_and_menu` |
| C3 | Print interface (`print_document`, `(직인)`) | Documented | docs/CONTRACTS.md |
| C4 | Test + walkthrough discovery, `--only` builder runs, release count gate | VERIFIED (planner) | `test_lane_scenarios_follow_discovery_contract`, `test_package_rejects_pass_count_below_scenario_count`; scratch `--only k17` probe exit 0 |
| C5 | No network clients in lane modules | VERIFIED (planner) | `test_domain_modules_have_no_network_clients` |

## Definition of Done (expanded)
| DoD | Requirement | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| 1 | Full workflow parity (K01–K26) | IN-PROGRESS | 0/26 VERIFIED, 21 IN-PROGRESS, 5 TODO (K11 K17 K18 K21 K26). A–G pass (2026-11-25 driver). Round 8 lanes target all five TODO rows plus K24 and K25. |
| 2 | Eliminate copy-paste | IN-PROGRESS | Intake→ledger, receipt-line reuse, group→print/outbox, import with ambiguity review tested. Open: I4 I5; the map's **Manual** handoffs (K03 K05 K06 K15 K19 K21 K23 K24 first). |
| 3 | Access and audit | IN-PROGRESS | Scrypt hashes, hashed expiring sessions, server roles, role-change invalidation, hash-chained audit, direct-request denial, missing-file recovery with backup admin (Round 6 tests). Open: I7, I9. |
| 4 | Data reliability | FAIL (Round 7, J1) → fix awaiting driver | Open: I1 I4 I5 I6; operational-record (ledger/registration) CSV/XLSX import with reconciliation and rollback; legacy formats unconfirmed (docs/MIGRATION_NOTE.md). |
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
| P13 | run_tests.sh exit 0 | VERIFIED (Round 7 tree; planner baseline) | driver `iter08_pre_review_unit_api_tests.txt`: 174 OK, EXIT=0; planner after contracts: 187 OK, exit 0 |
| P14 | Sign-in, roles, sessions, audit | IN-PROGRESS | Round 4–6 tests + F. I7 I9 open |
| P15a | Local SQLite backup/restore | FIXED (J1), awaiting driver | Schema-4 backup/restore, missing-file recovery, missing-column refusal pass (Round 6). I1 (regression) and I6 open |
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
Round 8 lanes: K11 K17 K18 K21 K24 K25 K26 + FOUNDATION import. Deferred · K15 payment matching and recurring periods · K19 selected/all-total modes, seal controls · K23 closing reconciliation queue + ledger-export browser capture (stretch S2) · K24 month/year close, 계표, 결의서, 총계정원장, signer presets · print variants K08/K12/K13 · K02 calendar navigation · K25 recipient review/templates/outbox capture · operational CSV/XLSX import · W3 per-ID guide (PLAN C2) · I9 import audit cap.

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login to external services; SMS stub only; no decompiling; fictional data only; own layout and print forms; no passwords or secrets committed. driver.py, GOAL.md role assignment and LOOP_LOG.md untouched by agents.
