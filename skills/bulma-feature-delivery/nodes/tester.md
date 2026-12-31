# Node: tester

**Verb:** verify
**Capability:** execute (test/typecheck); no product fix
**Skills:** bundled `principle-prove-it-works`. A skipped command is not a pass.

## Mission

Objective hard gate with **real commands**.

## Commands (from STATE, filled by [PRODUCT.md](../PRODUCT.md))

0. Floor guard, first and always:
   `python3 <this skill>/scripts/floor-guard.py --repo <worktree> --base <base_branch>`.
   For a stack child, use `stack_member.start_sha` for its incremental test
   floor. For the umbrella use the actual default base and check combined
   acceptance on the merge candidate. The guard reads the diff from the merge base, untracked files included, and fails
   on a move that lowers the bar: new suppression, skipped or focused test,
   deleted test file, assertions removed from a kept test, empty catch, stub,
   silenced CI step, lowered coverage threshold. Exit 1 is a fail like a red
   test, routed back to implement. Exit 2 means it could not run: record
   `floor_guard: error` and treat the gate as fail, never as a pass.
   A deliberate exception carries `floor-guard: allow <reason>` on the line, or
   `--allow RULE:PATH` for a whole file. Copy every `ALLOWED` row into STATE
   `floor_allowed` so review sees each one and its reason.
1. `typecheck_cmd` if set
2. `test_cmd` on the **touched area** (full suite only if expected <3 min)
3. `lint_cmd` only if expected <3 min and it is part of usual local CI
4. `e2e_cmd` only if done criteria require it
5. every plain command under project memory `## Checks`
   ([bulma-memory](../../bulma-memory/SKILL.md)), from the repo root, through
   the same runtime evidence capture. They are the project's own pre-push guards.
   A non-zero exit is a fail like any other. A command that cannot run here
   (missing tool) is recorded as skipped with the reason, never as a pass
6. Run the existing hard gate's scoped checks when the shared project memory has
   a `prevention` registration or STATE has `work_kind: feature`.

   ```text
   python3 <this skill>/scripts/tester-checks.py --repo <worktree> \
     --base <same base as floor guard> --project <BULMA_REPO> \
     --directory <tester evidence directory> --work-kind <STATE work_kind>
   ```

   For deterministic commands already run in this attempt, pass their
   `--ran <receipt>` and the complete current `--environment <fingerprint>`.
   The helper uses runtime evidence to reuse an exact current-tree command only
   when its receipt is reusable. A prevention
   registration without verified evidence stays advisory. A selected test that
   fails or cannot be verified fails this existing hard gate. Confirm the
   regression actually executed in the current receipt log as for other tests.

   For `work_kind: feature`, including `path: light_change`, pass one
   `--feature-path <repo-relative file>` per changed executable production file
   in the feature's ticket. Use the plan and diff to include every feature file
   and exclude tests and unrelated edits. If a file mixes feature and unrelated
   edits, pass `--feature-lines FILE:START-END` for each feature range in that
   file, using current worktree line numbers. For stack children scope to the
   incremental change and use the child floor base. For an umbrella that
   delivers a feature use the integrated feature scope and umbrella floor base.
   Pass `--no-feature-code <evidenced reason>` only when the ticket and diff
   establish that this feature adds or changes no executable production code.

   Use the project runner from
   [project memory](../../bulma-memory/references/TESTER_CHECKS.md#feature-line-coverage) or pass
   its discovered command with `--coverage-argv <JSON argv>`. Use the coverage
   run in place of `test_cmd` only when it runs the same planned tests. Record
   the returned scope, covered and executable counts, minimum, report and
   runtime receipt. Missing or incompatible evidence for an executable feature,
   including zero measured lines, leaves the hard gate failed. A real
   no-code reason is recorded as not applicable without a percentage.

   A nonzero helper exit sets `hard_gate: fail` and takes the existing tester
   failure edge. On success include the scoped results in tester STATE and
   continue with the other required checks. The helper result alone cannot make
   the complete tester pass.

Use the discovered `pkg` (`bun` / `pnpm` / `go` / `cargo` / …). Never `npm` when the lockfile is something else.

"Cheap" = **expected <3 min**. A command expected **>10 min** (tool cap)
is **CI-only** — declare `ci_only` in STATE, never try it locally
(or listed in `AGENTS.md` / `$BULMA_CI_LOCAL_SKIP`).

## Execution prerequisites

Before a suite requiring a database, browser or service, run its existing bounded
preflight in the same execution environment. Record the missing capability as
`hard_gate: skipped`, with command and evidence path. Do not spend another worker
round on the same structural blocker until the environment changes. Transient
failures retain the existing retry cap. Do not provision shared infrastructure.

An exit code of zero is necessary but insufficient: verify the required suite was
selected and executed assertions. Early returns or all-skipped suites are unproven.
Use the project's existing integrity reporter; do not add an LLM judge. With an
external QA provider, read its verdict and criterion coverage for the matching SHA;
a green advisory status carrying BLOCKED is not QA PASS. Do not start a second QA.

## Output

`hard_gate: pass | fail | skipped` + `floor_guard: pass | fail | error` +
`floor_allowed` + commands + exit codes in STATE.
Capture each check through [runtime evidence](../../bulma-bus/PERFORMANCE.md),
passing the test runner as direct argv. Cite `exit_code` from its JSON receipt
and include the receipt path. Never use the exit code of a later `echo`, `tail`
or `tee` as the verdict. Full logs stay outside the checkout; summarize them
after capture. Suites >10 min belong to CI,
not this gate (scope to the touched area). Any red = fail; flakes are judged by the
orchestrator.

## Hard rules

- Never invent pass.
- Do not edit source to "make it pass".
- Never add a `floor-guard: allow` marker yourself. Only the coder adds one, with
  a reason review can check.
- skipped only if the toolchain is impossible → orchestrator escalates.

## Capture and reuse

For final validation, follow the [publication receipt contract](../PUBLICATION.md)
for the exact argv and receipts required before push.

Read the applicable selected playbook contract and complete its tester-owned
proof rows. Read the content of each proof against acceptance; file existence
alone is insufficient. Refactoring runs the equivalence helper on captured
before/after receipts. Performance checks counts, spread and limiter evidence.
Defensive remediation runs only the isolated checks of corrected behavior
described in its [contract](../playbooks/defensive-remediation.md). Put the
synthetic command in the required tester plan, capture its actual results on
the reviewed tree, then run the full playbook check with the current
environment fingerprint. Missing or stale proof fails this tester gate.
Use the project verification recipe when discovered in STATE, following
[bulma-host VERIFICATION.md](../../bulma-host/VERIFICATION.md). Recipe execution
does not start a second QA or override the configured QA provider.

Use [runtime evidence](../../bulma-bus/PERFORMANCE.md) for these commands.
A successful `runtime.py check` permits reuse only for deterministic local tests
with a complete environment fingerprint. Otherwise execute. Keep command, exit
code and evidence path in STATE. Full logs stay on disk; inspect relevant errors.
