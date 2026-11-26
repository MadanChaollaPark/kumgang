# iter08 build

## Lane k18-rites

# Round 8 K18 builder report

2026-11-26 08:52 KST. The K18 local operator journey passed. The matrix proposal is IN-PROGRESS pending the driver's integrated capture and packaged verification.

## Delivered

- The household entry opens a form with the 대주 selected and the household's other family members available. Both 생전예수재 and 생전위패 save the selected member, date, optional same-household event registration, tablet text and internal memo. The list filters by kind and ritual year. The two original print previews use `(직인)` and exclude the internal memo.
- Staff can edit and confirm cancellation. Cancellation retains a read-only record with a marked preview and disabled print button. An administrator can confirm permanent deletion. The audit chain records creation, edits, cancellation and deletion with structured changes. Deleted IDs are reserved so an old URL cannot point to a new record.
- Local date rules validate Gregorian dates and reject the leap-month flag for solar dates. For lunar dates the operator enters the month and a day from 1 to 30, and verifies the actual intercalation and month length against the calendar. Saving after a linked family name correction updates the patron snapshot. A detached record keeps the last saved name until a replacement family member is selected.
- The lane guide proposes adding official lesson 04 at 00:30 to the K18 appendix. The local frame `work/frames/04_8coj7-V7vEI/f_00011.jpg` shows `생전예수재` in `영가관리` → `양식지정` with a `미리보기` button. Update 81 items 4–5 confirm the leap-month option and 생전위패. Post 80 confirms seal support. [Lesson 04 at 00:30](https://youtu.be/8coj7-V7vEI?t=30) · [Update 81](https://www.twotwocom.co.kr/bbs/board.php?bo_table=data1&wr_id=81) · [Post 80](https://www.twotwocom.co.kr/bbs/board.php?bo_table=data1&wr_id=80)

## Verification

| Command | Outcome |
| --- | --- |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_lane_k18_rites.py' -v` | Exit 0, eight named lane tests. Includes both kinds and filters, date and link validation, correction audit, admin deletion and stale URL, family link loss, escaped print, and rendered walkthrough labels. |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 python3 prototype/tests/check_evidence.py --root /workspace/kumgang` | Exit 0, four read-only research checks. |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` | Lane worktree exit 1 at the evidence prerequisite because it has no citation frames. Final scratch copy of the lane with read-only links to `work/frames` and `work/notes` and an empty `prototype/data` passed, exit 0, four evidence checks and 195 unit/API tests. Earlier scratch attempts exposed a missing fixture directory and a 10-second timeout in `test_restore_into_missing_destination_rejects_wrong_password`. The final serial run passed both. |
| `PYTHONDONTWRITEBYTECODE=1 TMPDIR=<temporary directory> flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only k18 --out <temporary directory>/captures` | Exit 0, one passing K18 journey on both runs. Final run at 07:32:13 KST. |
| `PYTHONDONTWRITEBYTECODE=1 TMPDIR=<scratch directory> flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh` | Run in a scratch copy only. First attempt exited 1 with a fixture account-creation timeout in G. On the serial retry, scenarios A–G and K18 all passed from 08:48:01 through 08:48:18 KST. The release wrapper exited 1 in clean-install `ReleaseEvidenceChecks.test_vendor_media_excluded` because the frozen filename regex only allows A–G PNGs. |
| `git diff --check` | Exit 0. `git status --short --untracked-files=all` listed only the four assigned paths. |

The named Playwright journey `living_rites_journey` exercises household and family setup, optional registration linkage, failed solar leap-month entry and successful lunar save, edit and print, a separate tablet print, filters, dismissing and accepting cancel and delete confirmations, direct viewer denial, and the administrator audit trail. The temporary preview `k18_rite_print.png` was visually inspected. It showed fictional `가상하늘등`, `음력 윤달 2025년 6월 13일`, the revised tablet text and `(직인)`. PNG 1440 × 1000, 76,952 bytes, SHA-256 `07b69e17f05b6f60811503082916663d7532eeb04d5d730e80621acbab08351c`. The runner closed its Chromium instances and loopback servers. Temporary profiles, databases, scratch trees and capture were removed. The driver run supplies the evidence of record at `walkthroughs/screenshots/k18_rite_print.png`.

## Driver handoff and open items

- The clean-install media gate needs to allow the original lane PNGs declared by scenario discovery while continuing to reject other media. The failure was reproduced at `prototype/tests/check_evidence.py:121` with `k18_rite_print.png`. The sidebar displays `Alt Y`, while `prototype/kumgang/static/app.js:11` handles only digits and `M` or `S`. The menu link and labelled form keyboard flow passed.
- Confirm vendor entry points, required 생전위패 fields and print variants, actual lunar-calendar rules and approved temple seal and paper specifications.

## Files changed

- `prototype/kumgang/domains/rites.py`
- `prototype/tests/test_lane_k18_rites.py`
- `walkthroughs/scenarios/k18_rites.py`
- `docs/lanes/k18-rites.md`


## Lane k21-member-receipt

# Round 8 K21 builder report

2026-11-26 KST · k21-member-receipt

## Delivered

- **Inferred** · 가족사항 opens a member-specific receipt form with the member name, applicable household address, current KST year, editable 유형, and eligible 시주 rows for the selected year. The linked member supplies the name. The address and 유형 can be corrected for the receipt.
- **Inferred** · Mismatch review binds the core donor, address, masked identifier, transaction and actor token to the selected family member and 유형. `services.issue_receipt` saves the receipt and items. The lane saves `member_id` and `donation_class` in the same transaction as the structured `member_receipt.issue` audit.
- **Inferred** · The original print preview shows 기부자용 and 보관용 with the same serial number, amount and `(직인)`. 개인 발급내역 reopens the two copies. Core history and void mark the earlier receipt 취소 and release the ledger line for reissue with a new serial number. Voided two-copy previews have a watermark and disabled printing, including print-media content.
- **Observed** · The 2.0 notice shows family selection and the individual form in photos 4–6, and an example `종교단체기부금 / 41` in photos 8–9. It directs operators to print two and retain one. The lane doc proposes a versioned appendix entry. [2.0 notice](https://www.twotwocom.co.kr/bbs/board.php?bo_table=notice&wr_id=60)
- **Observed** · The 3.0 product page describes issuing and printing from recorded 시주내역 and reviewing history. Official video 01 at 00:57 (`f_00020.jpg`) shows 가족사항 and 기부금발급내역. [3.0 product page](https://www.twotwocom.co.kr/document/sub2_1) · [Video 01 at 00:57](https://youtu.be/8U9fRTqueiw?t=57)

## Verification

| Command | Result |
| --- | --- |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s prototype/tests -p 'test_lane_k21_member_receipt.py' -v` | Exit 0, 8 passed. The first draft run exposed a wrong audit JSON column name and a duplicate amount assertion in the tests. Both were corrected. |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 python3 -m unittest discover -s prototype/tests -p 'test_contracts.py' -v` | Exit 0, 13 passed. |
| `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh` | Direct worktree exit 1 because it lacks `work/frames`. A scratch copy of tracked files with a read-only reference to the research frames passed all four evidence checks on the first run and exposed a pre-existing `prototype/data` setup dependency in `test_package_rejects_pass_count_below_scenario_count`. After creating the scratch data directory, the canonical command exited 0 with 4 evidence checks and 195 unit/API tests passing. |
| `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only k21 --out <temporary captures>` | Exit 0 at 07:29:37 with one scenario passed. It adds a payer-mismatched 시주 and a 기도 fee, issues after review, verifies core history, voids, checks disabled print and reissues with a corrected address. |
| `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python - <temporary directory>`, then `pdfinfo` and `pdftotext -layout` | Exit 0. Re-ran the scenario with a temporary persistent profile and `page.pdf(prefer_css_page_size=True)`. The PDF had two A4 pages. Text extraction confirmed 기부자용, then 보관용, with the same reissue number and 125,000원. |
| `flock --close /workspace/vendor-hunt/next-run/run/browser.lock bash walkthroughs/run.sh` in the scratch copy | Browser phase 07:31:55–07:32:09, 8 passed, 0 failed, 0 skipped. Candidate ZIP built. Overall exit 1 during clean-install evidence validation. `ReleaseEvidenceChecks.test_vendor_media_excluded` accepts only A–G screenshot filenames and rejects `walkthroughs/screenshots/k21_two_copies.png`. The guard is frozen for this lane. |
| `git diff --check`, assigned path comparison and K01–K26 ID diff | Exit 0. Exactly the four assigned paths differ. |

The scenario is `member_receipt_copies_and_correction`. Both runner invocations generated the same original 1440×1772 PNG of fictional reissue `2026-0002`. Visual inspection confirmed the corrected address, `종교단체 기부금`, 125,000원, both labels and both seal placeholders. SHA-256 was `861385ea12650fac13f7b66080d2ee7768fc2c5fa5bec43d2dc889f5170337ef` (154662 bytes). Driver capture location is `walkthroughs/screenshots/k21_two_copies.png`. Builder PNGs, PDFs, temporary profiles, fictional databases and scratch packages were cleaned up. The harness binds the temporary app on loopback port 0 and stops each server on exit.

## Decisions and open items

- **Inferred** · `종교단체 기부금` is an editable receipt-wide default. The linked family record supplies the name, and the address edit applies to the receipt. **Needs confirmation** · Current donation categories and codes, 3.0 family-issued form, approved seal and electronic issuance requirements.
- Core history opens its existing single-copy preview with the void form. Its cancelled preview retains the print button. The family receipt screen opens the dedicated two-copy preview with void print suppression. Direct core history access to the two-copy preview and a common void print guard would require contract edits.
- Driver integration needs the release evidence guard to allow the exact screenshots declared by discovered scenarios while preserving the media exclusion check. The matrix stays IN-PROGRESS pending the full driver run and review of its capture.

## Files changed

- `prototype/kumgang/domains/member_receipt.py`
- `prototype/tests/test_lane_k21_member_receipt.py`
- `walkthroughs/scenarios/k21_member_receipt.py`
- `docs/lanes/k21-member-receipt.md`


## Lane k24-accounting

# Round 8 K24 accounting builder report

Completed 2026-11-26 KST. The assigned monthly and yearly closing and print package is implemented. The driver matrix proposal is `IN-PROGRESS` pending integrated captures and the open mapped items below.

## Files changed

- `prototype/kumgang/domains/accounting.py` adds period review, a daily and monthly closing queue, transactional close and reopening, signer presets and three print previews.
- `prototype/tests/test_lane_k24_accounting.py` adds ten HTTP tests covering sums, event payments, prerequisites, carry, stale periods, reopening authorization and audit, print filters, signer replay, balance and labels.
- `walkthroughs/scenarios/k24_accounting.py` adds the fictional-data `accounting_period_and_prints` scenario and its two capture targets.
- `docs/lanes/k24-accounting.md` documents the operator flow, evidence tags, proposed map appendix entries and remaining contract questions.

## Commands and outcomes

| Check | Actual result |
| --- | --- |
| `python3 -m unittest discover -s prototype/tests -p 'test_lane_k24_accounting.py' -v` | Final exit 0, 10 passed. An earlier fixture supplied an unencoded Korean query value. The fixture now uses URL encoding. |
| `nice -n 10 bash prototype/run_tests.sh` | The lane worktree entry point exited 1 at the evidence check because the local research frames are outside it. The same unmodified command then exited 0 in a temporary copy of the tracked worktree files, with `prototype/data` created and `work/frames` linked to the read-only reference tree. Four evidence checks and 197 unit/API tests passed. The first scratch attempt lacked the empty data directory required by a packaging contract test. |
| `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only k24 --out "$capture_dir"` | Exit 0 at 08:53:19 KST. One passed, zero failures or skips. The runner used a temporary fictional database, an ephemeral loopback port and a temporary Playwright Chromium profile. |
| `git diff --check` | Exit 0. |

The browser scenario used keyboard submission to select periods, reached daily closing from the queue, exercised 422 prerequisites and a direct 403 on viewer reopening, reopened with an administrator reason, reclosed the same record, closed the year, edited and reused signer names, and inspected all three print previews. A unit test independently confirms the inclusion of an event payment posted through the existing ledger link.

## Fictional outcome captures

Both final captures were inspected. They showed three transactions, 58,000원 total income and 12,000원 total expense for January 2041.

| Driver capture path | Visible result | SHA-256 of temporary builder PNG |
| --- | --- | --- |
| `walkthroughs/screenshots/k24_closed.png` | Saved month with 30,000원 carry-in, 76,000원 carry-out and the latest reopen reason | `9c3b23636115914cce18be8ef315836c6a2640e64ad357eb93ced39cfbb543de` |
| `walkthroughs/screenshots/k24_schedule.png` | Print preview with matching totals, 46,000원 period change and 관·항·목 subtotals | `6a46659c82ff23ec5335f3f7339f0d3e82d8b7faaca83e4b06f8c115e1d99015` |

The matrix screenshot field is `Pending` until the driver run produces the captures of record. The builder captures were temporary.

## Decisions and gaps

- Period snapshots use the previous completed close of the same kind for carry-forward. Corrections reopen closes in reverse order and reclose them in chronological order so later carry values can be recalculated. A year close also depends on every month with activity.
- The existing daily-entry rules allow postings on previously unused dates inside a closed period. The lane compares current ledger totals and states with stored closes, flags discrepancies and prevents stale snapshots from feeding a later close. Reopening a period leaves existing daily closing controls in place. The latest reason is stored on the period record and the audit records the action and structured changes.
- Print previews read live non-deleted transactions. The account schedule can include the scoped historical ledger balance, while period carry is taken from completed snapshots. The resolution defaults its optional print payment date to the period end. These behaviors are pilot choices pending vendor or temple confirmation.
- Account-name maintenance, persistent report-scope presets, cash flow and budgets, and vendor approval and reversal details remain open. The driver owns the integrated suite and capture publication. No frozen contracts or workflow IDs were edited.


## Lane k25-messaging

# Round 8 K25 문자 발송 준비

2026-11-26 KST. 작업 브랜치에서 출처별 대상 선택부터 수신자 검토, 정정, 로컬 보관과 이력 조회를 구현했다. 워크플로 ID, 공유 계약과 기존 매트릭스는 드라이버가 관리한다.

## 변경 파일

- `prototype/kumgang/domains/messaging.py`
- `prototype/tests/test_lane_k25_messaging.py`
- `walkthroughs/scenarios/k25_messaging.py`
- `docs/lanes/k25-messaging.md`

## 검증과 결과

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s prototype/tests -p 'test_lane_k25_messaging.py' -v` 종료 0, K25 테스트 10개 통과. 동일 명령의 패턴을 `test_contracts.py`로 바꾼 실행도 종료 0, 계약 테스트 13개 통과. 공식 보관 프레임 디렉터리의 `sha256sum -c SHA256SUMS`는 종료 0, 12개 확인.
- `PYTHONDONTWRITEBYTECODE=1 nice -n 10 bash prototype/run_tests.sh`는 완성본의 임시 복사본에서 종료 0. 연구 근거 4개와 단위·HTTP 테스트 197개가 통과했다. 작업 브랜치에서 최초 실행은 로컬 연구 프레임이 없어 종료 1이었고 임시 복사본에서 `/workspace/kumgang/work/{frames,notes}`를 읽기 전용 참조로 연결했다. 독립 계약 테스트의 패키지 검사에 필요한 `PARITY_MATRIX.md`와 테스트용 빈 `prototype/data`를 임시 복사본에 준비했다. 테스트나 공유 파일에 우회 조건을 추가하지 않았다.
- `PYTHONDONTWRITEBYTECODE=1 flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only k25 --out <temporary-directory>`는 종료 0. `local_archive_journey`가 08:53:14 KST에 통과했다. 임시 프로필, 개별 가상 DB, 임시 루프백 포트에서 축원 직접 열기, 모듬, 생일, 기간 만료 및 행사 출처를 확인했다. 행사 검토에서 제외 사유와 선택 해제, 템플릿 치환과 49바이트 표기, 검토 후 휴대전화 변경의 보관 거부, 새 검토와 보관 및 감사 기록을 확인했다. 보관 결과에는 `보관(미발송)`, 출처, 회신번호, 문구 이름, 본문이 보인다.
- 두 PNG를 육안으로 확인했다. `k25_review.png`는 96,028바이트, SHA-256 `dd218278d104c2a878026990a3297e136a71b6c3c6aae9190d135e4631224dff`. `k25_archived.png`는 92,441바이트, SHA-256 `827479981426203dc23b712134633ef5f76eeaa1495079af15cf7b7fb4a26872`. 빌더 임시 캡처를 정리했으며 브라우저 실행기가 임시 서버, 데이터베이스와 프로필을 닫았다. 드라이버가 통합 실행에서 `walkthroughs/screenshots/` 경로에 새로 생성한다.
- `git diff --check` 종료 0. 변경은 위 네 파일에 한정된다. 네트워크 클라이언트 금지, 권한 및 감사 계약, 보관 재요청에서 중복 방지, 이전 보관함 데이터 표시를 테스트했다.
- 동결된 `ReleaseEvidenceChecks.test_vendor_media_excluded`를 임시 루트에서 실제 `k25_archived.png`로 단독 실행했다. 종료 1로 실패를 재현했다. 현재 검사식의 `[a-g]_` 제한이 시나리오에서 발견한 새 K25 파일명과 충돌한다. 드라이버가 배포 시 허용 PNG 범위를 시나리오 목록 기준으로 맞추면 된다. 통합 브라우저와 깨끗한 설치 검사는 드라이버 몫이다.

## 결정과 남은 범위

- **Inferred** 행사·모듬·축원은 세대 연락처, 생일은 본인 연락처와 세대 동의, 만료는 유효한 접수의 세대 연락처를 쓴다. 대주 생일에는 축원 휴대전화 대체가 가능하다. 만료 기준은 접수 종료일 우선과 행사 종료일 대체다. 대상이 1,000건을 넘으면 묶음별로 검토한다.
- **Inferred** 보관 레코드의 `byte_count`는 치환된 대상별 값 중 최대값이며 일관되게 전체 묶음의 SMS/MMS 종류를 정한다. 각 대상별 본문과 길이를 보관한다. 동의·번호·대상·본문·회신번호·템플릿이 바뀌면 다시 검토한다. 검토 서명을 재제출하면 새 레코드가 생기지 않는다.
- **Needs confirmation** 전체신도검색 및 특수 대상 선택, 기존 생일·달력·모듬·행사 화면의 직접 연결, MMS 이미지, 작업 간 발송 선택 유지와 가족의 세대 번호 대체 규칙이 추가 범위다. 통신사 인코딩과 음력 달력 세부 규칙도 확인이 필요하다. 송신은 로컬 보관 범위 밖이다.
- **Observed** 휴대전화 없는 가족의 선택지, SMS/MMS의 화면 표시 한도와 문구 재사용 근거를 기존 K25 아래 부록 후보로 제안했다. 상세 위치는 [K25 작업 문서](/workspace/vendor-hunt/next-run/run/kumgang/worktrees/iter08-th2ralim/k25-messaging/docs/lanes/k25-messaging.md)에 기록했다.
- 매트릭스 제안은 K25 한 건이며, 드라이버 통합 캡처 및 검토 전에는 `IN-PROGRESS`로 유지한다.

