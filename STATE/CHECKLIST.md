# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-27 KST at Round 11 planning (next-run round 4; PACKAGE_MODE, contract-first, 1 serial lane `pilot-release` in `STATE/logs/iter11_lanes.json`). Inputs: STATE/REVIEW.md (iter10 FAIL, tests PASS, regressions FOUND, row gate kept none/withheld none), `STATE/logs/iter10_review_sol.log`, `LOOP_LOG.md` (iter10 builders stopped on a Codex 401 token expiry; k26, foundation-import, k18, k21, k25 partials integrated; k11, k17, k24 partials failed their lane tests; VERIFIED=0 IN-PROGRESS=24 TODO=2), owner close-out focus 2026-11-26, map K01–K26 unchanged.

Reviewer policy (GOAL.md): Kiro Opus 5.5 and Codex Sol audit at high reasoning effort every third next-run round and in packaging mode (this round: dual audit).

## Round 10 review findings → Round 11 status
| # | Finding | Map/DoD | Status | Evidence / plan |
|---|---|---|---|---|
| R11-1 | Import audit digest accepted ID 1→1.5; nonnumeric ID raised ValueError | FOUNDATION, DoD 3 | FIXED by planner (contract), awaiting driver run | `test_import_audit_rejects_altered_or_malformed_detail_ids` |
| R11-2 | K25 birthday handoff ignored the reviewed filters | K25, DoD 2 | Contract link FIXED by planner (`{filters}`); handler in lane pilot-release | PLAN 3.2 `test_k25_birthday_handoff_keeps_reviewed_filters` |
| R11-3 | K18 patron change replaced a custom inscription | K18 | Lane pilot-release | PLAN 3.1 `test_k18_patron_change_keeps_custom_inscription` |
| R11-4 | Linked-rite CSV/XLSX import dropped the linked rite and saved nothing | FOUNDATION, DoD 4 | OPEN, deferred (lane cap 1, PACKAGE_MODE) | iter10 review; `transfer.py` planning/commit |
| R11-5 | K11, K17, K24 placeholders; iter10 partial patches fail lane tests (422) | K11, K17, K24 | OPEN, deferred | `STATE/logs/iter10_{k11-sinsu,k17-term,k24-accounting}.patch`; iter08 saved patches |
| J5 | `a_spirit.png` full-page capture shows the skip link (cosmetic) | WT-a | OPEN (frozen core capture) | — |
| H8 | Driver tie-break / package-currency gate | DoD 6 | TODO (owner only) | Not agent work |

## Round 11 lane (VERIFIED only after the driver run and reviewer check)
| Lane | Workflow | Package | Status | Named scenario / capture |
|---|---|---|---|---|
| pilot-release | K18 | custom inscription kept on patron change | TODO | PLAN 3.1 · `k18_rite_list.png`, `k18_rite_print.png`, `k18_custom_kept.png` |
| pilot-release | K25 | birthday audience follows reviewed filters | TODO | PLAN 3.2 · `k25_handoff.png`, `k25_review.png`, `k25_archived.png` |
| pilot-release | K21 | re-claim (no open finding) | TODO | PLAN 3.3 · `k21_two_copies.png`, `k21_voided.png` |
| pilot-release | K26 | re-claim (no open finding) | TODO | PLAN 3.4 · `k26_plan_print.png`, `k26_calendar_locked.png` |
| pilot-release | release | 10k benchmark, guides (shipped/deferred scope), both suites, package + clean-install check, zip | TODO | PLAN 3.5 |

Required named-test themes: stale confirmation tied to the reviewed revision (K18, K21, K25, K26), exclusion of removed/inactive members (K18, K21, K25), CSV/XLSX round trip keeping lunar leap dates and status and schema check before restore (FOUNDATION: existing `test_foundation_csv_xlsx_round_trip_preserves_lunar_leap_and_status`, `test_foundation_restore_checks_schema_before_replacing_data` must keep passing; linked-rite gap R11-4 stays open).

## Shared contracts (frozen at Round 11 planning)
| # | Contract | Status | Evidence |
|---|---|---|---|
| C1 | Schema 7; NULL term columns follow the event; one-time backfill cleanup | VERIFIED (planner) | `test_schema7_*` |
| C2 | Lane routes, roles, audit, menus, entry links, readiness hook, K24 account routes, K25 list links (birthday link carries `{filters}` since Round 11) | VERIFIED (planner) | `test_domain_routes_have_roles_handlers_and_no_core_overlap`, `test_core_lists_link_to_message_sources`, `test_k25_list_handoffs_load_birthday_modum_event_audiences` |
| C3 | Print interface; voided core receipt non-printable | VERIFIED (planner) | `test_voided_core_receipt_preview_disables_print` |
| C4 | Discovery, `--only`, release count gate; screenshots frozen only for the 18 A–G PNGs | VERIFIED (planner) | `test_lane_scenarios_follow_discovery_contract`, `test_package_rejects_pass_count_below_scenario_count` |
| C5 | No network clients in lane modules | VERIFIED (planner) | `test_domain_modules_have_no_network_clients` |
| C6 | Core deletion guards for K18/K26 records; calendar lock for 49재 rows | VERIFIED (planner) | R9-2, R10-1 tests |
| C7 | Import detail digest checked by audit verification; exact-value IDs (Round 11) | VERIFIED (planner) | `test_import_detail_rows_beyond_summary_are_tamper_evident`, `test_import_audit_rejects_altered_or_malformed_detail_ids` |

## Round 11 planner baseline
Working tree with the Round 11 contract edits, 2026-11-27 KST:
- Before the edits, `nice -n 5 bash prototype/run_tests.sh` exited 1 on one timeout (`test_round6...test_restore_into_missing_destination_rejects_wrong_password`, 10 s subprocess limit under load). After the edits: exit 0, 269 tests (18:30 KST).
- `flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh`: exit 0, 통과 13 · 실패 0 · 건너뜀 0 (A–G, FOUNDATION, K18, K21, K24, K25, K26), 18:44 KST. REPORT.md RUN block and screenshot hashes refreshed by that run.

## Definition of Done (expanded)
| DoD | Requirement | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| 1 | Full workflow parity (K01–K26) | IN-PROGRESS | 0/26 VERIFIED, 21 IN-PROGRESS, 5 TODO (K11 K17 K18 K21 K26). A–G pass (2026-11-25 driver). Round 8 lanes target all five TODO rows plus K24 and K25. |
| 2 | Eliminate copy-paste | IN-PROGRESS | Intake→ledger, receipt-line reuse, group→print/outbox, import with ambiguity review tested. Open: I4 I5; the map's **Manual** handoffs (K03 K05 K06 K15 K19 K21 K23 K24 first). |
| 3 | Access and audit | IN-PROGRESS | Scrypt hashes, hashed expiring sessions, server roles, role-change invalidation, hash-chained audit, direct-request denial, missing-file recovery with backup admin (Round 6 tests). Open: I7, I9. |
| 4 | Data reliability | FAIL (Round 7, J1) → fix awaiting driver | Open: I1 I4 I5 I6; operational-record (ledger/registration) CSV/XLSX import with reconciliation and rollback; legacy formats unconfirmed (docs/MIGRATION_NOTE.md). |
| 5 | Operator experience and release | IN-PROGRESS | Korean UI, Alt shortcuts, sanitized logs, receipt preview/history/statement, guides, one-command run, clean ZIP init (Round 6 driver). Open: I2 I3 I8; print variants K08/K12/K13; K24 계표/결의서/총계정원장. |
| 6 | Verification and security | IN-PROGRESS | Both suites exit 0 (Round 6 driver). Sol trace: auth 91, maintenance 91, transfer 92, services 94, web 95, run.py 36 (targets in `prototype/tests/coverage_target.md` met). Open: I3, reviewer probe I2 must become a passing test, browser run from clean extraction, H8 (owner). |
| 7 | Scale (10,000 members) | VERIFIED (Round 6; rerun in PLAN 3.5) | docs/BENCHMARK.md; Sol Round 6 run `bench.py --members 10000 --seed 20261122`: search p95 57.68 ms (≤300), intake p95 5.58 ms (≤300), monthly report 143.02 ms (≤1000), XLSX 337.11 ms (≤5000); Linux x86_64, 8 CPU, Python 3.13.5, SQLite 3.46.1. |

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
