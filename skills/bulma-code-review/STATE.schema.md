# Code review STATE

**Path:** `.bulma-code-review/STATE.md`

One entry per PR. A pass is decided from what earlier passes already covered on
which SHA, so this file is what makes deep-then-light work across turns.

## status

```
init | waiting_ci | reviewing | published | deferred | done
```

## Fields

| Field | Use |
|---|---|
| `review_dir` | per-PR snapshot and retained analysis directory |
| `pr` | `<owner>/<repo>#<N>` |
| `pr_url` | full URL |
| `sha` | head SHA at the time of the pass |
| `reviewed_sha` | full SHA whose diff, callers and contracts were actually reviewed; never advance without reviewing the delta |
| `base_sha` | base SHA used for this pass; a base change invalidates the full PR diff |
| `review_context` | clear \| blocked \| unknown; evidence and concern URLs live in preflight files |
| `human_signoff` | `not_required`, or `required` plus the sensitive paths. Private job report and STATE only. Never a PR row |
| `ci_evidence` | run/check IDs, links, SHA and execution results; include case and attempt for applicable failure-case tests; record local tests separately |
| `reviewer_model` | executing reviewer's runtime model name or id for this pass; `unknown` when unavailable |
| `reviewer_effort` | executing reviewer's actual reasoning effort for this pass; `unknown` when unavailable; internal telemetry only; preserve paired role attribution across contributing sessions |
| `ci` | pending \| green \| red \| unknown \| unverified |
| `pass` | deep \| light, decided by [nodes/pass_decision.md](nodes/pass_decision.md) |
| `mediums` | surviving medium findings, including unmet mandatory evidence with its required stage; included in marker counts and carry-forward |
| `verdict` | APPROVE \| REQUEST_CHANGES \| DEFER. Never COMMENT |
| `defer_reason` | set whenever `verdict=DEFER` (`ci_red`, `ci_unknown`, `draft`, `conflict`, `review_pending`, `review_context_unknown` only) |
| `gate` | last `gate.py` result: pass \| blocked \| review_pending \| ci_unknown, with its reasons |
| `dismissed_approvals` | ids of my own stale approvals dismissed this pass |
| `reviewed_shas` | SHAs already reviewed, so a light pass knows the carry-forward |
| `caller` | the graph that asked, when invoked over the bus |
| `loop_id` | host `schedule_wake` id while `waiting_ci` ([LOOP.md](LOOP.md)) |
| `ci_wait_stage` | `before_review` for required pending CI at intake, `publication` after a completed pass |
| `allow_draft` | true only for an explicit manual `--draft` request; preserve it on the wake for that request |
| `batches` | very large PRs only: batch count and ids still open; `-` otherwise ([nodes/batches.md](nodes/batches.md)) |
| `risk` | from `scripts/classify-risk.py`; high enables the critic |
| `critic` | whether the critic ran; `failed` on a high-risk run whose critic did not complete |

## risk

```
low | high
```

## critic

```
skip | ran | failed
```

`skip` only when `risk=low`.

## Rules

- One artifact per PR per pass. Re-running with an unchanged SHA and unchanged
  evidence does not duplicate an artifact. New concerns, changed acceptance evidence or an accepted waiver, a legacy marker needing
  revalidation, or a valid CI promotion can require a new verdict on that SHA.
- `waiting_ci` never posts to the PR. Retain any completed analysis and revalidate it on wake.
- A DEFER is recorded with its reason. It is not an APPROVE with caveats.

Template: [templates/STATE.md](templates/STATE.md).
