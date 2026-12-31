# Node: plan

**Verb:** write  
**Capability:** read PR/diff, write `.bulma-qa/PLAN.md` + STATE

Follow [../references/PLAN.md](../references/PLAN.md).

1. Copy [../templates/PLAN.md](../templates/PLAN.md) → `.bulma-qa/PLAN.md`.
2. Fill inventory, blast radius, and happy and user-break steps
   from the diff and ACs.
3. STATE: `status=planning`, `plan_path=.bulma-qa/PLAN.md`, `surface`
   = routes/endpoints listed. Record `verification_recipe` if discovered.
4. Renew after the plan is saved, then chat the step list (English). Then **execute**.

Commit the plan and STATE through the lease guard. Release on a terminal
empty-plan stop via [JOBS.md](../../bulma-bus/JOBS.md#release-and-dequeue).

No e2e, no browser, no HTTP execute, no verdict in this node.
