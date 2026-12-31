# Defensive remediation

Use this playbook only for a bounded defensive bug or regression when the
governing scope explicitly excludes pre-fix runtime reproduction and allows
isolated synthetic verification of the correction. Keep `path: debug_fix` and
`risk: elevated`. A security label, an unavailable environment, or a difficult
reproduction alone does not qualify. If the scope or source evidence is
insufficient, stop at the applicable gate. Do not run the original behavior,
prepare an exploit or probe, or use live systems, credentials or data.

At triage, select `scripts/playbook.py select --kind bug --playbook
defensive-remediation` (use `--kind regression` when applicable) and persist
the returned identity and checklist in STATE.

## Diagnose before editing

Inspect the pre-fix source and follow the affected caller to the intended
control. Identify the missing or incorrect behavior and the expected result
at an observable seam. Write `static-baseline` as a JSON file outside the
checkout, under the job's local evidence directory.

| Field | Content |
|---|---|
| `authorization` | Reference to the governing instruction that permits this bounded work |
| `scope` | Affected code and the authorized correction |
| `pre_fix_runtime_excluded_because` | Specific reason pre-fix runtime reproduction is outside scope |
| `revision` | Full pre-edit commit ID |
| `references` | Array of objects with repository-relative `path`, integer `start` and `end` lines, and a `finding` linking those lines to the mechanism |
| `seam` | Caller boundary used for corrected-behavior assertions |
| `expected_behavior` | Observable correction and normal behavior to preserve |

Mark the baseline row `pass` and run `scripts/playbook.py check --state <STATE>
--repo <worktree> --defensive-baseline` before dispatching the coder. The
helper checks the tracked tree at the cited revision and the cited line
ranges. Confirm the worktree has no pre-existing product edits, including
untracked files. A successful baseline-only check leaves `complete: false`.
Persist the returned `defensive_baseline_digest` in STATE frontmatter before
dispatch. Final validation requires the same baseline contents. Keep the
record and digest through retries. Do not recreate a missing
pre-edit record on resume or switch to this playbook to clear a failed gate.

## Verify the corrected tree

Write regression assertions for the documented seam before changing product
code. Run them only on the corrected code, using synthetic inputs in an
isolated local environment. Assert the corrected outcome and the normal
behavior identified in the baseline. Exercise the changed control itself.
Use the existing runner and capture its invocation with
[runtime evidence](../../bulma-bus/PERFORMANCE.md). Configure the runner to
emit named assertion results or observable values. Check that the intended
assertions executed. A compilation, suite summary alone, or skipped test
does not establish the outcome.

The coder returns the baseline and candidate proof pointers in TDD evidence.
The independent reviewer reads the cited source, patch, assertions and
candidate proof before passing. The tester independently verifies the
corrected seam on the reviewed tree and owns the final `corrected-behavior`
row. Its JSON evidence file contains:

| Field | Content |
|---|---|
| `isolation` | Local environment, synthetic fixtures, and how live dependencies were excluded |
| `receipt` | Absolute path to the runtime `result.json` outside the checkout |
| `observed` | Nonempty array of exact output lines tying the executed checks to the planned outcomes |

Run the full playbook check with a freshly computed `--environment
<fingerprint>` at tester, evidence and shipper. It requires the baseline,
the changed tree, and an intact successful receipt for the current tree and
environment. Review and tester must still confirm scope, isolation, and that
the observed results prove the expected behavior. The validator checks
evidence structure and provenance.

Publish a redacted source-baseline summary and the observed corrected results.
For a UI correction, use the safe isolated After artifact and explain the
absent runtime Before. Keep normal quality, independent review, tester,
applicable QA, and publication checks. The PR validation plan includes the
corrected-behavior command. Refresh corrected proof when the tree or
environment changes. Carry the same scope into retry and QA handoffs. If a
required check cannot run within scope, report the blocked gate.
