# 7. High-risk critic

Always reach this node after Phase 10 bind, before
[verdict.md](verdict.md). It is not a second GitHub artifact.

If STATE `risk` is `low`, set `critic=skip` and continue. Do not spawn.

If `risk` is `high`, spawn **one** `spawn_worker`
([bulma-host](../../bulma-host/SKILL.md)). That spawn is the single-PR
subagent this skill allows. The worker does not post, merge, fan out, or
spawn a nested reviewer.

## Spawn payload

Pass, and nothing else:

- this node file
- PR url + head SHA
- `$BULMA_ROOT/.bulma-code-review/AC.md`
- bound findings JSON (blockers, majors and mediums only; nits stay on the parent),
  plus the private behavior checks for a deep pass, to read after the independent check below
- `$BULMA_ROOT/.bulma-code-review/PATCH.diff`
- whitelist: at most 4 high-risk paths from `FILES.txt`, plus 20–40 line
  excerpts of cited hunks
- “do not spawn, do not post, do not merge”

Do not pass GRAPH.md, the parent review notes, or the session history.

If spawn is impossible, run this node on the current thread from those
files only. Do not re-read the rest of the first pass.

## Job

You did not write the first review. Treat the ledger as untrusted.

Before reading the ledger or the parent's cases, trace the riskiest changed
contracts from the patch and excerpts. Follow inputs, writes, and observable
output. For changes to stored state, compare the exact records affected by
each sibling transition. For changes to selection or totals, compare what
happens when the same record reaches several applicable branches. State the
input and compute the result. When the state contains two valid values from
different lifecycle events, compare the output against the pinned base and
the feature's stated change. Search for missed defects even if the ledger is
empty.

Walk **three lenses in this order**. Do not vote. A finding that only one
lens can prove still stands. `lenses` on a finding is metadata, never a
reason to drop.

1. **Contracts.** Signature, return shape, AC.md `missing`/`partial`,
   public export with no migration, mass assignment onto role/tenant/price.
2. **Integration / state / repro.** Shared path side effects, state not
   reset between runs, races, callers outside the diff that do not handle
   the new shape, a test that asserts a mock.
3. **Security / data loss.** Permission on the write, user input in
   SQL/HTML/shell/href, SSRF, path concat, CSRF on cookie-auth writes,
   PII in logs.

For each bound blocker, major or medium: keep it only if a lens's hunk proves the
trigger. For an acceptance-evidence medium, verify the quoted requirement and
current omission using its linked source and PR evidence instead of a code hunk. Drop it if the refutation holds. If the line is not the bug but the
defect is proven, correct its anchor or preserve it as a body finding. Apply
the same rule to the parent's separate body findings; include their one-hop
evidence in the bounded excerpts. Placement cannot erase a proven defect.

Then reconcile the independent check with the ledger and the parent's cases.
Return all distinct, proven blockers, majors and mediums found within the
whitelist and read/query caps. Apply normal severity rules. Do not add nits.

Every kept or added finding still needs `axis`, `path`, `line`, `trigger`,
`impact`, `fix`. Return JSON: `{kept, dropped_by_critic, added}`.

Caps: 4 extra Reads, 3 codegraph queries.

## After the worker

Pipe `kept` + `added` through `scripts/bind-findings.py` with the same
patch and allow-paths. Proven defects that surface outside the patch carry
`cause_path`/`cause_line` and land in `body`. Nits from the first pass stay
bound as they were. Overwrite `$BULMA_ROOT/.bulma-code-review/bound.json`
with the merged result. Reflect refuted or combined cases in the behavior
checks before verdict. STATE `critic=ran`.

Spawn or script failure: keep the first-pass bound ledger and set
`critic=failed`. Risk is high, so an unreviewed critic is not a clean pass:
the verdict is REQUEST_CHANGES when the ledger already has a blocker, major or medium,
otherwise retry the critic once and, if it still fails, post nothing this run
and report it in chat. Never a COMMENT review. The marker says `critic=failed`,
never `critic=skip`; `skip` is reserved for `risk=low`.
