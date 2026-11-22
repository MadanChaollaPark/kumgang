# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-22 09:52 KST at Round 3 planning (next-round cutoff 2026-11-24 03:50:17 KST), from the Round 2 review (FAIL), driver gate (unit_api exit 0, walkthrough exit 1) and the current map (K01–K26, unchanged IDs). Statuses apply to the scope of each row.

## Round 2 review findings → Round 3 status
| # | Finding (STATE/REVIEW.md) | Map/DoD | Status | Round 3 plan step |
|---|---|---|---|---|
| R1 | `checked="0"` renders false flags as checked (addr_unknown, sms_ok) | K04 K12 K19 K25 | TODO | PLAN A2 |
| R2 | Receipt lists/issues event fees; donor/payer mismatch unchecked | K15 K19 K20 | TODO | PLAN A3 |
| R3 | Household delete nulls household_id on closed ledger rows | K04 K07 K22–K24 | TODO | PLAN A4 |
| R4 | No sign-in, roles, sessions or audit | DoD 3 | TODO | Deferred to Round 4 (PLAN §Next) |
| R5 | Walkthrough A times out at `get_by_label("성별", exact=True)`; B–E absent | K04–K06, D3 | TODO | PLAN A1, B |
| R6 | 영가축원문 ignores 복위; family delete silently drops 복위 link | K05 K06 K08 | TODO | PLAN A5 |
| R7 | Request log contains search query values | K07, DoD 5 | TODO | PLAN A6 |
| R8 | Driver gate passes without ZIP | D7 | TODO (driver-owned) | Driver owns driver.py; agents do not edit it. Package work in packaging mode (from 2026-11-24 02:50:17 KST). |
| — | Map delta since Round 2 (09:40): K01 historical migration handoff note, K14 renumbering "To confirm", K22 bank/terminal re-entry "To confirm" | K01 K14 K22 | IN-PROGRESS | Recorded in PARITY_MATRIX open items; no new IDs |

Earlier orchestrator checks at 13:40 KST
- `bash prototype/run_tests.sh` → 29 unit/API tests + 4 evidence checks OK, EXIT=0.
- `python3 prototype/run.py --port 8799 --db <tmp>` + curl → / /chukwon /events /intake /ledger /ledger/report /print all HTTP 200 with Korean <title> (orchestrator env has loopback TCP).
- Playwright chromium launches in orchestrator env (`/workspace/venv/bin/python`, set_content → "PW OK 테스트").
- Builder sandbox (codex workspace-write) CANNOT bind sockets or launch Chrome (BUILD_REPORT R1: Errno 1, Chrome exit 133/134). Walkthroughs must be runnable by the driver/orchestrator, with a clean SKIP message in the sandbox.
- Background jobs: work/media.log ends TRANSCRIBE_DONE; work/archive.log ends ARCHIVE_DONE 2339; work/archive_img.log IMG_DONE. No job running.

## Full parity and production readiness

The entries below track the expanded Definition of Done. Existing VERIFIED entries cover earlier slices. Each round updates statuses from the fresh review and records unmet steps in PARITY_MATRIX.md.

| Requirement | Status | Evidence or remaining work |
| --- | --- | --- |
| Full workflow parity and automation | IN-PROGRESS | All K01–K26 and all 17 marked manual handoffs are tracked in [PARITY_MATRIX.md](../PARITY_MATRIX.md). Zero VERIFIED workflows. Browser A stopped after two intermediate screenshots. |
| Auth, roles and operational audit | TODO | Local bind, origin and method checks passed. Add sign-in, salted password hashes, session lifecycle, server role enforcement and protected actor/time/change audit. Test anonymous and denied direct requests, role changes and audit access. |
| Validation, errors, logging and security review | IN-PROGRESS | Handler validation, escaping and origin checks passed. Default flags, closed ledger attribution, donor eligibility and memorial sponsor findings reproduced. Verify safe operational logging and package security. |
| Backup/restore, CSV/Excel and migration | TODO | No authorized 3.0 export or verified schema. Require backup and restore, fictional CSV/Excel round trips for members and operations, validation, dry run, counts and rollback recovery. |
| Korean UI and printable outputs | IN-PROGRESS | Korean handler HTML and original layouts exist. Driver A hits a select-label timeout. Verify keyboard, consent defaults, receipt reconciliation and form variants in Chromium and printed/PDF output. |
| Deployable package, admin and user guides | IN-PROGRESS | README has one-command prototype startup. Package, full guides and clean local install evidence remain open. |
| Automated tests, coverage and walkthroughs | FAIL (Round 2) | Driver walkthrough exit 1 → round FAIL. Independent and driver Python suites passed 58 checks each. Independent browser exit 77 (sandbox), driver exit 1 (locator timeout). Need A–E, full workflow scenarios and measured risk-based coverage. |
| 10,000 fictional members benchmark | TODO | Publish seed and run commands, environment and thresholds for search, intake/write and report/export. Record measured results. |

## 0. Evidence base (inputs)
| # | Item | Status | Evidence / note |
|---|---|---|---|
| E1 | 12 videos + info.json | VERIFIED | sources/videos/*.mp4 (12) |
| E2 | Frames every 3 s | VERIFIED | work/frames/NN_* (414 frames) |
| E3 | Frames viewed + notes work/notes/01..12.md | VERIFIED | 12 files with frame refs |
| E4 | OCR → work/ocr/ | VERIFIED | 12 dirs + 12 NN_*.md |
| E5 | Transcripts | VERIFIED | TRANSCRIBE_DONE; 12 empty transcript files. No usable spoken segments from this run. |
| E6 | Archive snapshots fetched | VERIFIED | ARCHIVE_DONE 2339; 2329 files in sources/archive/snap |
| E6b | Archive snapshots converted/read | VERIFIED | Round 2 counts checked: 2,004 outputs including 40-container inventory; INDEX §6 lists 2,003 HTML conversions and 307 skipped inputs. |
| E7 | Boards data1/data2/notice/qna | VERIFIED | sources/boards/* (INDEX §1) |
| E8 | sources/INDEX.md §6 gaps | VERIFIED | INDEX §6 includes updated archive counts, evidence limits and migration uncertainty. |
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
| P2 | Own design, Korean UI, keyboard | IN-PROGRESS | Driver A shows Korean layout, keyboard submit, family focus and saved values. Select labels, checkbox state and remaining keyboard routes need verification. |
| P3 | Fictional seed data | VERIFIED | seed: 25 세대, 65 가족, 15 영가, 10 행사, 488 등 위치, 35 원장 (BUILD_REPORT R1) |
| P4 | 축원 입력/수정/삭제/검색 + 가족·영가 | IN-PROGRESS | Handler tests passed for household/family/영가 and search. Driver A stopped before 영가 save. Checkbox persistence, closed-ledger identity and sponsor deletion have findings. |
| P5 | 행사설정 + 행사접수 + 등 위치 + 미수 + 입금 | IN-PROGRESS | Partial and later payment, slot uniqueness and rollback passed at API level. Scenario B and K14–K18 variants remain open. |
| P6 | 종무 일일 수입/지출 + 결산 + 현황 | IN-PROGRESS | Handler daily close/report/correction tests passed. Scenario C is missing, and hard deletion can detach a closed row. |
| P7 | 기부금영수증 UI + print HTML + 직인 placeholder + 발급내역 | IN-PROGRESS | Issue, history, preview/seal placeholder, void/reissue and duplicate protection tested in the handler. Event fee and donor mismatch remain. Scenario D and printable output are open. |
| P8 | Print previews 축원문/영가축원문/등표/위패/봉투·라벨 | IN-PROGRESS | Five form previews and return settings exercised in Python. Browser scenario E, print output and K08/K12/K13 variants are open. |
| P9 | 생일 검색 (날짜/나이) + 편지 | IN-PROGRESS | Solar date, age, member filter, lunar label and selected-letter handler tests passed. K10 list and template variants remain open. |
| P10 | 모듬 일괄 | IN-PROGRESS | Bulk add/remove, rollback and selected print/message handoffs passed. K09 configuration, export and recurring groups are open. |
| P11 | SMS stub outbox only | IN-PROGRESS | Local-only row creation, recipient filtering and no network client tests passed. Explicit consent during household entry is broken. K25 handoffs and local preparation variants remain open. |
| P12 | 일정관리, 회계 월/년·항목별 계표, 신수보기 stub, 전체신도검색 | IN-PROGRESS | Calendar note CRUD passed. 49재 generation K26, additional calendar views, 신수보기, full search and accounting reports remain open. |
| P13 | run_tests.sh, exit 0 | VERIFIED (Round 2 scope) | Independent and driver unit/API/evidence exit 0, 54 plus four checks each. Browser suite fails separately below. |

## 3. walkthroughs/
| # | Scenario | Status | Evidence |
|---|---|---|---|
| WT-a | 축원 입력 + 가족 + 영가 | IN-PROGRESS | Driver exited 1 at 영가 성별. Opened original saved [household](../walkthroughs/screenshots/a_household.png) and [family](../walkthroughs/screenshots/a_family.png) screenshots. 영가 result missing. |
| WT-b | 인등 접수 + 등 위치 + 미수 → 입금 | TODO | Add Playwright registration, position selection, partial payment, balance and later payment with ledger confirmation. |
| WT-c | 일일 수입지출 결산 | TODO | Add Playwright daily entry/close, totals and closed-row correction denial. |
| WT-d | 기부금영수증 출력 | TODO | Add Playwright eligible 시주 selection, issue/history, original preview and printable output. |
| WT-e | 전체신도 인쇄/축원문 preview | TODO | Add Playwright full-member search to selected 축원문 preview/return, with original screenshot. |
| WT-f | log + screenshots + REPORT.md, actually run and passed | IN-PROGRESS | Driver log and two original intermediate PNGs exist. Independent copy exited 77 at local startup. Need successful driver run, complete screenshots and REPORT.md. |

## 4–7. Other deliverables
| # | Item | Status | Evidence |
|---|---|---|---|
| D4 | docs/MIGRATION_NOTE.md | TODO | Write field mapping and known legacy formats, explicitly record absent authorized 3.0 export/schema, and link dry-run/reconciliation tests. |
| D5 | docs/QUESTIONS_FOR_TEMPLE_ADMIN.md | TODO | Write administrator and vendor questions from the open source and workflow items. |
| D6 | docs/EVIDENCE_INDEX.md + docs/evidence/ | VERIFIED | Evidence index exists and four evidence checks passed. Two masked source frames spot-checked. Keep the release citation trail and exclude vendor images from the ZIP. |
| D7 | kumgang-deliverables.zip | TODO | ZIP absent (unzip -l exit 9). Verify contents, exclusion rules, extraction, clean startup and smoke test. |

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login; SMS stub only (no network code path); no decompiling; fictional data only; real names masked; own layout/colours (not the product's look); print forms own design (sizes from product board only).
