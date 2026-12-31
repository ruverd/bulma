# Node: ci_fix

**Verb:** diagnose and repair
**Capability:** fd coder contract, same PR and branch; never merge.

CI failure itself is sufficient scope for diagnosis and the smallest evidenced
fix, even if the invocation named only a review/comment and no CI request.
Do not stop at a red-check summary or ask whether to fix it.

1. Fetch the failed run/job logs (`gh run view <run-id> --log-failed` for Actions;
   follow the check URL for other providers). Match the failing attempt to the
   live head. Record `ci_failure_path` beside STATE: check, run/job/attempt,
   SHA, exact error, bound files, root cause, risk and acceptance command/result.
   CI evidence has its own IDs; never invent GitHub comment IDs, reactions or
   review dispositions for it. Use captured logs before repeating reproduction.
2. Set `fix_source=ci`, `status=ci_fixing`. Default `ci_fix_loops=5`; increment
   `ci_fix_loops_used` before each repair attempt, including deliberate reruns.
   Resume preserves the counter. Pending polls do not consume repair attempts.
   Group failures only when logs prove one cause. Complicated fixes use grill
   and DECISION_POLICY; CI fixes are already authorized, ASK only for missing
   facts that cannot be resolved independently.
3. Run a fresh fd coder with the bound cause, logs and acceptance, following
   [patch.md](patch.md)'s coder/TDD contract. A depth-1 worker runs the coder
   contract inline. No unrelated refactor, disabled checks, weakened assertions,
   bypassed hooks, new PR, or silent replacement of secrets/permissions.
4. Validate, commit and push the smallest fix. Record the resulting SHA,
   invalidate old proof/QA/CI, refresh PR run attribution, then **prove** over
   the CI acceptance and all earlier review fixes on the combined final tree.
   Prove failure returns here while CI attempts remain; passing proof follows
   normal QA/reply/learn routing and always returns to **ci_watch**.
5. A documented transient infrastructure failure may justify one targeted
   rerun instead of a code edit. Record why and the new attempt; return to
   **ci_watch**, and never count the old failure as green. Avoid rerun storms.
   A baseline failure is investigated and repaired when safely in scope;
   "already fails on main" alone does not make the PR green.

Exhausted attempts or an evidenced external blocker → `status=escalated`, cancel
the wake and report SHA, failing checks, logs, attempts and the exact remaining
dependency. Never claim done or send a successful `LSTM_RESULT`. Preserve any
unanswered review comments and pending actions in the escalation handoff.
