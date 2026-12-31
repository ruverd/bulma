# Node: admit

**Verb:** gate  
**Capability:** read/write JOBS queue only

Load `bulma-memory` (read both files). Chat follows that skill.
Follow [Enqueue or start QA](../../bulma-bus/JOBS.md#enqueue-or-start-qa).

0. Resolve the exact `owner/repo` from the PR, then resolve `qa_provider` via
   [PRODUCT.md](../../bulma-feature-delivery/PRODUCT.md) §5. If `external`,
   report that external QA owns this repo and **stop before** initializing
   JOBS, writing any QA state, or claiming the lease.
1. Use the envelope `job_id` or `qa-pr-<n>`. For a fresh request, call
   `qa_lease.py admit` with its prepared QA_REQUEST. For a caller or
   dequeue handoff that already carries a reservation, check its job
   and attempt id instead.
2. On `queued` or `busy`, report the queue position or active job and stop.
3. With a valid claim, write `job_id` and `qa_attempt` into the new QA
   STATE under `qa_lease.py run`. Keep that pair bound to this invocation
   and its execute nodes. Then **resolve**.

A resume of an existing attempt checks that attempt before restoring
its node. Lease loss ends the attempt via [QA lease](../../bulma-bus/JOBS.md#qa-lease).
