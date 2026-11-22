# STATE/PLAN.md — Round 2 work package for BUILDER (≈60 min, 2026-11-21 13:45 → ~14:50 KST)

## Round 2 parity handoff

Reviewer is Codex Sol with t3code review skill by owner decision 2026-11-21; do not revert

Continue this round’s work package from the existing changes. Update PARITY_MATRIX.md for affected workflows, naming the remaining steps and each test or original screenshot that exists. The driver runs the unit/API/evidence suite and the browser suite on loopback. Record coverage gaps for the four remaining baseline walkthroughs if the harness still only covers A. Existing instructions below are the Round 2 slice.

For Round 3, use the current STATE/REVIEW.md, the driver verdict and PARITY_MATRIX.md to select work. Fix failures first. Likely priorities are end-to-end reception/arrears, ledger and 기부금영수증 walkthroughs; operator accounts/permissions; and recoverable member/ledger imports. Reorder from actual review evidence. Work only in /workspace/kumgang with fictional data.

Read first: GOAL.md, STATE/CHECKLIST.md, STATE/BUILD_REPORT.md (Round 1), docs/WORKFLOW_GUIDE.md sections 기부금영수증 / 전체신도 인쇄 / 생일관리 / 모듬관리 / SMS / 일정관리, and work/notes/03–06,08.md. Work only in /workspace/kumgang. No git commit/push, no network sends or external logins.

State: evidence base + docs drafts are done; prototype core (축원/가족/영가, 행사설정/접수/등 위치/미수, 수입지출/결산/현황) works and `bash prototype/run_tests.sh` passes (29 tests + 4 evidence checks). Orchestrator confirmed the server serves 7 routes over loopback. Your sandbox cannot bind sockets or start Chrome: do NOT spend time retrying that; use the in-memory handler test path you already built.

Keep the existing stack (Python stdlib + SQLite, kumgang/web.py, services.py), existing visual design and conventions. Every new screen: Korean title, first input autofocus, Enter submits, logical tab order, listed in the nav + a shortcut (Alt+7, Alt+8, Alt+9, Alt+0 or a documented letter key), HTML-escaped output, POST-only mutations with the existing cross-origin guard. All seed data fictional.

## A. Evidence chore (≤5 min)
1. `nice -n 10 python3 work/read_archive.py` (it converts sources/archive/snap → work/archive_txt; make sure the remaining ~915 snapshots get converted; skip binaries as the script already does).
2. In sources/INDEX.md §6 replace only the "**Archives.**" bullet with the real numbers: ARCHIVE_DONE 2339 targets, files in sources/archive/snap, files in work/archive_txt (use `ls | wc -l`). Do not rewrite other sections.
Accept: `ls work/archive_txt | wc -l` ≥ 2000 (or explain the shortfall in BUILD_REPORT); INDEX bullet no longer says "still in progress".

## B. Prototype modules (priority order; stop B at ~45 min mark and go to C)
B1. 기부금영수증 (priority)
- Routes: `/receipts` (발급내역 list: 일련번호, 연도, 기부자, 금액, 발급일, 상태), `/receipts/new?household=<id>&year=<yyyy>` (lists eligible income ledger rows of that household/year from 시주내역 with checkboxes; uses existing `services.issue_receipt`), `/receipts/<id>/print` (print-preview HTML), POST `/receipts/<id>/void` (취소 + 사유; voided receipt keeps its number, shows "취소" watermark; its ledger rows become eligible again).
- Print HTML: own layout, `@page { size: A4; }`, fields: 일련번호 (YYYY-NNNN), 기부자 성명/주소/(주민번호 칸은 마스킹 placeholder "******-*******"), 기부금 단체 = fictional "연화사" with fictional address/고유번호 "000-00-00000", 기부내용 table (날짜·구분·금액), 합계 (숫자 + 한글 금액, e.g. "금 일십이만원정"), 발급일, a dashed box labelled "(직인)" as 직인 placeholder (no real seal image), a "인쇄" button using `window.print()` hidden under `@media print`.
- Link from 축원 detail ("기부금영수증 발급" + "기부금발급내역", matching EV-110 labels) and from nav.
- Tag in a code comment/README: legal form fields are **Needs confirmation** (data1 post on 기부금영수증 변경).
B2. 인쇄 미리보기 (priority) — replace the `/print` placeholder with a real hub
- Hub `/print`: choose 대상 (전체신도 / 모듬 / 행사 / 선택한 축원번호 list) and 양식: 축원문, 영가축원문, 등표, 위패, 봉투·라벨. Submit with GET → `/print/<kind>?...`.
- `/print/chukwon`: one block per 세대: 주소, 대주 + 가족 이름/생년 간지 or 나이 in 표시 순서, own simple bordered design, vertical text optional.
- `/print/spirit-chukwon`: 복위(대주) + 영가명 list per 세대.
- `/print/lamp?event=<id>`: one tag per 등 접수: 행사명, 등 위치 label (from lamp_slot), 동참자 이름; card size 74×210 mm via CSS (cite EV-126 in a comment).
- `/print/wipae?event=<id>|household=<id>`: one tablet per 영가 using `writing-mode: vertical-rl`, text like "故 ○○○ 영가" with 복위 line; own frame (plain CSS border, no product artwork).
- `/print/labels`: address labels grid (3×8 on A4) for selected 세대 (skip 주소불명).
- All print pages: `@media print` hides nav/buttons; page breaks between items (`break-after: page` for 위패/등표 where appropriate).
B3. 생일관리 `/birthdays`: filters 기간(월/일 from–to, 양력; if 음력 flag exists show it), 나이 from–to, 신도 구분; results table (축원번호, 이름, 관계, 생일, 나이); checkbox select → "생일 편지 미리보기" `/birthdays/letter?ids=...` (own letter text with name/age; fictional 사찰 name). Age computed with a single documented rule (만 나이 or 세는 나이 — choose one, mark **Needs confirmation**).
B4. 모듬관리 `/modum`: list groups with member counts; filter 축원 by 모듬/검색; checkbox select households → bulk actions: 모듬에 추가, 모듬에서 빼기, 선택 인쇄 (→ /print/chukwon or /print/labels with ids), 문자 보관함에 담기 (→ B5). Bulk action is one transaction; report count changed.
B5. SMS stub `/sms`: compose (본문, 대상 = selected households/ids or 모듬; only members with 휴대전화 and SMS 체크), POST writes rows into `sms_outbox` with status `보관(미발송)`; list page shows outbox with a fixed banner "이 시제품은 문자를 실제로 보내지 않습니다. 보관함에만 기록합니다." No network code: no urllib/http.client/smtplib/requests/socket connect in the SMS path.
B6. 일정관리 `/schedule`: month view as a simple table/list (default current KST month), add/edit/delete (날짜, 시간, 제목, 구분, 메모), "오늘 일정" already on the dashboard must reflect it.

## C. Tests (must pass; keep `bash prototype/run_tests.sh` exit 0)
Add `prototype/tests/test_round2.py` (or extend existing files) using the same in-memory handler + temp SQLite approach:
1. GET 200 + Korean `<title>` for: /receipts, /receipts/new?household=1&year=<seed year>, /print, /print/chukwon?scope=all, /print/spirit-chukwon?scope=all, /print/lamp?event=<seed 인등 event>, /print/wipae?household=<id with 영가>, /print/labels?scope=all, /birthdays, /modum, /sms, /schedule.
2. Receipt flow: issue via POST from eligible rows → 303 → print HTML contains 일련번호, 합계 number, 한글 금액, "(직인)"; issuing same rows again is rejected; void → rows eligible again; voided print shows "취소".
3. 한글 금액 unit test (e.g. 120000 → "일십이만", 1005000 → "일백만오천" — define and test your format).
4. Print content: 축원문 contains a seeded 대주 and family name; 등표 contains the seeded slot label; 위패 contains seeded 영가명 and `vertical-rl`; labels exclude 주소불명 세대.
5. 생일: month filter and age filter return expected seeded members (seed deterministic birthdays if needed).
6. 모듬: bulk add/remove changes counts atomically; invalid id aborts whole batch.
7. SMS: POST creates N outbox rows with status 보관(미발송), skips members without phone/SMS 체크; a test greps the SMS service/handler source for `urllib|http.client|smtplib|requests|socket` and asserts none.
8. 일정: create/edit/delete round-trip; HTML escaping of 제목.
Accept: `bash prototype/run_tests.sh; echo EXIT=$?` → EXIT=0, test count ≥ 29 + 15. Paste the tail (Ran N tests / OK / EXIT=0) into BUILD_REPORT.

## D. Stretch (only if A–C done, ≤10 min): walkthrough harness skeleton
- `walkthroughs/run_walkthroughs.py` run with `/workspace/venv/bin/python`: picks a free port, starts `prototype/run.py --db <tmp> --reset` as subprocess, waits for HTTP 200, runs scenario (a) 새 신도 축원 입력 + 가족 + 영가 using keyboard (Tab/Enter) where possible, saves `walkthroughs/screenshots/a_*.png`, appends to `walkthroughs/output.log`, exits non-zero on any failed assertion, always kills the server.
- `walkthroughs/run.sh` wrapper. Do NOT hook it into run_tests.sh yet; do not claim it ran (your sandbox can't). Orchestrator/driver will run it in Round 3.

## E. Update docs/README minimal
- prototype/README.md: add new screens + shortcuts + "SMS는 보관함 기록만" + print usage (browser 인쇄 → PDF).
- No changes to WORKFLOW_GUIDE this round except fixing a link if you add one.

## Report (STATE/BUILD_REPORT.md, overwrite, title "Round 2 빌드 보고서")
Per task A–E: done/not done, files changed, exact commands run with real exit codes and output tails. Mark anything not executed as "미실행". Do not claim browser/TCP verification.

## Acceptance summary (orchestrator will check)
- `bash prototype/run_tests.sh` EXIT=0 with the new tests listed in C.
- Orchestrator curl over loopback: /receipts, /print/chukwon?scope=all, /print/lamp?event=…, /print/wipae?…, /birthdays, /modum, /sms, /schedule → 200.
- `grep -rnE 'urllib|http\.client|smtplib|requests' prototype/kumgang` → nothing in SMS path.
- INDEX §6 Archives bullet updated; work/archive_txt count reported.
