# iter10 round diff

## Verdict: FAIL

## Tests: PASS

## Regressions: FOUND

Reviewer round grade: FAIL. Driver round grade: FAIL (review findings or invalid output).

Row gate: kept none; withheld none

Completion audit: Due at the next scheduled dual audit.

unit_api exit=0 (/workspace/kumgang/STATE/logs/iter10_pre_review_unit_api_tests.txt); walkthrough exit=0 (/workspace/kumgang/STATE/logs/iter10_pre_review_walkthrough_tests.txt)

## Codex Sol (round FAIL)

ROWS: NONE

## Verification

- Driver `nice -n 5 bash prototype/run_tests.sh` exited 0 with 268 unit/API tests passing. Driver `bash walkthroughs/run.sh` exited 0 with all 13 browser scenarios passing. Browser scenario F and the direct-request tests covered sign-in, role enforcement, session invalidation, and audit. [Unit/API log](STATE/logs/iter10_pre_review_unit_api_tests.txt) · [Browser log](STATE/logs/iter10_pre_review_walkthrough_tests.txt)
- Read-only probes using `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=prototype python3 -B -` confirmed the findings below and matched all 30 PNGs to the discovered scenarios and report hashes. The first probe exited 1 on a fixture collision. The corrected probe and the separate K18 probe exited 0.
- The standalone evidence checker exited 1 because the review snapshot lacked the full frame set. All four evidence checks passed when rerun against the snapshot docs and the supplied read-only research. `sha256sum -c SHA256SUMS` verified all 12 retained lesson frames. [Walkthrough report](walkthroughs/REPORT.md) · [Lesson checksums](/workspace/vendor-hunt/next-run/reference/kumgang-lessons/SHA256SUMS)

## Must-fix

- Complete linked-rite import and reconciliation. Both CSV and XLSX exports contained a fictional leap-month rite linked to a cancelled registration. Dry run omitted the linked row, and commit reported success while saving neither record. Include linked records in the signed review, commit, reconciliation, and audit. Verify both formats against a fresh database and capture `foundation_roundtrip.png`. [Import planning](prototype/kumgang/transfer.py#L638) · [Import commit](prototype/kumgang/transfer.py#L986)
- Verify exact import audit values. The digest accepted a stored entity ID changed from `1` to `1.5`, and a nonnumeric ID raised `ValueError` instead of identifying the damaged audit entry. Reject malformed IDs and test altered as well as deleted detail rows through a real import. [Audit verification](prototype/kumgang/auth.py#L280)
- Preserve the reviewed K25 birthday audience. A May 1–7 solar search filtered to 신도 opened a composer that also preselected a consenting 비신도 with a lunar May 25 birthday. Carry the originating filters and selection into the signed recipient review. [Birthday list](prototype/kumgang/web.py#L1030) · [Audience selection](prototype/kumgang/domains/messaging.py#L96)
- Preserve custom K18 inscriptions during patron correction. Changing the linked family member silently replaced the explicitly submitted custom inscription with generated text. Apply the default when the inscription is blank or was generated previously, and cover patron reassignment with a custom inscription. [Rite editor](prototype/kumgang/domains/rites.py#L90)
- Finish K11, K17, and K24 account maintenance. Their required handlers remain placeholders, and the named close-out tests and outcome captures are missing from the final run. [Round plan](STATE/PLAN.md) · [K11 handlers](prototype/kumgang/domains/sinsu.py) · [K17 handlers](prototype/kumgang/domains/term.py) · [K24 handlers](prototype/kumgang/domains/accounting.py#L453)
