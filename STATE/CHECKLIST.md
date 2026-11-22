# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-22 21:20 KST at Round 4 planning (next-round cutoff 2026-11-24 03:50:17 KST; packaging mode from 02:50:17). Inputs: STATE/REVIEW.md (Round 3: FAIL, agreement on attempt 2, regressions FOUND), driver gate (unit_api exit 0, 65 tests + 4 evidence checks; walkthrough exit 0, A–E passed 20:55:50–54 KST), map K01–K26 (revision 2026-11-22 09:40, unchanged), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED). Statuses apply to the scope of each row.

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

## Round 3 review findings → Round 4 status
| # | Finding (STATE/REVIEW.md, Round 3) | Map/DoD | Status | Round 4 plan step |
|---|---|---|---|---|
| F1 | Driver `review_grade` no longer requires `Tests: PASS` / `Regressions: NONE` from the chosen review; no ZIP check (both reviewers) | DoD 6, D7 | TODO (owner only) | Not agent work: only the owner may change driver.py. Recorded for the owner. |
| F2 | Refused household deletion returns HTTP 200 instead of 422 (regression vs `85c7824`); message cites a non-existent 보관 처리 | K04 K07 K15 | TODO | PLAN A1 |
| F3 | `donor_confirmed=1` not bound to reviewed transactions/donor; blank payer defaults to head and skips review | K19 K20, DoD 2/4 | TODO | PLAN A2 |
| F4 | No sign-in, roles, sessions or audit (open since Round 1) | DoD 3 | TODO | PLAN B (main item) |
| F5 | Round 2 default-checked `sms_ok`/`addr_unknown` values not flagged for review after upgrade | K04 K12 K19 K25, DoD 4 | TODO | PLAN C1 |
| F6 | `walkthroughs/run.sh` hard-codes `/workspace/venv/bin/python`; REPORT.md says "not run by builder" | D3, DoD 5 | TODO | PLAN D1–D2 |
| F7 | sources/INDEX.md §6 says archive fetch "still in progress" (log ends ARCHIVE_DONE 2339); source is work/index_gaps.md | E6, D6 | TODO | PLAN D3 |
| F8 | `git diff --check` trailing whitespace in LOOP_LOG.md | — | Driver-owned, no agent action | — |
| — | Reviewer matrix updates: replace "pending driver" notes with Round 3 pass; add K04/K07/K15/K19/K25 open items | DoD 1 | VERIFIED (orchestrator, 21:20) | `grep -c pending PARITY_MATRIX.md` → 0; 26 K rows (21 IN-PROGRESS, 5 TODO) |

Earlier findings R1–R3, R5–R7 (Round 2) were fixed in Round 3 and passed the driver suites (`STATE/logs/iter03_unit_api_tests.txt`, `iter03_walkthrough_tests.txt`). R4 = F4. R8 = F1.

## Definition of Done (expanded)
| DoD | Requirement | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| 1 | Full workflow parity (K01–K26) | IN-PROGRESS | 0/26 VERIFIED, 21 IN-PROGRESS, 5 TODO (K11 K17 K18 K21 K26). A–E pass for scripted paths. All 17 **Manual** handoffs open. |
| 2 | Eliminate copy-paste | IN-PROGRESS | Intake→ledger posting, balance defaults, receipt-line reuse, group→print/outbox handoffs tested. F3 (receipt review binding) open. 17 manual handoffs open. |
| 3 | Access and audit | TODO | F4. Round 4 PLAN B. |
| 4 | Data reliability | IN-PROGRESS | Rollback, slot locking, receipt concurrency, closed-row immutability, additive migration tested. Open: F5, backup/restore, CSV+XLSX import/export with dry run, reconciliation and rollback, confirmed legacy formats (none confirmed; docs/MIGRATION_NOTE.md). |
| 5 | Operator experience and release | IN-PROGRESS | Korean UI, keyboard flow, sanitized request log (Round 3 A6), HTML previews. Open: print variants K08/K12/K13, K24 accounting reports, donor statement K20, admin + user guides, one-command deploy/installer, clean-install check, ZIP. |
| 6 | Verification and security | IN-PROGRESS | Both suites exit 0 (Round 3 driver). Escaping, parameter binding, origin checks tested; secret grep clean (Opus). Open: measured risk-based coverage (no `coverage` module installed), package security scan, auth denial tests, F1 (owner). |
| 7 | Scale (10,000 members) | TODO | No seed, benchmark, thresholds or results. |

## 0. Evidence base (inputs)
| # | Item | Status | Evidence / note |
|---|---|---|---|
| E1 | 12 videos + info.json | VERIFIED | sources/videos/*.mp4 (12) |
| E2 | Frames every 3 s | VERIFIED | work/frames/NN_* (414 frames) |
| E3 | Frames viewed + notes work/notes/01..12.md | VERIFIED | 12 files with frame refs |
| E4 | OCR → work/ocr/ | VERIFIED | 12 dirs + 12 NN_*.md |
| E5 | Transcripts | VERIFIED | work/media.log ends TRANSCRIBE_DONE (checked 21:15); 12 empty transcripts, frames are primary evidence |
| E6 | Archive snapshots fetched | VERIFIED | work/archive.log ends ARCHIVE_DONE 2339 (checked 21:15); no fetch/transcribe job running (`pgrep`) |
| E6b | Archive snapshots converted/read | VERIFIED | 2,003 conversions + inventory (Sol count, Round 3) |
| E7 | Boards data1/data2/notice/qna | VERIFIED | sources/boards/* |
| E8 | sources/INDEX.md §6 gaps | IN-PROGRESS | F7: stale "still in progress" archive paragraph from work/index_gaps.md:9 |
| E9 | Product board print kinds/sizes | VERIFIED | WORKFLOW_GUIDE 인쇄 절 (EV-123~127) |
| E10 | work/notes/sources.md | VERIFIED | present |

## 1. docs/WORKFLOW_GUIDE.md
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| W1 | Section per module | VERIFIED (draft) | `grep '^## '` |
| W2 | Exact Korean labels + EV ids | VERIFIED (draft) | quoted labels + EV refs |
| W3 | Who / inputs / saved / prints / correction path per module, across K01–K26 | IN-PROGRESS | Both reviewers: systematic operator/saved-result/output/correction account across the map still missing. Round 5 candidate. |
| W4 | Observed/Inferred/Needs confirmation tags | VERIFIED (draft) | every bullet tagged |

## 2. prototype/
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| P1 | One-command run, README | VERIFIED (pre-auth) | `python3 prototype/run.py`; must stay one command after PLAN B bootstrap |
| P2 | Own design, Korean UI, keyboard | IN-PROGRESS | Scenario A passed keyboard focus/Tab/Enter (Round 3 driver). Other routes' keyboard flow unverified. |
| P3 | Fictional seed data | VERIFIED | seed.py |
| P4 | 축원 입력/수정/삭제/검색 + 가족·영가 | IN-PROGRESS | Scenario A passed; F2, F5 open |
| P5 | 행사설정 + 행사접수 + 등 위치 + 미수 + 입금 | IN-PROGRESS | Scenario B passed (position 2, 30,000 → 미수 70,000 → 0). K14–K18 variants open |
| P6 | 종무 일일 수입/지출 + 결산 + 현황 | IN-PROGRESS | Scenario C passed (totals, close, closed-row 422). Monthly/yearly close open |
| P7 | 기부금영수증 + print HTML + 직인 placeholder + 발급내역 | IN-PROGRESS | Scenario D passed. F3 open; donor statement and variants open |
| P8 | Print previews 축원문/영가축원문/등표/위패/봉투·라벨 | IN-PROGRESS | Scenario E passed for 축원문. Other form variants open |
| P9 | 생일 검색 + 편지 | IN-PROGRESS | handler tests; K10 variants open |
| P10 | 모듬 일괄 | IN-PROGRESS | handler tests; K09 variants open |
| P11 | SMS stub outbox only | IN-PROGRESS | no network client test passes; F5 open |
| P12 | 일정, 회계 월/년·계표, 신수보기, 전체신도검색 | IN-PROGRESS | K11, K26 TODO; K24 reports open |
| P13 | run_tests.sh exit 0 | VERIFIED (Round 3 scope) | driver `iter03_unit_api_tests.txt`: 65 tests OK, EXIT=0 |
| P14 | Sign-in, roles, sessions, audit | TODO | PLAN B |
| P15 | Backup/restore, CSV/XLSX import/export, dry run, rollback | TODO | Round 5 |
| P16 | 10k benchmark | TODO | Round 5 |

## 3. walkthroughs/
| # | Scenario | Status | Evidence |
|---|---|---|---|
| WT-a | 축원 입력 + 가족 + 영가 | VERIFIED (scripted scope) | driver 20:55:50 통과; a_household/a_family/a_spirit.png |
| WT-b | 인등 접수 + 등 위치 + 미수 → 입금 | VERIFIED (scripted scope) | driver 20:55:51 통과; b_intake/b_paid.png (Opus viewed b_paid) |
| WT-c | 일일 수입지출 결산 | VERIFIED (scripted scope) | driver 20:55:52 통과; c_ledger/c_closed.png |
| WT-d | 기부금영수증 출력 | VERIFIED (scripted scope: preview + history) | driver 20:55:53 통과; d_receipt_preview (Opus viewed)/d_receipt_history.png |
| WT-e | 전체신도 인쇄/축원문 preview | VERIFIED (scripted scope) | driver 20:55:54 통과; e_print_hub/e_chukwon_preview.png |
| WT-f | log + screenshots + REPORT.md | IN-PROGRESS | Log and PNGs present; REPORT.md stale (F6) |
| WT-g | Sign-in / role denial / audit scenario | TODO | PLAN B7 (f_login, f_denied, f_audit.png) |
| WT-h | run.sh portable Python | TODO | F6, PLAN D1 |

## 4–7. Other deliverables
| # | Item | Status | Evidence |
|---|---|---|---|
| D4 | docs/MIGRATION_NOTE.md | VERIFIED (document scope) | Both reviewers. Operational migration (dry run, reconciliation) stays under DoD 4 |
| D5 | docs/QUESTIONS_FOR_TEMPLE_ADMIN.md | VERIFIED (document scope) | Both reviewers |
| D6 | docs/EVIDENCE_INDEX.md + docs/evidence/ | VERIFIED | 134 claim rows, 4 evidence checks pass. Exclude vendor-derived frames from ZIP; evidence checks must not require them in the package |
| D7 | kumgang-deliverables.zip | TODO | Absent. Packaging mode (from 2026-11-24 02:50:17) or earlier: build, exclusion scan, clean extraction, startup, both suites |
| D8 | Admin guide + user guide | TODO | Round 5 (must cover sign-in bootstrap from PLAN B) |

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login to external services; SMS stub only; no decompiling; fictional data only; real names masked; own layout and print forms; no passwords or secrets committed (bootstrap password from env or generated at runtime).
