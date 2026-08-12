# Full code review

Review date: 2026-08-11

The initial worktree was captured in commit `0c93775` before repairs. Four parallel audits covered Flask routes, SQLite/scheduling, browser UI, and source/content tooling. Every confirmed implementation defect below was repaired and regression-tested.

## Confirmed findings and disposition

| Area | Finding | Disposition |
| --- | --- | --- |
| Flask state | Answer/session writes were vulnerable to concurrent starts, answers, next actions, and exam submission races. | State-changing writes now use serialized immediate transactions, and attempt ordinals use the same count-based source used by eligibility. |
| Flask state | Missing or falsey `session_id` values could fall back to the latest active session on mutation routes. | Mutation routes require a positive explicit ID; latest-session lookup remains GET-only navigation behavior. |
| Flask security | POST routes had no CSRF protection. | All POST forms carry a session-bound token and every POST validates it. |
| Flask input | Invalid or blank study length and malformed test dates caused 500 responses. | Settings input is validated and rejected with a flash/redirect. |
| Flask input | Progress uploads were unbounded and malformed database errors could escape as 500s. | Requests are capped at 1 MiB and import failures are converted to a rejected-import response. |
| Metrics | Exam elapsed time was stored as if it were each question’s response time. | Exam `response_ms` is now explicitly unknown because exam items do not record per-question display time. |
| Persistence | Import validation accepted incomplete rows, bad types, bad timestamps, invalid references, and invalid choice order. | Required columns, types, ranges, timestamps, relationships, IDs, and JSON choice order are validated before writes. Scheduler stages are bounded to the configured interval range. |
| Persistence | Imports merged destination-only settings and exports could read a mixed database state. | Imports fully replace settings; exports read from one snapshot transaction. |
| Persistence | Sparse imported attempt sequences could postpone retries indefinitely. | Imported ordinals are normalized and scheduler thresholds are count-based. |
| Browser | Disabling all answer buttons before form serialization removed the clicked `choice_id`. | The clicked submitter value is preserved in a hidden control before disabling buttons. |
| Browser | Enter could not advance study feedback because the handler returned when no answer form existed. | Feedback navigation is handled before answer-form lookup. |
| Accessibility/UI | Muted and keyboard-hint text failed WCAG AA contrast; the decorative YIELD label rotated with its sign. | Colors were darkened and the label is counter-rotated in its own element. |
| Source pipeline | Rendered image paths recorded by extraction did not match the files produced by `pdftoppm`. | Extraction uses `-singlefile`, checks the output exists, and regenerates the checked-in artifacts. |
| Source pipeline | Keyword-only visual detection missed image-heavy pages. | PDF image metadata is combined with text detection, including pages 54, 56, and 99. |
| Provenance | Content validation trusted stale PDF hash, size, page count, extraction count, and render paths. | Validation recomputes and checks all of those values. |
| Provenance | Arbitrary source overrides could retain false 2026 metadata; source rebuilds could destroy the current artifact set on failure. | Custom sources require explicit metadata, and download/extraction promotion is staged with rollback. |
| Content review | The deterministic review pass claimed semantic-review checks and could replace the live bank with a partial result. | Metadata now states that semantic correctness is not claimed; failures are quarantined and preserve the live bank. |
| Source tooling | Printed-page extraction missed normal `N Driver’s Guide` footers; the import CLI emitted tracebacks for expected user errors. | Footer parsing and concise CLI error handling were added. |

## Residual boundary

The content pipeline now honestly records deterministic provenance and structure checks. Those checks do not prove that a rewritten scenario has only one defensible answer; a human or independent semantic reviewer is still required for future content changes. The application remains intentionally single-user and trusted-LAN with no account authentication, as documented in the README.

## Validation

- Full Python test suite: 55 passed.
- Content audit: 118 concepts, 122 variants, 488 choices; source integrity and rendered-path checks pass.
- JavaScript syntax and frontend regression checks pass.
- Worktree must be clean after this report is committed.
