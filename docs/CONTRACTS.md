# Round 8 shared contracts (frozen)

Planner-owned. Builders read this file and implement inside their own lane paths only. If a lane needs a contract change, it records the request under "Contract requests" in its `docs/lanes/<lane>.md` and works around it without editing frozen files.

## Frozen files

| Area | Files |
| --- | --- |
| Schema and migrations | `prototype/kumgang/db.py` (schema 7: `SCHEMA7_TABLES`, `SCHEMA7_COLUMNS`, `migrate_schema7`), `prototype/kumgang/maintenance.py` (version-aware backup/restore), `prototype/kumgang/seed.py`, `prototype/tests/fixtures/` |
| Sign-in, roles, audit | `prototype/kumgang/auth.py`, `prototype/run.py` |
| Routing, menus, app shell, print shell | `prototype/kumgang/web.py`, `prototype/kumgang/domains/__init__.py`, `prototype/kumgang/static/` |
| Core services | `prototype/kumgang/services.py` (lanes call its functions and must not change them) |
| Test and walkthrough discovery, release | `prototype/run_tests.sh`, `prototype/tests/check_evidence.py`, `prototype/tests/test_contracts.py`, all existing `prototype/tests/test_*.py`, `prototype/tests/coverage_target.md`, `walkthroughs/run.sh`, `walkthroughs/run_walkthroughs.py`, `walkthroughs/REPORT.md`, `walkthroughs/output.log`, `walkthroughs/screenshots/`, `tools/` |
| Shared documents | `PARITY_MATRIX.md`, `README.md`, `prototype/README.md`, `docs/*.md` (this file, guides, evidence index, questions, migration note, benchmark), `docs/evidence/` |

## Schema 7

`SCHEMA_VERSION = 7`. `db.init` upgrades schema 4–6 files in place. Older files restore and back up through `maintenance.snapshot_structure`, which does not require schema 7 parts from schema 4–6 files. A destination file newer than the app is refused before any change (`test_restore_refuses_newer_schema_destination_without_changes`).

| Lane | Tables and columns it writes |
| --- | --- |
| FOUNDATION import | `import_row_outcome(file_sha256, row_number, outcome '건너뛰기'/'반영', applied_hash)`, `import_change(audit_id → audit_log, entity, entity_id, fields_json)` |
| K17 | `registration.term_start`, `registration.term_end` (NULL means the event's `start_on`/`end_on`; upgrades backfill them), `registration.renewed_from_id` (unique), `arrears_adjustment(registration_id, kind '수정'/'0원'/'취소', before_pledged, after_pledged, reason, actor_id, created_at)` |
| K26 | `memorial_plan(spirit_id unique, death_date, rule, created_at, updated_at)`, `schedule.memorial_plan_id`, `schedule.memorial_seq` 1–7 (unique per plan) |
| K11 | `sinsu_reading(household_id, member_id, name, gender, calendar, leap_month, birth_y/m/d, birth_hour, kind '년신수'/'평생신수', reading_year, result_json, created_at, updated_at)` |
| K18 | `living_rite(household_id, member_id, registration_id, kind '생전예수재'/'생전위패', patron_name, calendar, leap_month, rite_y/m/d, tablet_text, memo, status '접수'/'취소', created_at, updated_at)` |
| K21 | `receipt.member_id`, `receipt.donation_class` (receipt numbering and items stay in `services.issue_receipt`) |
| K24 | `period_close(kind '월'/'년', period 'YYYY-MM'/'YYYY', income, expense, carry_in, carry_out, count, closed_at, worker, reopened_at, reopen_reason)` unique per kind and period; `signer_preset(report '계표'/'결의서'/'총계정원장', role_label, name, ord)` |
| K25 | `sms_template(name unique, body, kind 'SMS'/'MMS', created_at, updated_at)`, `sms_outbox.source`, `.callback`, `.template_id`, `.byte_count`. Status stays `보관(미발송)`. Nothing is ever sent. |

Schema 12 adds `sms_archive_context` for the reviewed audience scope and optional local MMS image. It is written with the outbox row. Previously archived rows remain readable. The review signature binds the attachment name, type, byte length and digest. Recipient reuse applies the stored selection to the current source and verifies the current identity and consent before checking recipients.

The household-search handoff uses a POST with the current search fields for `source=search`. Calendar handoffs use `source=birthday` or `source=expiry` with the calendar's ISO `start_on` and `end_on` dates. These fields are carried into review, archive and selection reuse. Date-scoped birthday recipients use occurrence keys so a second occurrence in the same range stays separately selectable.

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

## Round 9 changes (planner, 2026-11-26)

Frozen file list is unchanged except screenshots: only the 18 core A–G PNGs are frozen by exact path. Each lane owns its own exact `walkthroughs/screenshots/<prefix>_*.png` files (listed in `STATE/logs/iter09_lanes.json`), writes them with `run_walkthroughs.py --only <prefix> --out walkthroughs/screenshots`, and commits them. PNGs stay flat in `walkthroughs/screenshots/` (no subfolders).

| Change | Files | Contract test |
| --- | --- | --- |
| Registration terms: NULL `term_start`/`term_end` mean "follow the event". Upgrades no longer copy event dates; Round 8 copies that still equal the event (and are not K17 renewals) are cleared on start-up. Readers use `COALESCE(r.term_end, e.end_on)`. | `db.py` `migrate_schema7` | `test_upgraded_registration_term_follows_event_edit_like_new_registration`, `test_round8_backfilled_terms_are_cleared_but_renewals_keep_dates` |
| Household deletion is refused (422, nothing audited) while `living_rite` rows exist or a spirit has a `memorial_plan`; spirit deletion is refused while it has a `memorial_plan`. | `services.py` `delete_household`, `delete_spirit` | `test_household_delete_refused_while_living_rite_exists`, `test_household_and_spirit_delete_refused_while_49jae_plan_exists` |
| Core receipt preview `/receipts/<id>/print` disables 인쇄 and wraps a cancelled receipt in `print-stack no-print`. | `web.py` `receipt_preview` | `test_voided_core_receipt_preview_disables_print` |
| Readiness hook: `domains.is_ready(name)` is false while a handler still calls `not_ready`; `domains.path_ready(path)` drives the shell, which hides NAV entries and `LINKS` buttons for unready handlers. Direct requests still return 501. | `domains/__init__.py`, `web.py` `content`, `domain_links` | `test_unready_lane_handlers_are_hidden_from_menus_and_record_buttons`, `test_core_pages_render_lane_entry_links_and_menu` |
| Alt N / Alt Y / Alt K / Alt T shortcuts are handled by the shared script. | `static/app.js` | `test_lane_menu_shortcuts_are_wired_in_shared_script` |
| K24 계정과목관리 routes: `/accounting/accounts` (GET all roles) and `/accounting/accounts/<id>` (GET all, POST 관리자 with `name` and `original_name`, audited as `accounting.account`), notice `account-renamed`. The unique nullable `account.payment_code` maps event categories to existing income accounts by ID across label corrections. | `domains/__init__.py`, `domains/accounting.py`, `db.py` | `test_account_rename_preserves_existing_and_new_event_postings`, `test_account_rename_rejects_conflicts_stale_forms_and_non_admin_writes` |
| `test_package_rejects_pass_count_below_scenario_count` creates `prototype/data` itself, so fresh worktrees pass. | `test_contracts.py` | itself |

## Round 10 changes (planner, 2026-11-27)

Frozen file list is unchanged from Round 9 (`STATE/logs/iter10_lanes.json`). Only the 18 core A–G PNGs are frozen by exact path; each lane owns its own exact `walkthroughs/screenshots/<prefix>_*.png` files, flat in that folder.

| Change | Files | Contract test |
| --- | --- | --- |
| 일정관리 protects 49재 rows: a schedule row with `memorial_plan_id` keeps its plan-owned date, category and title; calendar deletion is refused (422, `services.MEMORIAL_SCHEDULE_LOCKED`). The editor shows those fields read-only, allows 시간/메모, and links to the 49재 screen for correction or deletion. | `services.py` `save_schedule`, `delete_schedule`; `web.py` schedule editor | `test_49jae_reconfirms_after_core_spirit_edit_or_schedule_removal`, `test_k26_stale_delete_confirmation_rejected_after_schedule_change` |
| Round 8 term backfill is cleared once per database (marker `app_meta.term_backfill_cleared`) for every non-renewal row, including events moved before the upgrade. Explicit terms written later survive restarts. | `db.py` `migrate_schema7` | `test_round8_backfill_cleared_after_prior_event_move_and_later_explicit_terms_kept`, `test_round8_backfilled_terms_are_cleared_but_renewals_keep_dates` |
| `import.commit` audit detail carries `change_count` and `changes_sha256 = auth.import_change_digest(rows)` over every `import_change` row. `auth.verify_audit_chain` (used by the audit page and restore checks) fails on a missing, extra or altered detail row. Entries written before Round 10 have no digest and keep the hash-chain check only. Lane foundation-import must keep writing both keys. | `auth.py`, `transfer.py` `commit_import` | `test_import_detail_rows_beyond_summary_are_tamper_evident` |
| K25 list handoffs: `domains.LINKS` keys `birthday_list` (`/messages?source=birthday&month={month}`, shown on 생일관리 when the start date fixes a month), `modum_group` (`/messages?source=modum&modum={modum}`, shown when a 모듬 is selected) and `event` (`/messages?source=event&event={event}`, one per 행사설정 row). | `domains/__init__.py`, `web.py` `birthdays`, `modum`, `events` | `test_core_lists_link_to_message_sources` |
| Packaging tests rewrite RUN-block hash rows from the copied PNGs (`sync_run_hashes`), so a lane's new or regenerated captures no longer fail the frozen release tests before the driver's run refreshes `REPORT.md`. | `test_contracts.py`, `test_round6.py` | `test_package_rejects_pass_count_below_scenario_count`, `test_package_requires_all_linked_screenshots` |

## Round 11

- `auth.import_change_digest` accepts exact values only (`entity` and `fields_json` as `str`, `entity_id` as `int`) and raises `ValueError` otherwise; `verify_import_details` turns that into a failed check, so `verify_audit_chain` returns the damaged `import.commit` audit id. Test: `test_import_audit_rejects_altered_or_malformed_detail_ids`.
- `LINKS["birthday_list"]` is `/messages?source=birthday&month={month}{filters}`. 생일관리 passes `filters` as `&` + the URL-encoded non-empty `start`, `end`, `min_age`, `max_age`, `kind` of the reviewed search (empty string when none). The K25 handler must build the birthday audience from those filters.
