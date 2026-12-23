# `/bulma-code-review`

Review **engine**. One GitHub artifact per PR: `APPROVE`,
`REQUEST_CHANGES`, or `DEFER`. Called by [`/bulma-reviewer`](bulma-reviewer.md)
or run alone.

Verdicts show `Model` only when runtime/system evidence identifies the executing
reviewer. Unknown or ambiguous identities are omitted. Reasoning effort stays
internal. PR descriptions attribute known contributors by role, including code
review; when no model is known, the entire `Agent run` section is omitted.

Skill: [`../../skills/bulma-code-review`](../../skills/bulma-code-review).

## When

- `/bulma-code-review https://github.com/org/repo/pull/99`
- `/bulma-code-review 99 100` (two PRs → one worker each)
- `/bulma-code-review` on the current branch
- Flags: `--deep` `--light` `--dry-run` `--force`

## Invariants

1. One PR on the main thread (plus at most one high-risk critic spawn,
   which does not post). Two or more PRs → one fresh worker per PR.
   Orchestrator does **not** read diffs itself.
2. Exactly one artifact per PR. Never a review **and** an issue comment.
3. Never APPROVE while required CI is failed, pending, unknown, or unverified.
4. No finding without a concrete trigger. Drop in silence.
5. Spec checklist (`AC.md`) is written before product-file Reads.
   Tests are read before correctness. Findings are bound to the patch
   and carry an `axis`. High-risk PRs get one critic spawn (three
   lenses, no vote) before the verdict; that spawn does not post.
   The GitHub body includes Acceptance coverage.
6. Nits never block. Max 5, collapsed. Most stay silent.
7. Read reviews, unresolved threads and comments, including AI QA, before
   pass selection and publication. An open change request still gets a code
   review. Defer a clean review for an active change request or an applicable
   Major-or-higher finding or evidence-backed approval blocker. Medium and Low findings
   and optional suggestions can be linked as context. A current-head approval
   covers the reviewer's own threads. Leave other reviewers' threads and
   reviews untouched.
8. Approve only the exact reviewed head with CI execution proved on that SHA.
   Review new commits before approving. Missing/skipped tests are not green.
   If CI cannot be read, review the diff and note `not verified (tooling)`.
9. Inspect callers and neighboring tests one hop outside the diff; compare API
   mocks with provider/client response shapes. Own Critical/High blocks approval.
10. Workflows, Terraform, auth, billing/seats and secrets are listed in the
    private job report. That list does not defer or block approval, and it is
    not written on the PR, including on light and promoted passes.

Pending required CI allows code review first, then retains completed analysis
locally during `wait_ci`. No PR artifact is posted while pending. Live gates
run again before publication; changed inputs invalidate the retained analysis.
Draft / conflict / CI-red: DEFER with `pass=none` (no code was read).
The draft gate is unchanged. CI that cannot be read (Actions and
`statusCheckRollup.state` both fail, including HTTP 403) is `unverified`:
the review continues and the artifact says so. It does not defer on its own.

## Pass

| Last artifact on this SHA | Pass |
|---|---|
| none | deep |
| verified verdict under the current policy on this SHA, with unchanged evidence and gates | skip |
| new commits after a deep/light | light (incremental + carry-forward) |
| prior DEFER `pass=none`, gate gone | deep |

## Verdicts

| Findings | Verdict |
|---|---|
| ≥1 blocker or major with demonstrated impact | `REQUEST_CHANGES` |
| At most Medium/Low findings, full coverage, review publication gates pass | `APPROVE` with findings and any outstanding merge or rollout requirements |
| clean, another reviewer's active change request or blocking concern | `DEFER` |
| clean, another reviewer's change request was dismissed | `APPROVE` (dismissed is closed) |
| CI red/pending/unreadable, draft, merge conflict | `DEFER` |
| incomplete coverage, critic failed, head moved | nothing posted; reported in chat |

There is no `COMMENT` verdict ("Reviewed, no blockers").
Report missing required pre-merge acceptance evidence with the verdict and
state what must happen before merge. Post-deploy validation remains required
at deployment. Code approval leaves QA, acceptance, human approvals and merge
rules in force.

## Never

- Merge.
- Invent a finding.
- APPROVE a draft, a conflict, or red CI.
- Two artifacts on the same PR in one run.

## Related

[`/bulma-reviewer`](bulma-reviewer.md) · [`/bulma-lstm`](bulma-lstm.md)
