# Node: grill (complicated fixes only)

**Verb:** lock the design of the fix. Main thread (or worker inline).

Only when [patch.md](patch.md) or [ci_fix.md](ci_fix.md) marked the slice **complicated**.
Simple fixes never enter this node.

Follow [GRILL.md](../../bulma-feature-delivery/GRILL.md) +
[DECISION_POLICY.md](../../bulma-feature-delivery/DECISION_POLICY.md).

Resolve only gaps that change the fix. **DECIDE** from requirements and existing
patterns. Log consequential rationale in STATE `## Decisions`. ASK under the
shared decision policy for missing intent, even with a confident recommendation.
Batch independent questions, sequence dependent ones; `waiting_user` blocks
dependent work. Chat follows `bulma-memory`. Do not interview through the tree.

This is not a feature delivery. Implementation decisions resolved → **patch**
for `fix_source=review`, or **ci_fix** for `fix_source=ci`. Never spec,
never tickets, never a new PR. Preserve source and retry counters through grill.

Load `how` only for a named subsystem gap, not the monorepo.
