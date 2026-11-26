# Round 8 shared contracts (frozen)

Planner-owned. Builders read this file and implement inside their own lane paths only. If a lane needs a contract change, it records the request under "Contract requests" in its `docs/lanes/<lane>.md` and works around it without editing frozen files.

## Frozen files

| Area | Files |
| --- | --- |
| Schema and migrations | `prototype/kumgang/db.py` (`SCHEMA7_TABLES`, `SCHEMA7_COLUMNS`, `migrate_schema7`, `SCHEMA8_COLUMNS`, `migrate_schema8`), `prototype/kumgang/maintenance.py` (version-aware backup/restore), `prototype/kumgang/seed.py`, `prototype/tests/fixtures/` |
| Sign-in, roles, audit | `prototype/kumgang/auth.py`, `prototype/run.py` |
| Routing, menus, app shell, print shell | `prototype/kumgang/web.py`, `prototype/kumgang/domains/__init__.py`, `prototype/kumgang/static/` |
| Core services | `prototype/kumgang/services.py` (lanes call its functions and must not change them) |
| Test and walkthrough discovery, release | `prototype/run_tests.sh`, `prototype/tests/check_evidence.py`, `prototype/tests/test_contracts.py`, all existing `prototype/tests/test_*.py`, `prototype/tests/coverage_target.md`, `walkthroughs/run.sh`, `walkthroughs/run_walkthroughs.py`, `walkthroughs/REPORT.md`, `walkthroughs/output.log`, `walkthroughs/screenshots/`, `tools/` |
| Shared documents | `PARITY_MATRIX.md`, `README.md`, `prototype/README.md`, `docs/*.md` (this file, guides, evidence index, questions, migration note, benchmark), `docs/evidence/` |

## Schema 9

`SCHEMA_VERSION = 9`. `db.init` upgrades schema 4–8 files in place. Each family member receives a durable `member.reading_identity` for open reading forms. Renewals retain their predecessor link after cancellation, and a partial unique index allows one active successor. `maintenance.snapshot_structure` checks backups against their recorded schema version. A destination file newer than the app is refused before any change (`test_restore_refuses_newer_schema_destination_without_changes`).

| Lane | Tables and columns it writes |
| --- | --- |
| FOUNDATION import | `import_row_outcome(file_sha256, row_number, outcome '건너뛰기'/'반영', applied_hash)`, `import_change(audit_id → audit_log, entity, entity_id, fields_json)` |
| K17 | `registration.term_start`, `registration.term_end` (NULL uses the event dates), `registration.renewed_from_id` (unique across active successors), `arrears_adjustment(registration_id, kind '수정'/'0원'/'취소', before_pledged, after_pledged, reason, actor_id, created_at)` |
| K26 | `memorial_plan(spirit_id unique, death_date, rule, created_at, updated_at)`, `schedule.memorial_plan_id`, `schedule.memorial_seq` 1–7 (unique per plan), `spirit.memorial_revision` (changes on save and cancellation) |
| K11 | `sinsu_reading(household_id, member_id, name, gender, calendar, leap_month, birth_y/m/d, birth_hour, kind '년신수'/'평생신수', reading_year, result_json, revision, created_at, updated_at)`, `sinsu_submission(nonce, request_digest, reading_id)` |
| K18 | `living_rite(household_id, member_id, registration_id, kind '생전예수재'/'생전위패', patron_name, calendar, leap_month, rite_y/m/d, tablet_text, memo, status '접수'/'취소', created_at, updated_at)` |
| K21 | `receipt.member_id`, `receipt.donation_class` (receipt numbering and items stay in `services.issue_receipt`) |
| K24 | `period_close(kind '월'/'년', period 'YYYY-MM'/'YYYY', income, expense, carry_in, carry_out, count, closed_at, worker, reopened_at, reopen_reason)` unique per kind and period; `signer_preset(report '계표'/'결의서'/'총계정원장', role_label, name, ord)` |
| K25 | `sms_template(name unique, body, kind 'SMS'/'MMS', created_at, updated_at)`, `sms_outbox.source`, `.callback`, `.template_id`, `.byte_count`. Status stays `보관(미발송)`. Nothing is ever sent. |

## Routes, roles and audit

`prototype/kumgang/domains/__init__.py` lists every lane route with its handler (`<module>.<function>`) and its roles per method. `auth.ROLE_POLICY` merges them, and the shell enforces them before the handler runs. Denials return 403 and write `access.denied`. A successful POST on a lane route must call `page.record_write(...)` or `page.record_update(...)` and return `page.redirect(...)`. The shell then writes a hash-chained audit row whose action is the route name (for example `term.extend`). POST handlers run inside one write transaction, so a raised `services.RuleError` (422) or `services.NotFound` (404) rolls back everything.

Handler signature: `def handler(page, *path_ids)`; it returns `(status, body)` built with `page.content`, `page.redirect` or `page.print_document`. Use the HTML helpers from `kumgang.web` (`h`, `field`, `input_box`, `select_box`, `check`, `form`, `panel`, `table`, `buttons`, `button`, `link`, `hidden`, `money`, `badge`) and escape every value. Lane modules may import `kumgang.web` and `kumgang.services` at module level because `domains.handler` loads them on first request. `domains/__init__.py` itself imports neither.

Menus: `domains.NAV` adds 신수보기 (Alt N), 생전예수재·위패 (Alt Y), 회계관리 (Alt K) and 문자 발송 준비 (Alt T). Entry buttons on frozen pages come from `domains.LINKS`:

| Page | Buttons |
| --- | --- |
| 행사접수 상세 `/intake/<id>` | 기간 연장 → `/intake/<id>/extend`, 미수 정정 → `/intake/<id>/adjust` |
| 축원 가족사항 row | `<이름> 개인 기부금영수증` → `/chukwon/<h>/member/<m>/receipt`, `<이름> 신수 입력` → `/sinsu/new?member=<m>` |
| 축원 영가 row | `<영가명> 49재 일정` → `/chukwon/<h>/spirit/<s>/49jae` |
| 축원 page actions | 생전예수재·위패 → `/rites/new?household=<h>`, 이 축원 문자 준비 → `/messages?household=<h>` |

Notice keys for redirects are in `domains.NOTICES`.

## Print interface

Print pages call `page.print_document(title, body, back, status=200, printable=True)`. The body is `<div class="print-stack">` holding one `<article class="print-paper">` per sheet; the shared stylesheet breaks pages between articles. Lane-specific layout uses inline structure and existing classes only (`print-details`, `receipt-total`, `receipt-sign`, `label-grid`); `static/app.css` is frozen. Seals render as the text placeholder `(직인)`. Layouts are original; no vendor artwork.

## Tests and walkthroughs

- Unit/API: each lane adds `prototype/tests/test_lane_<slug>.py`. `prototype/run_tests.sh` discovers it. Reuse `from test_web import WebFixture, PROTOTYPE, auth, db, svc, web` with `in_process = True`.
- Browser: each lane fills `walkthroughs/scenarios/<stem>.py` with `SCENARIOS = ((name, function, (png, ...)),)` and `LABELS`. `function(page, expect, screenshots, ctx)` runs after an administrator sign-in on a fresh fictional database (`ctx.base_url`, `ctx.admin_password`, `ctx.viewer_password`, `ctx.login(user, password)`). PNG names start with the stem's first token (`k17_term.py` → `k17_*.png`). Do not import Playwright at module level; `expect` is passed in.
- Builder browser check: `flock --close /workspace/vendor-hunt/next-run/run/browser.lock /workspace/venv/bin/python walkthroughs/run_walkthroughs.py --only <prefix> --out /tmp/<lane>-captures` (exit 0, 77 when the sandbox cannot start a server or Chromium). It leaves `REPORT.md`, `output.log` and `walkthroughs/screenshots/` untouched. Only the driver's full `bash walkthroughs/run.sh` produces the captures of record.
- Release gate: `tools/package.sh` requires the RUN-block pass count to equal the number of discovered scenarios and its PNG list to equal theirs (`test_package_rejects_pass_count_below_scenario_count`).
