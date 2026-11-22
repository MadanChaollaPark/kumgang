# Round 3 PLAN — BUILDER work package (≈45–70 min)

Written 2026-11-22 09:50 KST by the orchestrator (re-checked 09:52 after the driver restart; cutoff 2026-11-24 03:50:17 KST, packaging mode from 02:50:17). Inputs: STATE/REVIEW.md (Round 2: FAIL, regressions found), driver gate (unit_api exit 0; walkthrough exit 1 at `get_by_label("성별", exact=True)`), PARITY_MATRIX.md (K01–K26: 21 IN-PROGRESS, 5 TODO, 0 VERIFIED), current map (same 26 IDs).

Goal for this round: turn the driver gate green (both suites exit 0), fix the reproduced data-integrity findings R1–R3, R5–R7, and add browser walkthroughs B–E so K04–K06, K15/K16, K19, K22/K23 and K12 get original screenshots.

## Ground rules
- Work only in /workspace/kumgang. Do not edit driver.py, LOOP_LOG.md, GOAL.md or STATE/ALL_DONE. No git commit/tag/push. No network except package installs. Fictional data only.
- Your sandbox cannot bind TCP or launch Chromium. The driver runs `bash walkthroughs/run.sh` after your build and that environment can (it reached two saves in Round 2). So every Playwright selector must be checked against the real rendered HTML with an in-process handler test (step A1c). Do not claim walkthroughs passed; report "written, selectors checked in-process, not run".
- Both reviewers (Kiro Opus 5.5, Codex Sol) and the driver rerun both suites; any failure makes the round FAIL.
- Keep `bash prototype/run_tests.sh` exit 0 after every step. Run it after each lettered step.
- Do NOT start sign-in/roles/audit (DoD 3) this round. A partial auth layer would break every HTTP test and walkthrough. It is the first item for Round 4.

## A. Regressions and reproduced defects (do first, in order)

### A1 · Label association for selects (R5; K04–K06; deliverable 3)
Cause: `field()` (prototype/kumgang/web.py:77) wraps the control inside `<label>`. For a `<select>` the accessible name becomes "성별 미지정", so `exact=True` never matches. Same for 복위.
- a. Give every control rendered by `field()` an explicit id and render `<label for="…">텍스트</label>` (or `aria-labelledby` to a span with an id) so the accessible name equals the label text exactly. Ids must be unique per page.
- b. Check every page the walkthroughs touch: /chukwon/new, member/new, spirit/new, /intake, /intake/N/pay, /ledger/new, /ledger/close, /receipts/new, /print.
- c. New test `prototype/tests/test_round3.py::test_form_controls_have_exact_label_association`. Render those pages via the existing `RoundTwoHTTP`/`WebFixture` in-process handler, parse with `html.parser`, and assert that each input/select/textarea (except hidden/submit) has an id referenced by exactly one `<label for>` whose stripped text equals the expected Korean label. Include 성별 and 복위.
- Acceptance: `bash prototype/run_tests.sh` exit 0, with the new test listed in the output.

### A2 · Checkbox defaults (R1; K04, K12, K19, K25)
`attributes()` (web.py:56) emits `checked="0"`. Make `check()` pass `bool(checked)` and make `attributes()` treat `False`/`0`/`None` as absent for boolean attributes (`checked`, `selected`, `required`, `disabled`, `autofocus`).
- Tests: `test_new_household_checkboxes_default_unchecked` (GET /chukwon/new has no `checked` on addr_unknown and sms_ok); `test_household_saved_without_consent_is_not_sms_eligible` (POST the rendered defaults with a fictional mobile → stored flags 0 and the household absent from the SMS eligible list and outbox); `test_explicit_consent_and_edit_toggle` (opt in → 1 and eligible; edit and uncheck → 0).
- Acceptance: tests pass. A known address stays available to label and receipt defaults.

### A3 · Receipt eligibility and donor check (R2; K15, K19, K20)
- Add `account.receipt_eligible INTEGER NOT NULL DEFAULT 0` as an additive migration in db.py. Seed or migrate it to 1 for 보시금 › 시주금/불전금 and 행사 동참금 › 불사. Tag this in the README and WORKFLOW_GUIDE as **Inferred**, needing confirmation of the legal donation types with the temple and 투투컴퓨터.
- Use one shared predicate in `eligible_donations()` and `issue_receipt()` (services.py:~819/848): income, not deleted, eligible account, same household and year, not already on an active receipt.
- Donor check: if any selected row has a `payer_name` that is not blank and differs from the donor name, reject with a Korean RuleError naming the rows. Accept only when the form also posts `donor_confirmed=1`, and show a review checkbox "납부자와 기부자가 다름을 확인했습니다" on /receipts/new in that case.
- Tests: event-fee row (기도 30,000원) is absent from the list and rejected on a direct POST; mismatched payer is rejected without confirmation and accepted with it; valid issue → void with reason → reissue still works.

### A4 · Keep closed ledger attribution (R3; K04, K07, K22–K24)
In `delete_household()` (services.py:188), raise a RuleError ("수입·지출 또는 납부 기록이 있는 축원은 삭제할 수 없습니다. 보관 처리를 사용해 주세요.") when any ledger or payment row references the household. Add a minimal "보관" (archive) flag only if it fits in 10 minutes; otherwise block deletion only.
- Test: close a date with a linked 시주 row, attempt the delete → error shown, HTTP 200 form with a Korean message (not 303), row keeps household_id and status 결산, and /chukwon/N/history still lists it.

### A5 · Keep 복위 in memorial outputs (R6; K05, K06, K08)
- `print/spirit-chukwon` must print each 영가's selected 복위 (fallback to the head only when 복위 is unset), consistent with 위패.
- `delete_member()` (services.py:248): if the member is a 복위 for any 영가, refuse with a Korean message asking the operator to reassign 복위 first.
- Tests: a non-head sponsor appears on both 위패 and 영가축원문; deleting that member is refused and both outputs are unchanged; after reassignment, deletion succeeds.

### A6 · Sanitized request log (R7; DoD 5)
Override `Handler.log_request`/`log_message` to log method, path without the query string, and status. Never log the query or the body.
- Test: capture stderr while GET `/chukwon?q=가상검색이름&phone=010-0000-1234` runs through the handler; assert neither value appears and the path `/chukwon` does.

## B. Walkthroughs A–E (deliverable 3; K04–K06, K15/K16, K22/K23, K19, K12)
Restructure walkthroughs/run_walkthroughs.py. Each scenario gets its own fresh `local_app()` and page, and runs even if an earlier one fails. Log one line per scenario: `통과 | X | files` or `실패 | X | error`. Exit 0 only if all pass. Exit 77 only if the server or Chromium is unavailable. Any failure exits 1. Use exact labels from A1, ids and roles only. No `wait_for_timeout`. Set `page.set_default_timeout(10000)`.
- **A (fix):** existing flow plus: the 주소불명 and 문자 수신 동의 checkboxes are unchecked on load; the 영가 is saved with 성별=여 and 복위=가상별가람; `#spirits` shows the 복위. Screenshots: `a_household.png`, `a_family.png`, `a_spirit.png`.
- **B 인등 접수:** /intake → choose a seeded household and 대웅전 인등 (100,000원). Pick a free 등 위치, pay 30,000원 → registration shows 미수 70,000원 (`b_intake.png`). Then add a later payment of 70,000원 from the registration page → 미수 0, and /ledger for today lists both payments (`b_paid.png`).
- **C 일일 결산:** /ledger/new: add one fictional income (시주금 50,000원) and one expense (사무용품비 12,000원). Check that /ledger totals for today include both. Close the date via /ledger/close (confirm step) → rows show 결산, and editing a closed row is refused with a Korean message (`c_ledger.png`, `c_closed.png`).
- **D 기부금영수증:** for a seeded household with a 시주금 row: /receipts/new, select the eligible row (assert no 기도/인등 fee rows listed), issue, open the preview, then assert 직인 placeholder, the Korean amount and the masked donor ID. Check the issued row appears in /receipts history (`d_receipt_preview.png`, `d_receipt_history.png`).
- **E 전체신도 인쇄:** /print → 전체 target, 축원문 form → preview shows ≥2 households with head and family names. Return to the hub and assert the target/form are preserved (`e_print_hub.png`, `e_chukwon_preview.png`).
- Seed the fixtures through the UI or the documented `--reset` seed. Do not insert directly into the DB.
- Selector check (required, since you cannot run Chrome): add `test_walkthrough_labels_exist_in_rendered_pages` to test_round3.py. It imports a list of `(path, label)` pairs from a small constant in run_walkthroughs.py (e.g. `REQUIRED_LABELS`) and asserts each label resolves exactly through A1's association on the in-process page.
- Write `walkthroughs/REPORT.md`: scenario → steps → assertions → screenshots → covered K IDs, plus a "last run" line that the driver run will confirm. Mark it "not run by builder".
- Acceptance: `python3 -m py_compile walkthroughs/run_walkthroughs.py` and `bash -n walkthroughs/run.sh` exit 0. `bash walkthroughs/run.sh` in the sandbox exits 77 with a SKIP line, never 1 from your side. The driver run must exit 0 and produce the 11 PNGs above.

## C. Bookkeeping (10 min, last)
- Update PARITY_MATRIX.md rows K04, K05, K06, K12, K15, K16, K19, K22, K23: add the new test names and the screenshot paths the driver will produce. Keep status IN-PROGRESS; the reviewer upgrades rows after seeing screenshots. Keep all other open items.
- Update prototype/README.md: receipt-eligible accounts (Inferred), the 복위 deletion rule, household deletion blocked by financial records, log policy.
- Write STATE/BUILD_REPORT.md: each step with the exact command, exit code and test counts. List what was not run.

## Stretch (only if A–C are done with ≥15 min left; low risk, docs only)
- docs/MIGRATION_NOTE.md (deliverable 4): observed field list from the WORKFLOW_GUIDE data-model section, mapped to prototype tables. Cover the historical DBF/report filename candidates in work/archive_txt/BINARIES.md (candidates only). State that no authorized 3.0 export or schema was available, and include the 2004 report that a backup alone was insufficient (map K01).
- docs/QUESTIONS_FOR_TEMPLE_ADMIN.md (deliverable 5): questions grouped by K-ID from every "Needs confirmation" item in the matrix and guide (receipt-eligible types, legal form, 복위 grouping, renumbering, 49재 rules, lunar/age rules, reconciliation).

## Acceptance commands (run from /workspace/kumgang; record exit codes)
```bash
bash prototype/run_tests.sh; echo EXIT=$?                       # must be 0; test_round3 tests listed
python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py walkthroughs/run_walkthroughs.py; echo EXIT=$?
node --check prototype/kumgang/static/app.js; bash -n walkthroughs/run.sh; git diff --check; echo EXIT=$?
bash walkthroughs/run.sh; echo EXIT=$?                          # sandbox: 77 SKIP expected; driver: must be 0
grep -rn "checked=\"0\"" prototype/kumgang && echo BAD || echo OK
```

## Evidence to capture (driver run)
walkthroughs/screenshots/{a_household,a_family,a_spirit,b_intake,b_paid,c_ledger,c_closed,d_receipt_preview,d_receipt_history,e_print_hub,e_chukwon_preview}.png, plus walkthroughs/output.log and walkthroughs/REPORT.md.

## Next (Round 4+, keep in checklist)
DoD 3 auth: pbkdf2/scrypt salted hashes, HttpOnly SameSite=Strict session, 관리자/종무원/조회 roles enforced server-side, append-only audit table, denied direct-request tests, walkthrough login step. DoD 4: backup/restore and CSV/XLSX import/export with dry run and rollback. DoD 7: 10k-member benchmark. K11, K17, K18, K21, K26. Guides, ZIP and clean-install check in packaging mode (from 2026-11-24 02:50:17 KST; next-round cutoff 2026-11-24 03:50:17 KST).

Reviewers are Kiro Opus 5.5 and Codex Sol, both at high reasoning effort, by owner decision 2026-11-21; do not revert
