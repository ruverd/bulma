# Node: request_qa

**Verb:** switch or enqueue  
**Capability:** write bus only

For single delivery and the QA-enabled umbrella, run after CI green,
MERGEABLE, and **bot_review** skip or pass. A child of a stack returns to
**stack** without creating a QA request. The umbrella uses the parent
acceptance and the current integrated SHA. Apply the usual external
provider and evidence rules.

Write `QA_REQUEST` ([../references/QA_HANDOFF.md](../references/QA_HANDOFF.md))
to a private input file. PR link + `job_id` required.

Then **Enqueue or start QA** (`bulma-bus/JOBS.md`):

Call `qa_lease.py admit` with the input file. On a claim, dispatch the
returned job and attempt. On queueing, keep the current graph and tell
the user their position (in English). Never spawn `bulma_qa`.

QA must still comment with evidence (UI video, or HTTP still /
FE screens of callers) before **this job** is done.
