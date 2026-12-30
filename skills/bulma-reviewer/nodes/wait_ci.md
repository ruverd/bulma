# Node: wait_ci

**Verb:** wait
**Capability:** scheduler and private state.

Required CI is pending. Same process as
`../../bulma-code-review/LOOP.md`.

1. Write `status: waiting_ci`, the engine's `ci_wait_stage`, and `caller: bulma-reviewer` in
   `.bulma-code-review/STATE.md` (and copy `loop_id` into this graph's STATE).
2. Create or reuse the private 5m wake or host retry.
3. Stop silently. Keep any WAITING_CI receipt in the private job report.

On wake, run the engine's pre-review CI gate again. If it admits inspection,
enter **code_review** or reuse a valid completed pass. If required CI failed,
let the engine publish its verified pre-review deferral.
