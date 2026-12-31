# 3. Gates — before reading any diff

Nothing below this line reads a diff or a product file. Workflow configuration
is read only to establish CI execution evidence. Draft, conflict, and CI-red
gates still post one issue comment. Pending required CI does **not** post.
Wait before fetching or inspecting the diff when GitHub confirms required CI is pending.

Use the head-bound preflight decision in [PREFLIGHT.md](../references/PREFLIGHT.md).
Only GitHub's per-PR requirement on the concrete check or status establishes
a pre-review CI failure. The publication gate also checks build/test execution
and independent approval evidence.

```bash
python3 scripts/gate.py --ci-only --dir "$REVIEW_DIR" --head "$HEAD_SHA" --me "$ME"
```

See [LOOP.md](../LOOP.md) for pending and continuation behavior.

| Condition | Action |
|---|---|
| `state` is CLOSED or MERGED | print state, post nothing, stop |
| `isDraft` without manual `--draft` | DEFER, `reason=draft`, before fetching the diff |
| `mergeStateStatus` in `DIRTY`, `CONFLICTING` | DEFER, `reason=conflict` |
| `ci_overall` = failure | DEFER, `reason=ci_red`, list ≤8 failing checks with log links |
| `ci_overall` = pending | **wait_ci** before opening the diff. No PR artifact while pending. |
| `ci_overall` = unknown | **review** the pinned head. Report absent execution and evaluate publication after review |
| `ci_overall` = unverified | **review** the pinned head. A CI-read failure, including HTTP 403, is not a deferral. A red signal without verified required-check failure also allows inspection. Never APPROVE based on unverified evidence |
| `ci_overall` = out_of_scope | **review**, then publish like `success` ([PREFLIGHT.md](../references/PREFLIGHT.md) §CI out of scope) |

After review is admitted, an open change request or blocking concern still
requires a code pass before deciding between REQUEST_CHANGES and DEFER
`review_pending`. Record room read errors in the private job report.
Before posting a pre-review deferral, look up this reviewer's existing deferral
for the same head and reason. Reuse it when the verified gate evidence matches.

Every gate DEFER carries `pass=none` in its marker — **no code was reviewed**. That
value is what stops §8.1 from later promoting unreviewed code to APPROVE.
`wait_ci` posts nothing, so there is no marker until a later review or DEFER.

`--draft` permits inspection of a draft once the other gates admit it.
`--force` permits inspection with required CI red. Neither flag bypasses
verified required pending CI or merge conflicts.
