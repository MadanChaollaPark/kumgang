# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated: 2026-11-21 13:45 KST (Round 2 plan). Status: TODO / IN-PROGRESS / VERIFIED (+evidence).
Orchestrator checks at 13:40 KST:
- `bash prototype/run_tests.sh` → 29 unit/API tests + 4 evidence checks OK, EXIT=0.
- `python3 prototype/run.py --port 8799 --db <tmp>` + curl → / /chukwon /events /intake /ledger /ledger/report /print all HTTP 200 with Korean <title> (orchestrator env has loopback TCP).
- Playwright chromium launches in orchestrator env (`/workspace/venv/bin/python`, set_content → "PW OK 테스트").
- Builder sandbox (codex workspace-write) CANNOT bind sockets or launch Chrome (BUILD_REPORT R1: Errno 1, Chrome exit 133/134). Walkthroughs must be runnable by the driver/orchestrator, with a clean SKIP message in the sandbox.
- Background jobs: work/media.log ends TRANSCRIBE_DONE; work/archive.log ends ARCHIVE_DONE 2339; work/archive_img.log IMG_DONE. No job running.

## 0. Evidence base (inputs)
| # | Item | Status | Evidence / note |
|---|---|---|---|
| E1 | 12 videos + info.json | VERIFIED | sources/videos/*.mp4 (12) |
| E2 | Frames every 3 s | VERIFIED | work/frames/NN_* (414 frames) |
| E3 | Frames viewed + notes work/notes/01..12.md | VERIFIED | 12 files with frame refs |
| E4 | OCR → work/ocr/ | VERIFIED | 12 dirs + 12 NN_*.md |
| E5 | Transcripts | VERIFIED (empty) | TRANSCRIBE_DONE; 12 empty files → silent videos; frames primary |
| E6 | Archive snapshots fetched | VERIFIED | ARCHIVE_DONE 2339; 2329 files in sources/archive/snap |
| E6b | Archive snapshots converted/read | IN-PROGRESS | work/archive_txt has 1414 of 2329; INDEX §6 "Archives" bullet still says fetch in progress → Round 2 task A |
| E7 | Boards data1/data2/notice/qna | VERIFIED | sources/boards/* (INDEX §1) |
| E8 | sources/INDEX.md §6 gaps | VERIFIED (needs archive line refresh) | §6 present |
| E9 | Product board print kinds/sizes | VERIFIED | WORKFLOW_GUIDE 인쇄 절 (EV-123~127) |
| E10 | work/notes/sources.md | VERIFIED | 69 lines |

## 1. docs/WORKFLOW_GUIDE.md (133 lines, 16 sections)
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| W1 | Section per module | VERIFIED (draft) | `grep '^## '` → 축원입력…SMS + 데이터 모델 |
| W2 | Exact Korean labels + EV ids | VERIFIED (draft) | quoted labels + EV refs per bullet |
| W3 | Who / inputs / saved / prints / correction path per module | IN-PROGRESS | roles Inferred only; explicit "정정 경로"/"출력물" bullets + prototype-mapping section still TODO (Round 4) |
| W4 | Observed/Inferred/Needs confirmation tags | VERIFIED (draft) | every bullet tagged |

## 2. prototype/
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| P1 | One-command run, README | VERIFIED | `python3 prototype/run.py`; orchestrator curl 7 routes 200 (13:40) |
| P2 | Own design, Korean UI, keyboard | IN-PROGRESS | cream/dark-green CSS, Alt+1~6, first-field focus (BUILD_REPORT R1); not yet seen in a browser screenshot |
| P3 | Fictional seed data | VERIFIED | seed: 25 세대, 65 가족, 15 영가, 10 행사, 488 등 위치, 35 원장 (BUILD_REPORT R1) |
| P4 | 축원 입력/수정/삭제/검색 + 가족·영가 | VERIFIED (API) | test_services/test_web household tests pass |
| P5 | 행사설정 + 행사접수 + 등 위치 + 미수 + 입금 | VERIFIED (API) | lamp slot, partial/later payment tests pass |
| P6 | 종무 일일 수입/지출 + 결산 + 현황 | VERIFIED (API) | daily close / report tests pass |
| P7 | 기부금영수증 UI + print HTML + 직인 placeholder + 발급내역 | IN-PROGRESS | service `issue_receipt` + tests only; no screen/print → Round 2 B1 |
| P8 | Print previews 축원문/영가축원문/등표/위패/봉투·라벨 | TODO | /print is a placeholder page → Round 2 B2 |
| P9 | 생일 검색 (날짜/나이) + 편지 | TODO | Round 2 B3 |
| P10 | 모듬 일괄 | TODO | table exists; Round 2 B4 |
| P11 | SMS stub outbox only | TODO | table sms_outbox exists; Round 2 B5 |
| P12 | 일정관리, 회계 월/년·항목별 계표, 신수보기 stub, 전체신도검색 | IN-PROGRESS | 일/월/년 현황 exists; 일정 → Round 2 B6; 계표/신수/전체신도검색 → Round 3 |
| P13 | run_tests.sh, exit 0 | VERIFIED | EXIT=0 (13:40), 33 checks |

## 3. walkthroughs/
| # | Scenario | Status | Evidence |
|---|---|---|---|
| WT-a | 축원 입력 + 가족 + 영가 | TODO | Round 3 (script may start in Round 2 D) |
| WT-b | 인등 접수 + 등 위치 + 미수 → 입금 | TODO | |
| WT-c | 일일 수입지출 결산 | TODO | |
| WT-d | 기부금영수증 출력 | TODO | needs P7 |
| WT-e | 전체신도 인쇄/축원문 preview | TODO | needs P8 |
| WT-f | log + screenshots + REPORT.md, actually run and passed | TODO | must be run outside builder sandbox (driver/orchestrator) |

## 4–7. Other deliverables
| # | Item | Status | Evidence |
|---|---|---|---|
| D4 | docs/MIGRATION_NOTE.md | TODO | no 3.0 export/schema found (INDEX §6 Attachments) |
| D5 | docs/QUESTIONS_FOR_TEMPLE_ADMIN.md | TODO | source = Needs-confirmation bullets in guide |
| D6 | docs/EVIDENCE_INDEX.md + docs/evidence/ | VERIFIED | EV-001~134; 14 masked jpgs |
| D7 | kumgang-deliverables.zip | TODO | PACKAGE_MODE from 22:20 KST |

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login; SMS stub only (no network code path); no decompiling; fictional data only; real names masked; own layout/colours (not the product's look); print forms own design (sizes from product board only).
