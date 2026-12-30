# wait_ci — pending CI loop

Pending required checks wait before diff collection or inspection. Use
`schedule_wake` ([bulma-host](../bulma-host/SKILL.md)). Do not block the turn
watching CI. Refresh the pinned PR and its per-check requirements on each wake.

## Required checks

`gate.py --ci-only` reports a failure only when GitHub marks a failing
check or commit status required for the PR's target branch at the pinned
head. It reports pending only for a verified required check or status.
Workflow and job names identify execution evidence.

An empty branch-protection required-check list does not waive build/tests.
Inspect workflow branch/path filters and skipped job/step conditions; only
executed checks supply evidence. Optional unrelated jobs do not gate approval.

Ignore review-bot check statuses for this CI loop. Their review comments stay
review evidence through [PREFLIGHT.md](references/PREFLIGHT.md). A status whose
text starts with `FAIL` does not by itself defer the review. QA `BLOCKED` does not.
Required-check success must include actual build/test execution on the reviewed
head. Empty, skipped, neutral, stale or unverifiable jobs are `unknown`, never
green. Check workflow filters against `baseRefName`, especially `feature/*`:
when no build/test workflow runs on PRs into the base at all, `ci-scope.py`
returns `out_of_scope` and there is nothing to wait for
([PREFLIGHT.md](references/PREFLIGHT.md) §CI out of scope).

## State

Path: `$BULMA_ROOT/.bulma-code-review/STATE.md`
(see [DISK.md](../bulma-bus/DISK.md)). One file per git toplevel.

Copy [templates/STATE.md](templates/STATE.md). Fields that matter here:
`pr_url`, `repo`, `pr`, `sha`, `loop_id`, `ci`, `ci_wait_stage`, `allow_draft`, `caller`.

## Retain completed analysis if publication must wait

In `review_dir`, keep `AC.md`, `bound.json`, `coverage.json` (per-file checks,
caller/contract paths and uncovered areas), and `analysis.json` (`pass`, `risk`,
`critic`, findings and remaining uncertainties), and `behavior-checks.json`.
Keep full findings. Generate current `CONTEXT.json` as described in
[nodes/pass_decision.md](nodes/pass_decision.md).

```bash
python3 scripts/snapshot.py seal --dir "$REVIEW_DIR" --context "$REVIEW_DIR/CONTEXT.json"
```

Cache failure never authorizes publication. Record failure and resume with normal
review rules. `--dry-run` may retain local analysis, but creates no wake or POST.
When waiting before review, record `ci_wait_stage=before_review`. Set
`ci_wait_stage=publication` if a completed pass enters the publication wait.
Use a five-minute wake. One scheduler or host retry owns the wait for each PR.
The wake must still verify current HEAD and all gates. No in-session polling.

## Create (once per PR)

If STATE already has a `loop_id` for this `repo#pr`, do not create a second loop.

`--dry-run`: record the wait in private state only, schedule nothing.
`--force` permits inspection with red/unknown CI, but does not bypass pending wait.

```
schedule_wake
  interval: "5m"
  fire_immediately: false
  prompt: <exact text below>
```

Store the host's wake id in STATE as `loop_id`. Set `status: waiting_ci`.
In a queue-owned retry, record the pinned full SHA and pending checks in the
private worker report. If the host consumes `WAITING_CI`, keep that receipt
internal. The host retry must requeue after five minutes without notifying
the requester. Do not create another timer or send a chat, Slack, or GitHub
message for this wait.

## Prompt (paste verbatim, fill PR/repo/caller)

```text
Continue bulma-code-review wait_ci. load_skill bulma-code-review
(SKILL.md + LOOP.md).

PR: <url>
Repo: <owner/repo>
State: $BULMA_ROOT/.bulma-code-review/STATE.md
Caller: <bulma-code-review | bulma-reviewer>

Confirm STATE still owns this wake and PR. Resolve live PR metadata and run
the normal draft, conflict and CI gates. If the PR is CLOSED or MERGED,
cancel_wake, clear loop_id and stop. Run snapshot.py collect without
--publication so it checks required CI before it fetches any diff.
Apply --draft only if allow_draft records the original manual opt-in.
If required CI is still pending, keep the wake and stop before inspecting code.
If required CI failed, cancel_wake, clear loop_id and run the ci_red deferral gate.
If inspection is admitted, revalidate any retained analysis with the refreshed
snapshot and context. Without valid retained analysis, cancel_wake, clear
loop_id and start the normal pinned review and critic. This applies to green,
optional pending, unknown and unverified CI.
With valid retained analysis, refresh case evidence and publication gates.
If publication CI is still pending, keep the wake and stop. Otherwise cancel_wake,
clear loop_id and resume verdict and publication. For bulma-reviewer continue
through diagnose and report after the engine completes.
Keep pending receipts private. Do not send a chat, Slack, or GitHub message
while waiting. Do not merge. Apply Kevin to any eventual verdict.
```

Interval **5m**. Min 60s.

## Each fire

Recompute `ci_overall` on the **current** head SHA (a push while waiting
is a new SHA; wait or review that SHA, never the stale one).

| World | Next |
|---|---|
| required CI pending | stop before inspecting code (keep the loop) |
| required CI failure | delete loop, **defer** via the gate |
| review admitted, no valid analysis | delete loop, **review** current inputs |
| review admitted, retained analysis valid and publication CI pending | stop (keep the loop) |
| review admitted, retained analysis valid and publication can proceed | delete loop, resume verdict and publication gates |
| CLOSED / MERGED | delete loop, stop |

## Delete

`cancel_wake` with `loop_id` when:

- review or DEFER is posted, or
- PR is closed/merged, or
- user cancels the wait

If delete fails, report the id; do not leave a silent loop.

## Private wait receipt

Record the full pinned head, the pending required checks and `ci_wait_stage` in
STATE or the private worker report. Count zero files read for a pre-review wait.
