# Node: admit

**Verb:** gate  
**Capability:** read memory; read/write JOBS queue only after provider gate

Load `bulma-memory` (read both files). Chat follows that skill.

0. Resolve exact `owner/repo` from the PR, then resolve `qa_provider` via
   `../../bulma-feature-delivery/PRODUCT.md` §5. If `external`, report that
   external QA owns this repo and **stop before** initializing JOBS, writing
   QA STATE, claiming/enqueuing the slot, planning, or executing. Missing or
   invalid values default to `bulma`.

For `qa_provider=bulma`, follow `../../bulma-bus/JOBS.md` “Enqueue or start
QA”:

1. Init `.bulma-bus/JOBS.md` if missing.
2. `job_id` = envelope `job_id` or `qa-pr-<n>`.
3. Decide whether the slot is free — the four conditions in
   `../../bulma-bus/JOBS.md`. Empty and this-id are two of them. Expired and
   abandoned claims are the other two, and they are the common case once a
   session has died mid-QA.
4. Free → claim `qa_active` + `qa_claimed_at`, write `.bulma-qa/STATE.md`
   (`job_id`), then **resolve**. Took over a claim? Log it and say so in chat
   before resolving.
5. Held by **another live** id → append `qa_waiting`,
   park the envelope at `jobs/<id>/qa-request.md`.
   Do **not** change `.bulma-qa/STATE.md`.
   Do **not** start e2e, browser, HTTP QA, or plan.
   Chat (`bulma-memory`): queue + position. **Stop.**

Never two QA `execute` runs.
