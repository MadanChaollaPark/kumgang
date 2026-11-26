# iter09 round diff

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer round grade: FAIL. Driver round grade: FAIL (review findings or invalid output).

Row gate: kept none; withheld K26

Completion audit: Due at the next scheduled dual audit.

Initial run: unit_api exit=1 (/workspace/kumgang/STATE/logs/iter09_pre_review_unit_api_tests.txt); walkthrough exit=0 (/workspace/kumgang/STATE/logs/iter09_pre_review_walkthrough_tests.txt). Rerun after fix (completed): unit_api exit=0 (/workspace/kumgang/STATE/logs/iter09_post_fix_unit_api_tests.txt); walkthrough exit=0 (/workspace/kumgang/STATE/logs/iter09_post_fix_walkthrough_tests.txt)

## Codex Sol (round FAIL)

ROW K26: FAIL

## Verification

| Driver command | Initial exit | Final exit |
|---|---:|---:|
| `nice -n 5 bash prototype/run_tests.sh` | 1 | 0 |
| `bash walkthroughs/run.sh` | 0 | 0 |

The final runs passed 251 unit/API tests, four research evidence checks, and all 13 browser scenarios. Browser scenario F and the direct-request tests passed for sign-in, role enforcement, session invalidation, and audit. Scenario discovery matched the 13 reported runs. The shared migration and import audit findings below keep the foundation open.

The named K26 scenario, `memorial_plan_lifecycle`, passed. Its original fictional-data screenshot matches the report hash and shows 가상달빛솔, the corrected death date `2028-02-23`, and all seven ceremony dates through `2028-04-11`. The shared calendar regression prevents K26 verification. [K26 screenshot](walkthroughs/screenshots/k26_plan_print.png) · [Driver browser log](STATE/logs/iter09_post_fix_walkthrough_tests.txt)

Three read-only reviewer probes using `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=prototype python3 -B -` with fictional in-memory SQLite databases each exited 0 and confirmed the first three findings below. All 12 retained lesson hashes matched with `sha256sum -c SHA256SUMS`.

## Must-fix

- **Protect linked 49재 entries in 일정관리.** The normal calendar editor omits the saved `49재` category. Saving only a memo silently changed the category to `예불` and made the schedule print page return 422. Calendar deletion also left a saved plan with six ceremonies. Route date, category, and deletion changes through the plan and preserve its category when editing permitted fields. [Calendar editor](prototype/kumgang/web.py#L1210) · [Plan validation](prototype/kumgang/domains/jae49.py#L35)
- **Repair Round 8 registration terms after prior event edits.** The startup cleanup clears copied dates only if they still match the event. A fictional event moved from February to March before the upgrade kept its older registration in February, excluding it from the March expiry report. Cover that upgrade ordering and preserve explicit renewal dates. [Migration](prototype/kumgang/db.py#L518)
- **Protect the full import audit detail.** A 600-change import recorded all detail rows, but deleting a row beyond the 500-entry summary left audit verification successful. Bind the full detail set to the protected audit entry and verify its integrity during audit and restore checks. [Import commit](prototype/kumgang/transfer.py#L830) · [Audit verification](prototype/kumgang/auth.py#L280)
- **Close the outstanding round acceptance items.** K11 and K17 remain placeholders. K18 lacks the saved-list capture, K21 lacks the voided-preview capture, K24 account maintenance remains a placeholder, and K25 still lacks the operational-list handoffs. The required CSV/XLSX round trip for linked rite leap months and registration status was exercised through SQLite backup and restore. [Round plan](STATE/PLAN.md) · [Build report](STATE/BUILD_REPORT.md)
