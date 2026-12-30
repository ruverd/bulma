# 3. Gates — before reading any diff

Nothing below this line reads a diff or a product file. Workflow configuration
is read only to establish CI execution evidence. Draft, conflict, and CI-red
gates still post one issue comment. Pending required CI does **not** post.
Review the pinned diff while CI runs; retain analysis before waiting ([LOOP.md](../LOOP.md)).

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
| `isDraft` | DEFER, `reason=draft` |
| `mergeStateStatus` in `DIRTY`, `CONFLICTING` | DEFER, `reason=conflict` |
| another reviewer's change request is open (not dismissed) | **review** the diff. REQUEST_CHANGES if it has a proven blocker or major; otherwise DEFER `reason=review_pending`. A dismissed change request is not open. Never write `I did not inspect the diff` |
| `review_context` unknown because a read failed | **review** the diff. Do not post a Deferred comment. The failure goes in the private job report |
| `ci_overall` = failure | DEFER, `reason=ci_red`, list ≤8 failing checks with log links |
| `ci_overall` = pending | **review** pinned head now; after critic retain analysis and **wait_ci**. No PR artifact while pending. |
| `ci_overall` = unknown | **review** the pinned head. Report absent execution and evaluate publication after review |
| `ci_overall` = unverified | **review** the pinned head. A CI-read failure, including HTTP 403, is not a deferral. A red signal without verified required-check failure also allows inspection. Never APPROVE based on unverified evidence |
| `ci_overall` = out_of_scope | **review**, then publish like `success` ([PREFLIGHT.md](../references/PREFLIGHT.md) §CI out of scope) |

Every gate DEFER carries `pass=none` in its marker — **no code was reviewed**. That
value is what stops §8.1 from later promoting unreviewed code to APPROVE.
`wait_ci` posts nothing, so there is no marker until a later review or DEFER.

`--force` skips the three CI rows only (state, draft and conflict gates never
yield). Pending CI already permits inspection by default. `--force` does not bypass the pending publication wait.
