# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-23 09:35 KST at Round 6 planning (next-round cutoff 2026-11-24 03:50:17 KST; packaging mode from 02:50:17). Inputs: STATE/REVIEW.md (Round 5: FAIL, both reviewers agree on attempt 2; Tests PASS; Regressions FOUND), driver gate (unit_api exit 0, 4 evidence checks + 130 tests, `STATE/logs/iter05_unit_api_tests.txt`; walkthrough exit 0, A–G passed 07:31:25–35 KST, `STATE/logs/iter05_walkthrough_tests.txt`), map K01–K26 (revision 2026-11-22 09:40, unchanged; `diff` of IDs vs matrix exit 0), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED; orchestrator applied the Round 5 reviewer updates at 09:30). Background jobs finished: work/media.log ends TRANSCRIBE_DONE, work/archive.log ends ARCHIVE_DONE 2339. Statuses apply to the scope of each row.

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

## Round 5 review findings → Round 6 status
| # | Finding (STATE/REVIEW.md, Round 5) | Map/DoD | Status | Round 6 plan step |
|---|---|---|---|---|
| H1 | REGRESSION: `--backup` (and restore of a schema-4 backup) exits 1 on an unchanged schema-4 DB: `validate_snapshot` requires schema-5 tables before migration (`maintenance.py:27-33`) | K01, DoD 4 | TODO | PLAN A1 |
| H2 | REGRESSION: restore to a missing database file refused (`maintenance.py:67`); no authenticated total-loss recovery | K01, DoD 3/4 | TODO | PLAN A2 |
| H3 | Same-file re-import writes old values over later corrections (`transfer.py:506-525`); contradicts MIGRATION_NOTE.md:37 | K01 K04, DoD 4 | TODO | PLAN B1 |
| H4 | 축원번호 collision overwrites an unrelated household; review shows no current-vs-incoming values; `import.commit` audit lacks record IDs/fields | K01 K04 K05, DoD 2/3/4 | TODO | PLAN B2 |
| H5 | Restore accepts a snapshot with missing columns (`schedule.title`); calendar then crashes (`web.py:1125`) | K01 K02 K03, DoD 4 | TODO | PLAN A3 |
| H6 | ZIP stale (07:28, before the 07:31 driver run), no G captures; REPORT.md says G pending; packager tolerates missing G and does not require matrix screenshot targets | D3 D7, DoD 5/6 | TODO | PLAN C |
| H7 | Importer relationship whitelist rejects values the editor saves (`외손녀`) → own export cannot be re-imported | K05, DoD 4 | TODO | PLAN B3 |
| H8 | Driver tie-break ignores a peer-reported regression; no package-currency gate (`driver.py:293-294`) | DoD 6 | TODO (owner only) | Not agent work: only the owner may change driver.py. |
| H9 | Reviewer re-run overwrote the A–F/G PNG bytes at 09:10 (`c_closed.png`, `f_audit.png` differ from the driver capture) | D3 | TODO | Round 6 driver walkthrough run recaptures; PLAN C binds PNG hashes to the run report |
| — | Reviewer matrix updates (header cites Round 5 driver run; G captured for K01/K04/K05; G removed from K23 evidence; Round 5 review items on K01 K02 K03 K04 K05 K23) | DoD 1 | VERIFIED (orchestrator, 09:30) | `grep -c '^| K' PARITY_MATRIX.md` → 26; ID `diff` vs map exit 0; `grep -E '^\| K23 ' PARITY_MATRIX.md \| grep -c g_dryrun` → 0; status counts 21 IN-PROGRESS / 5 TODO |

Round 4 findings G1–G4, G6, G7, G9: fixed within their named tests (both reviewers; 130 tests pass in driver run). G5: stale-review binding verified; provenance of rows migrated by Round 4 is unrecoverable (documented). G8: current-schema safeguards verified; schema-4 compatibility regressed → H1/H2/H5. G10: release-mode evidence check verified from clean extraction (Sol). G11 → H6. G12 = H8 (owner).

## Definition of Done (expanded)
| DoD | Requirement | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| 1 | Full workflow parity (K01–K26) | IN-PROGRESS | 0/26 VERIFIED, 21 IN-PROGRESS, 5 TODO (K11 K17 K18 K21 K26). A–G pass for scripted paths (Round 5 driver). Round 6 adds K20 donor statement (PLAN D) and, as stretch, K17. |
| 2 | Eliminate copy-paste | IN-PROGRESS | Intake→ledger, balance defaults, receipt-line reuse, group→print/outbox, G import with ambiguity review tested. Open: H4 identity review; the map's **Manual** handoffs (K03 K04 K05 K06 K15 K19 K21 K23 K24 first). |
| 3 | Access and audit | IN-PROGRESS | Scrypt hashes, hashed expiring sessions, server roles, role-change invalidation, append-only hash-chained audit, direct-request denial, masked unknown login IDs (tests + scenario F). Open: H2 recovery actor, H4 import audit detail. |
| 4 | Data reliability | FAIL (Round 5) → TODO | Open: H1 H2 H3 H4 H5 H7; operational-record (ledger/registration) CSV/XLSX import with reconciliation and rollback; legacy formats unconfirmed (docs/MIGRATION_NOTE.md: no vendor export or schema available). |
| 5 | Operator experience and release | IN-PROGRESS | Korean UI, Alt shortcuts, sanitized logs, receipt preview/history, ADMIN_GUIDE/USER_GUIDE, one-command run, `--check` clean init. Open: H6 current ZIP; print variants K08/K12/K13; K20 donor statement; K24 계표/결의서/총계정원장; keyboard evidence beyond A/G. |
| 6 | Verification and security | IN-PROGRESS | Both suites exit 0 (Round 5 driver). Sol trace coverage: auth 91%, db 93%, maintenance 88%, services 94%, transfer 90%, web 95%, run.py 36%. Secret/vendor scans clean. Open: adopted risk-based coverage target (proposed in PLAN C4), packaged browser run, H8 (owner). |
| 7 | Scale (10,000 members) | VERIFIED | docs/BENCHMARK.md; Sol independent run `bench.py --members 10000 --seed 20261122`: search p95 67.72 ms (≤300), intake p95 5.93 ms (≤300), monthly report 171 ms (≤1000), XLSX export 448 ms (≤5000); Linux x86_64, 8 CPU, Python 3.13.5, SQLite 3.46.1. |

## 0. Evidence base (inputs)
| # | Item | Status | Evidence / note |
|---|---|---|---|
| E1 | 12 videos + info.json | VERIFIED | sources/videos/*.mp4 (12) |
| E2 | Frames every 3 s | VERIFIED | work/frames/NN_* (414 frames) |
| E3 | Frames viewed + notes work/notes/01..12.md | VERIFIED | 12 files with frame refs |
| E4 | OCR → work/ocr/ | VERIFIED | 12 dirs + 12 NN_*.md |
| E5 | Transcripts | VERIFIED | work/media.log ends TRANSCRIBE_DONE (checked 09:20); transcripts near-empty, frames are primary evidence |
| E6 | Archive snapshots fetched | VERIFIED | work/archive.log ends ARCHIVE_DONE 2339 (checked 09:20) |
| E6b | Archive snapshots converted/read | VERIFIED | 2,003 conversions, 2,329 snapshots |
| E7 | Boards data1/data2/notice/qna | VERIFIED | sources/boards/* |
| E8 | sources/INDEX.md gaps | VERIFIED | no "still in progress" |
| E9 | Product board print kinds/sizes | VERIFIED | WORKFLOW_GUIDE 인쇄 절 (EV-123~127) |
| E10 | Shared map + public source notes read | VERIFIED | KUMGANG_WORKFLOWS.md (09:40 rev), PUBLIC_SOURCES_KUMGANG.md; 26 IDs |

## 1. docs/WORKFLOW_GUIDE.md
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| W1 | Section per module | VERIFIED (draft) | `grep '^## '` |
| W2 | Exact Korean labels + EV ids | VERIFIED (draft) | quoted labels + EV refs; 134 indexed claims (Sol) |
| W3 | Who / inputs / saved / prints / correction path per K01–K26 | IN-PROGRESS | Both reviewers: per-ID account still missing. Round 6 stretch S3. |
| W4 | Observed/Inferred/Needs confirmation tags | VERIFIED (draft) | every bullet tagged |

## 2. prototype/
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| P1 | One-command run, README | VERIFIED | `python3 prototype/run.py`; `--reset --check --port 0` passes from clean extraction (Sol, Round 5) |
| P2 | Own design, Korean UI, keyboard | IN-PROGRESS | A and G show focus/Tab/Enter and Alt shortcuts; other routes unverified |
| P3 | Fictional seed data | VERIFIED | seed.py |
| P4 | 축원 입력/수정/삭제/검색 + 가족·영가 | IN-PROGRESS | Scenario A; delete guards; stale flag confirmation (`test_stale_flag_confirmation_rejected_after_mobile_change`). H4 open |
| P5 | 행사설정 + 행사접수 + 등 위치 + 미수 + 입금 | IN-PROGRESS | Scenario B. K14–K18 variants open; K17 stretch S1 |
| P6 | 종무 일일 수입/지출 + 결산 + 현황 | IN-PROGRESS | Scenario C; payer preservation fixed (`test_memo_edit_keeps_defaulted_payer_after_head_rename`). Month/year close open |
| P7 | 기부금영수증 + print HTML + 직인 placeholder + 발급내역 | IN-PROGRESS | Scenario D; review token binds amounts/payers. Donor statement = PLAN D |
| P8 | Print previews 축원문/영가축원문/등표/위패/봉투·라벨 | IN-PROGRESS | Scenario E (축원문). Other variants open |
| P9 | 생일 검색 + 편지 | IN-PROGRESS | handler tests; K10 variants open |
| P10 | 모듬 일괄 | IN-PROGRESS | handler tests; K09 variants open |
| P11 | SMS stub outbox only | IN-PROGRESS | `test_sms_source_has_no_network_clients`; outbox capture open |
| P12 | 일정, 회계 월/년·계표, 신수보기, 전체신도검색 | IN-PROGRESS | K11, K26 TODO; K24 reports open |
| P13 | run_tests.sh exit 0 | VERIFIED (Round 5 tree) | driver `iter05_unit_api_tests.txt`: 130 OK, EXIT=0; release tree passes (Sol) |
| P14 | Sign-in, roles, sessions, audit | IN-PROGRESS | Round 4/5 tests + F. H2, H4 audit detail open |
| P15a | Local SQLite backup/restore | FAIL → TODO | Current-schema round trip, corrupt/newer refusal, actor + pre-restore copy pass. H1 H2 H5 open |
| P15b | CSV + XLSX import/export, dry run, reconciliation, rollback | IN-PROGRESS | G + `test_round5.py` import tests. H3 H4 H7 open; operational-record import open |
| P16 | 10k benchmark | VERIFIED | see DoD 7 |

## 3. walkthroughs/
| # | Scenario | Status | Evidence |
|---|---|---|---|
| WT-a | 축원 입력 + 가족 + 영가 | VERIFIED (scripted scope) | Round 5 driver 07:31:25 통과; a_*.png (bytes from 09:10 reviewer re-run; recapture in Round 6) |
| WT-b | 인등 접수 + 등 위치 + 미수 → 입금 | VERIFIED (scripted scope) | driver 07:31:27 통과; b_intake/b_paid.png |
| WT-c | 일일 수입지출 결산 | VERIFIED (scripted scope) | driver 07:31:28 통과; c_ledger/c_closed.png |
| WT-d | 기부금영수증 출력 | VERIFIED (scripted scope) | driver 07:31:30 통과; d_receipt_preview/d_receipt_history.png. PLAN D adds d_donor_statement.png |
| WT-e | 전체신도 인쇄/축원문 preview | VERIFIED (scripted scope) | driver 07:31:32 통과; e_print_hub/e_chukwon_preview.png |
| WT-f | log + screenshots + REPORT.md | IN-PROGRESS | REPORT.md says G pending (H6). PLAN C2 generates the run section from the run itself |
| WT-g | Sign-in / role denial / audit (F) | VERIFIED (scripted scope) | driver 07:31:33 통과; f_*.png |
| WT-h | run.sh portable Python + SKIP 77 | VERIFIED | Sol Round 4 |
| WT-i | Scenario G · 가져오기 → 확정 → 내보내기 | VERIFIED (scripted scope: member import) | driver 07:31:35 통과; g_dryrun.png (1 검토 필요 row), g_reconciled.png (27→28 households, 67→68 family) viewed by both reviewers. Collision path (H4) not covered |

## 4–7. Other deliverables
| # | Item | Status | Evidence |
|---|---|---|---|
| D4 | docs/MIGRATION_NOTE.md | IN-PROGRESS | Line 37 replay claim false until H3 fixed; ADMIN_GUIDE.md:28 schema-4 note must change with H1 |
| D5 | docs/QUESTIONS_FOR_TEMPLE_ADMIN.md | VERIFIED (document scope) | covers all 26 IDs (Sol) |
| D6 | docs/EVIDENCE_INDEX.md | VERIFIED (tree + release scope) | 134 claim rows; release-mode check passes (Sol) |
| D7 | kumgang-deliverables.zip | TODO (stale) | 07:28 build predates driver run; no G PNGs (H6). PLAN C3 rebuilds after each passing walkthrough run |
| D8 | Admin guide + user guide | IN-PROGRESS | docs/ADMIN_GUIDE.md, docs/USER_GUIDE.md present; startup exercised. Restore/upgrade text needs H1/H2 update; remaining routines open |

## Open workflow work (deferred, ordered by reviewer priority)
K15 bank/payment matching · K19 donor identity reconciliation and selected/all-total modes · K23 closing reconciliation queue + ledger-export browser capture · K24 month/year close, 계표, 결의서, 총계정원장, signer presets · TODO K11 K17 K18 K21 K26 · print variants K08 K12 K13 · K02 calendar navigation · K25 recipient review/templates/outbox capture · operational CSV/XLSX import · W3 per-ID guide.

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login to external services; SMS stub only; no decompiling; fictional data only; own layout and print forms; no passwords or secrets committed. driver.py, GOAL.md role assignment and LOOP_LOG.md untouched by agents.
