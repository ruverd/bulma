# Node: ci_watch

**Verb:** verify-remote
**When:** after learn on every run, including no comments, skip-only and rebase-only.

CI monitoring and repair need no separate request or `--force`. Never report
`done`, return a successful `LSTM_RESULT`, or release the job while CI is pending,
red or unknown. Review replies may be complete while CI remains open.

1. Fetch the live PR state and full head SHA. Closed/merged means stop monitoring
   and report that state, not a fabricated green result. An external head change
   or new in-scope comments returns to verify and invalidates stale proof/QA.
2. Read all PR checks, not only required checks or a selected workflow:
   ```bash
   gh pr view "$PR" --repo "$REPO" --json state,headRefOid,statusCheckRollup
   gh pr checks "$PR" --repo "$REPO" --json name,bucket,state,workflow,link
   ```
   Bind results to `ci_sha`; persist check names, states and URLs in `ci_checks`.
   Read legacy status contexts from the rollup too. Re-fetch head after querying;
   drift invalidates the snapshot. Old-head successes never count.
3. Failure, error, timeout, action-required or current-run cancellation →
   `ci=red`, save run/job links and logs, then **ci_fix**. A newer run supersedes
   a cancelled older attempt; pending replacement remains pending. Inspect CI
   even when no reviewer mentioned it. Optional failing checks also need repair.
4. Queued/in-progress/expected checks → `ci=pending`, `status=ci_watching`.
   Missing checks, API errors or an empty list are `unknown`, never green.
   Reconcile expected workflows and branch rules before accepting an incomplete
   check set. Workflow disabled, permissions or unavailable secrets → explicit
   blocker with evidence; never weaken checks to finish.
5. Persist STATE and schedule one host wake per PR, about five minutes apart,
   via [bulma-host](../../bulma-host/SKILL.md#schedule_wake). Store `loop_id`.
   A depth-1 worker hands its pending state to the coordinator to arrange the
   wake. Without a scheduler, poll with short tool calls and interruptible waits
   while active. If the host cannot keep running, save a resumable handoff and
   report that limitation; never claim background monitoring was installed.
   A tool/watch timeout is not a failed check. Resume by querying fresh state.
6. Green requires every current-head check/status to have succeeded, or a
   neutral/skipped result explicitly accepted by the repository. Pending,
   failed, missing expected checks and unknown states prevent green. Verify the
   live head once more, set `ci=green`, cancel the wake, then **report**.

Before each next fix, persist logs, counters and continuation. Context exhaustion
requires a handoff, not a completion. Track each PR separately in multi-PR work;
one green parent or sibling does not clear another PR's CI.
