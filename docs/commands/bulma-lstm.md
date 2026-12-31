# `/bulma-lstm`

Alias: **`/lstm`**. The name is short for "looks shit to me", a joke on
LGTM. Graph engineer on the **author** side of a review: use it when a
reviewer left comments on your pull request.

Ingest a PR / review / comment URL. Patch should-fix on the **same
branch**. Rebase conflicts. 👍 + Kevin-composed reply on every comment,
resolve fixed threads, dismiss fully addressed change requests with proof, and
request re-review after code changes unless the reviewer or PR is approved.
On Codex, invoke `$bulma-lstm` or select it through `/skills`.

Every invocation also repairs failed CI and monitors all checks until green on
the current head. No separate CI request or new review comment is needed.
Pending checks keep the run open through persisted waits/resumes. Each stacked
PR has its own head/check gate. External blockers or five exhausted repair
attempts produce an explicit escalation, never a successful completion.
`--force` is accepted for compatibility and cannot bypass the CI gate.

Human sign-off or visual-proof requests trigger `bulma-qa` through the bus,
even without a code fix. QA walks every requested behavior, attaches UI clips
and stills or endpoint HTTP stills, and maps evidence to each request. It can
prepare isolated local database fixtures and QA auth users, including identity-provider
roles, grants and claims when needed. Setup is reversible and preserves the
authorization checks being tested. Missing proof keeps sign-off pending.
Automated QA supplies evidence; the human still decides approval.

Never opens a new PR. Draft stays draft.

Skill: [`../../skills/bulma-lstm`](../../skills/bulma-lstm).

## When

- `/lstm https://github.com/org/repo/pull/99`
- `/lstm <review or comment URL>`
- `/lstm resume`
- Envelope: `LSTM_REQUEST`
- GitHub `CHANGES_REQUESTED` on a PR you own

## Graph

```
URL | resume | LSTM_REQUEST
  → admit
  → resolve comments
  → rebase if DIRTY / CONFLICTING
  → verify (claim_true + fix_ok_here, bind HEAD)
  → group verified comments by root cause → patch groups (TDD)
  → prove (spec + quality + tester)
  → bulma-qa when human sign-off or visual proof was requested
  → 👍 + Kevin-composed reply on every comment
  → COMMENT summary → resolve fixed threads → dismiss proved change requests
  → re-request after changes if not approved
  → learn → ci_watch → all checks green at current head → report
      pending → wait/resume; failed → ci_fix → prove → QA/reply/learn → ci_watch
```

## What the main thread does

1. Resolve the PR and the comment ids.
2. Always rebase if GitHub says dirty/conflicting.
3. Verify each thread on HEAD: `claim_true`, `fix_ok_here`, then
   fix / skip / unclear. Skip cites a path or test.
4. Complicated should-fix → grill first. Else `bulma-fd-coder` (TDD).
5. **prove**: fd reviewer (`spec_verdict` = this comment,
   `quality_verdict` = TDD/DS) + tester. Fail → patch, do not dismiss.
6. 👍 + Kevin-composed reply on **every** comment (fix and skip). Then
   post a summary, resolve fixed threads and dismiss fully addressed
   `CHANGES_REQUESTED` with proof. Re-request only after code changes when the
   reviewer and PR are not approved. Pending requests are not repeated.
7. Always inspect CI, including runs with no new comments. Diagnose failed
   jobs, send the smallest verified fix through coder and prove, then re-check.
   Do not finish while any check is pending, failed or unknown.

The graph engineer does not type the patch. The coder worker does.

Uses bundled `receiving-code-review` and `kevin` (`skills/receiving-code-review/`, `skills/kevin/`).

## Never

- New PR.
- Merge.
- Spawn `/bulma-developer` or `/bulma-reviewer`.
- Skip rebase when the branch is conflicting.
- Leave a comment without 👍 + reply.
- POST a GitHub reply that skipped `kevin`.
- Dismiss an approval or unresolved feedback.
- Re-request an approved reviewer or send requests without code changes.
- Reply on a should-fix run before **prove** passed.
- Declare completion with CI red, pending, missing or unknown.

## Related

[`/bulma-reviewer`](bulma-reviewer.md) · [`/bulma-developer`](bulma-developer.md)
