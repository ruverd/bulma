---
name: bulma-reviewer
category: graph
description: >
  Graph: review a PR/branch via bulma-code-review, classify CI/test
  failures, optionally bus a REVIEW_RESULT. Use when /reviewer,
  /bulma-reviewer, $bulma-reviewer, or a REVIEW_REQUEST envelope
  arrives.
argument-hint: "<PR url | owner/repo#N | branch>"
---

# Bulma Reviewer (graph)

Orchestrator. Never merge. Chat: `bulma-memory`. Apply Kevin for human-facing communication.

**REQUIRED:** [GRAPH.md](GRAPH.md) · [STATE.schema.md](STATE.schema.md) ·
bus PROTOCOL.md · skill `bulma-code-review` · `bulma-memory` ·
[DISK.md](../bulma-bus/DISK.md) (`.bulma-*` is **global**, never git root)

Init `.bulma-reviewer/STATE.md`. Walk GRAPH (**admit** first).
`code_review` is the engine: spec-first, patch bind, high-risk critic.
Its [preflight](../bulma-code-review/references/PREFLIGHT.md) reads all review
context before pass selection and again before publication, pins the reviewed
head, and verifies CI execution. A sensitive-path list stays in the private
job report and does not defer. An active change request or a blocking
concern from preflight still gets a code review, then a DEFER `review_pending`
when the diff is clean. Use relevant Low findings, nits and suggestions as
context. A current-head approval covers the reviewer's own threads. Never
dismiss another review or resolve another reviewer's threads. Every review POST runs behind the engine's `scripts/gate.py`;
an APPROVE it rejects is never sent. The engine dismisses its own approval
only when a new head gets REQUEST_CHANGES for a code defect. Verdicts are
APPROVE, REQUEST_CHANGES or DEFER; never a COMMENT review, even when another
bot approved. CI that cannot be read is a DEFER `ci_unknown` (CI cell
`not verified (tooling)`) unless the diff has a defect.
Review preserves the user's checkout. Local checks use isolated checkouts;
regression claims distinguish source inspection from executed tests. Changes
that depend on another deployment include counterpart and rollout checks via
the engine's [evidence rules](../bulma-code-review/references/EVIDENCE.md).
Verdict bodies include `Model` only for known runtime/system reviewer identities.
Omit unknown or ambiguous attribution and never publish reasoning effort.
Second review while main is busy → worktree + `general-purpose`
worker per PR. Pending required CI waits silently before diff collection via
`wait_ci`. The engine rechecks the live PR every five minutes and resumes on
admission. CI is collected from GitHub Actions
(`gh run list -R <repo> --commit <head>` and `gh run view <id> -R <repo> --json jobs`,
plus `--log-failed` on a failed run) and cross-checked with
`statusCheckRollup { state }` on the head commit. Never use `gh pr checks`
or the check-runs / check-suites REST endpoints. If the Actions list and the
rollup query both fail, including HTTP 403, continue the review and mark CI
`unverified`.
Do not defer solely because CI could not be read. Draft / conflict / CI-red DEFER is
expected. By default the engine defers drafts before inspection. A human can
invoke `$bulma-reviewer --draft <PR>` to opt into draft inspection. Carry that
flag through worker dispatch and CI wakes. The engine still runs the regular
CI and publication gates.
Cursor and Claude invoke `/bulma-reviewer`. Codex invokes `$bulma-reviewer`.
Worktree and branch rules: [JOBS.md](../bulma-bus/JOBS.md) §Worktree.
After posting the verdict, remove this job's clean review-only checkout via
[JOBS.md review cleanup](../bulma-bus/JOBS.md#review-cleanup). Pending CI or
failed publication keeps it for resume.

Does not spawn developer/qa unless the user asks after the report —
then write `REVIEW_REQUEST` is inbound only; outbound fix = tell the
user or write `PR_BUG_FIX` only if authorized **and** the issue is the PR.

Not the fd node `bulma-fd-reviewer`.

Verified external concerns feed [FEEDBACK.md](../bulma-bus/FEEDBACK.md):
attribute actual stage gaps, save scoped prevention, and draft only actionable
improvement tasks. A request for changes or LSTM invocation alone proves no
miss. Issue publication requires authorized policy and an exact destination.

Only a proven Blocker/Major authorizes REQUEST_CHANGES. Report Medium/Low
findings with APPROVE when the code review is complete and its publication
gates pass. Record missing manual acceptance, QA or human sign-off as merge or
rollout guidance at the required stage. Apply engine verdict §6 before
classifying a question as blocking review context.
