# Reviewer graph

```
start (args or REVIEW_REQUEST)
  → admit           # idle → main; busy or 2+ PRs → worker+worktree
  → resolve
  → code_review     # /bulma-code-review (spec-first, bind, high-risk critic)
  → diagnose        # classify failures + mergeable
  → report          # REVIEW_RESULT + pop if stacked
```

## Edges

| From | Condition | To |
|---|---|---|
| start | always | **admit** |
| admit | idle + one PR | **resolve** |
| admit | busy or 2+ PRs | one worker+worktree per PR; **stop** on main |
| start | unresolvable | **stop** |
| resolve | always | **code_review** (engine preflight runs first) |
| wait_ci | required CI still pending | **stop** silently (loop wakes in 5m) |
| wait_ci | inspection admitted | **code_review** |
| wait_ci | required CI failed | **code_review** (engine publishes `ci_red`) |
| code_review | preflight found required pending CI, or completed analysis awaits publication CI | **wait_ci** |
| code_review | published or deferred | **diagnose** |
| diagnose | always | **report** |
| report | stacked | `REVIEW_RESULT` + pop |
| report | invoked alone | chat report only |

Pending wait lives in `bulma-code-review` [LOOP.md](../bulma-code-review/LOOP.md).
Keep all pending receipts internal. Wait silently without chat, Slack, or GitHub output.

## Nodes

`nodes/admit.md` · `nodes/resolve.md` · `nodes/wait_ci.md` ·
`nodes/code_review.md` · `nodes/diagnose.md` · `nodes/report.md`

Concurrency: `../bulma-bus/JOBS.md`.

Failures: [references/FAILURES.md](references/FAILURES.md)  
Report: [references/REPORT.md](references/REPORT.md)
