# STATE/CHECKLIST.md — living checklist (orchestrator owns)
Updated 2026-11-22 23:20 KST at Round 5 planning (next-round cutoff 2026-11-24 03:50:17 KST; packaging mode from 02:50:17). Inputs: STATE/REVIEW.md (Round 4: FAIL, both reviewers agree on attempt 2, Tests PASS, Regressions FOUND), driver gate (unit_api exit 0, 97 tests + 4 evidence checks, `STATE/logs/iter04_unit_api_tests.txt`; walkthrough exit 0, A–F passed 21:39:27–35 KST, `STATE/logs/iter04_walkthrough_tests.txt`), map K01–K26 (revision 2026-11-22 09:40, unchanged; IDs match matrix rows 1:1), PARITY_MATRIX.md (21 IN-PROGRESS, 5 TODO, 0 VERIFIED; Round 4 review items added per row). Background jobs finished: work/media.log ends TRANSCRIBE_DONE, work/archive.log ends ARCHIVE_DONE 2339, no job running (`pgrep`). Statuses apply to the scope of each row.

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert

## Round 4 review findings → Round 5 status
| # | Finding (STATE/REVIEW.md, Round 4) | Map/DoD | Status | Round 5 plan step |
|---|---|---|---|---|
| G1 | REGRESSION: memo-only ledger edit re-derives payer from the head's current name (`update_ledger`, `web.py:1449`) | K22 K19, DoD 4 | TODO | PLAN A1 |
| G2 | REGRESSION: `auth.session_user` runs `UPDATE … RETURNING` in `BEGIN IMMEDIATE`; signed-in reads fail during any write | K01 K07, DoD 3/7 | TODO | PLAN A2 |
| G3 | REGRESSION: failed `--reset` (short password) unlinks the DB first; 0 users, 0 rows left | K01, DoD 4 | TODO | PLAN A3 |
| G4 | REGRESSION (Sol): unknown screen returns 403 + `access.denied` instead of the Korean 404 | DoD 5 | TODO | PLAN A4 |
| G5 | Receipt review token omits amounts/payers; legacy rows migrated as `payer_defaulted = 0` | K19 K20, DoD 2/4 | TODO | PLAN B1 |
| G6 | Legacy-flag 확인 not bound to the reviewed consent/address/contact values | K04 K12 K25, DoD 2/4 | TODO | PLAN B2 |
| G7 | Upgraded DB keeps mode 0644 after credentials/secret added | K01, DoD 3 | TODO | PLAN B3 |
| G8 | Restore accepts snapshot with missing tables; discards later audit history; null actor | K01, DoD 3/4 | TODO | PLAN B4 |
| G9 | Failed sign-in stores the attempted identifier verbatim | K01, DoD 3/5 | TODO | PLAN B5 |
| G10 | `run_tests.sh` requires `work/` and vendor-derived `docs/evidence/` frames that the release must exclude | DoD 6, D7 | TODO | PLAN C1 |
| G11 | walkthroughs/REPORT.md says Round 4 pending; MIGRATION_NOTE says all backup recovery pending | D3, D4 | TODO | PLAN E1–E2 |
| G12 | Driver tie-break may accept completion with a peer-reported regression or no ZIP (`driver.py:111,286,391`) | DoD 6, D7 | TODO (owner only) | Not agent work: only the owner may change driver.py. |
| — | Reviewer matrix updates (header cites Round 4 driver run; F captures no longer pending; Round 4 review items on K01 K04 K07 K12 K19 K20 K22 K25) | DoD 1 | VERIFIED (orchestrator, 23:20) | `grep -c 'Round 3 driver and reviewer' PARITY_MATRIX.md` → 0; `grep -c pending PARITY_MATRIX.md` → 0; 26 rows, IDs identical to map (`diff` exit 0) |

Round 3 findings F2, F3 (partly, see G5), F4, F5 (partly, see G6), F6, F7 were addressed in Round 4 and passed both driver suites. F1 = G12 (owner). F8 driver-owned.

## Definition of Done (expanded)
| DoD | Requirement | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| 1 | Full workflow parity (K01–K26) | IN-PROGRESS | 0/26 VERIFIED, 21 IN-PROGRESS, 5 TODO (K11 K17 K18 K21 K26). A–F pass for scripted paths (Round 4 driver). All 17 **Manual** handoffs open. |
| 2 | Eliminate copy-paste | IN-PROGRESS | Intake→ledger, balance defaults, receipt-line reuse, group→print/outbox tested. Open: G1, G5, G6; import reconciliation; 17 manual handoffs. |
| 3 | Access and audit | IN-PROGRESS | Salted scrypt, hashed sessions with idle/absolute expiry, server role policy, append-only hash-chained audit, role-change invalidation: `test_round4.py` (97 OK, driver) + scenario F (`f_login/f_denied/f_audit.png`). Open: G2, G7, G8, G9. |
| 4 | Data reliability | IN-PROGRESS | Rollback, slot locking, receipt concurrency, closed-row immutability, SQLite backup/restore round trip (`test_local_backup_and_restore_round_trip`). Open: G1, G3, G8; CSV + XLSX import/export with dry run, ambiguous-match review, reconciliation, failed-import rollback; legacy formats unconfirmed (docs/MIGRATION_NOTE.md). |
| 5 | Operator experience and release | IN-PROGRESS | Korean UI, keyboard flow (scenario A), sanitized request log, HTML previews, receipt preview + history. Open: G4; print variants K08/K12/K13; K24 accounting reports; K20 donor statement; admin + user guides; installer/one-command deploy; clean-install check; ZIP. |
| 6 | Verification and security | IN-PROGRESS | Both suites exit 0 (Round 4 driver). Escaping, bound SQL, origin checks, role denial tested. Line coverage via stdlib `trace` (reviewer): services 94%, web 95%, auth 91%, db 98%, maintenance 18%, run.py 36%. Open: G10; adopted coverage target incl. maintenance/launcher; package secret/vendor scan; G12 (owner). |
| 7 | Scale (10,000 members) | TODO | No seed, benchmark, thresholds or results. Round 5 stretch S1. |

## 0. Evidence base (inputs)
| # | Item | Status | Evidence / note |
|---|---|---|---|
| E1 | 12 videos + info.json | VERIFIED | sources/videos/*.mp4 (12) |
| E2 | Frames every 3 s | VERIFIED | work/frames/NN_* (414 frames) |
| E3 | Frames viewed + notes work/notes/01..12.md | VERIFIED | 12 files with frame refs |
| E4 | OCR → work/ocr/ | VERIFIED | 12 dirs + 12 NN_*.md |
| E5 | Transcripts | VERIFIED | work/media.log ends TRANSCRIBE_DONE (checked 23:15); transcripts empty, frames are primary evidence |
| E6 | Archive snapshots fetched | VERIFIED | work/archive.log ends ARCHIVE_DONE 2339 (checked 23:15) |
| E6b | Archive snapshots converted/read | VERIFIED | 2,003 conversions, 2,329 snapshots (Round 4 builder + Sol) |
| E7 | Boards data1/data2/notice/qna | VERIFIED | sources/boards/* |
| E8 | sources/INDEX.md §6 gaps | VERIFIED | Round 4: `grep -n "still in progress" sources/INDEX.md` → no match (builder, exit 1) |
| E9 | Product board print kinds/sizes | VERIFIED | WORKFLOW_GUIDE 인쇄 절 (EV-123~127) |
| E10 | work/notes/sources.md | VERIFIED | present |

## 1. docs/WORKFLOW_GUIDE.md
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| W1 | Section per module | VERIFIED (draft) | `grep '^## '` |
| W2 | Exact Korean labels + EV ids | VERIFIED (draft) | quoted labels + EV refs |
| W3 | Who / inputs / saved / prints / correction path per module, across K01–K26 | IN-PROGRESS | Both reviewers: systematic per-ID account still missing. Round 5 stretch S3. |
| W4 | Observed/Inferred/Needs confirmation tags | VERIFIED (draft) | every bullet tagged |

## 2. prototype/
| # | Sub-requirement | Status | Evidence |
|---|---|---|---|
| P1 | One-command run, README | VERIFIED (Round 4 scope) | `python3 prototype/run.py`; bootstrap admin from env or printed once. G3 open for `--reset` |
| P2 | Own design, Korean UI, keyboard | IN-PROGRESS | Scenario A keyboard focus/Tab/Enter passed. Other routes unverified |
| P3 | Fictional seed data | VERIFIED | seed.py |
| P4 | 축원 입력/수정/삭제/검색 + 가족·영가 | IN-PROGRESS | Scenario A passed; delete refusal 422 (`test_delete_household_with_unpaid_registration_returns_422`); G6 open |
| P5 | 행사설정 + 행사접수 + 등 위치 + 미수 + 입금 | IN-PROGRESS | Scenario B passed. K14–K18 variants open |
| P6 | 종무 일일 수입/지출 + 결산 + 현황 | IN-PROGRESS | Scenario C passed. G1 open; monthly/yearly close open |
| P7 | 기부금영수증 + print HTML + 직인 placeholder + 발급내역 | IN-PROGRESS | Scenario D passed; HMAC review token. G5 open; donor statement open |
| P8 | Print previews 축원문/영가축원문/등표/위패/봉투·라벨 | IN-PROGRESS | Scenario E passed for 축원문. Other variants open |
| P9 | 생일 검색 + 편지 | IN-PROGRESS | handler tests; K10 variants open |
| P10 | 모듬 일괄 | IN-PROGRESS | handler tests; K09 variants open |
| P11 | SMS stub outbox only | IN-PROGRESS | `test_sms_source_has_no_network_clients`; G6 open |
| P12 | 일정, 회계 월/년·계표, 신수보기, 전체신도검색 | IN-PROGRESS | K11, K26 TODO; K24 reports open |
| P13 | run_tests.sh exit 0 | VERIFIED (Round 4 tree scope) | driver `iter04_unit_api_tests.txt`: 97 OK, EXIT=0. G10 open for release layout |
| P14 | Sign-in, roles, sessions, audit | IN-PROGRESS | Round 4 tests + scenario F. G2, G7, G8, G9 open |
| P15a | Local SQLite backup/restore | IN-PROGRESS | round trip + newer-schema/corrupt refusal pass. G8 open (missing tables, audit continuity, actor) |
| P15b | CSV + XLSX import/export, dry run, reconciliation, rollback | TODO | Round 5 PLAN D. openpyxl not installed and Round 4 pip install failed: use stdlib zipfile XLSX |
| P16 | 10k benchmark | TODO | Round 5 stretch S1 |

## 3. walkthroughs/
| # | Scenario | Status | Evidence |
|---|---|---|---|
| WT-a | 축원 입력 + 가족 + 영가 | VERIFIED (scripted scope) | driver 21:39:27 통과; a_household/a_family/a_spirit.png |
| WT-b | 인등 접수 + 등 위치 + 미수 → 입금 | VERIFIED (scripted scope) | driver 21:39:29 통과; b_intake.png, b_paid.png (posted ledger) |
| WT-c | 일일 수입지출 결산 | VERIFIED (scripted scope) | driver 21:39:31 통과; c_ledger/c_closed.png |
| WT-d | 기부금영수증 출력 | VERIFIED (scripted scope: preview + history) | driver 21:39:33 통과; d_receipt_preview (both reviewers viewed)/d_receipt_history.png |
| WT-e | 전체신도 인쇄/축원문 preview | VERIFIED (scripted scope) | driver 21:39:34 통과; e_print_hub/e_chukwon_preview.png |
| WT-f | log + screenshots + REPORT.md | IN-PROGRESS | Log and PNGs present; REPORT.md stale (G11) |
| WT-g | Sign-in / role denial / audit scenario F | VERIFIED (scripted scope) | driver 21:39:35 통과; f_login/f_denied/f_audit.png (Opus viewed f_denied) |
| WT-h | run.sh portable Python + SKIP 77 when Playwright missing | VERIFIED | Sol: `KUMGANG_PYTHON=/usr/bin/python3 bash walkthroughs/run.sh` → 77 with explanation; `bash -n` 0 |
| WT-i | Scenario G · 가져오기 dry run → 확정 → 내보내기 | TODO | Round 5 PLAN D6 |

## 4–7. Other deliverables
| # | Item | Status | Evidence |
|---|---|---|---|
| D4 | docs/MIGRATION_NOTE.md | VERIFIED (document scope) | Needs Round 5 correction (G11) and import section after PLAN D |
| D5 | docs/QUESTIONS_FOR_TEMPLE_ADMIN.md | VERIFIED (document scope) | covers all 26 IDs (Sol) |
| D6 | docs/EVIDENCE_INDEX.md + docs/evidence/ | VERIFIED (tree scope) | 134 claim rows, 4 evidence checks pass. G10: release-safe check needed |
| D7 | kumgang-deliverables.zip | TODO | Absent. Round 5 stretch S2 builds a packaging script and clean-extraction check; final ZIP in packaging mode |
| D8 | Admin guide + user guide | TODO | Round 5 stretch S3 or Round 6 |

## Rules compliance (check every review)
No git commit/push by agents; no sending/posting/login to external services; SMS stub only; no decompiling; fictional data only; real names masked; own layout and print forms; no passwords or secrets committed (bootstrap password from env or generated at runtime). driver.py, GOAL.md role assignment and LOOP_LOG.md untouched by agents.
