# Node: request_qa

**Verb:** switch or enqueue  
**Capability:** write bus only

For single delivery and the QA-enabled umbrella, run after CI green,
MERGEABLE, and **bot_review** skip or pass. A child of a stack returns to
**stack** without creating a QA request. The umbrella uses the parent
acceptance and the current integrated SHA. Do not stop at "delivered"
without resolving QA ownership.

Resolve `qa_provider` from developer STATE. If missing, copy it from feature
delivery STATE; if still missing, resolve
[PRODUCT.md](../../bulma-feature-delivery/PRODUCT.md) §5 from project/home
memory and the exact `owner/repo`. Missing or invalid values default to
`bulma`.

When `qa_provider=external`:

1. Set developer `status=handed_off` and record PR + head SHA.
2. Do **not** write `QA_REQUEST`, claim/enqueue `qa_active`, schedule a QA
   wake, inspect `bulma-qa` comments, or invoke QA.
3. Report that external QA owns verdict and readiness. Leave the PR Draft.
4. Stop.

The remaining steps apply only when `qa_provider=bulma`.

Write `QA_REQUEST` ([../references/QA_HANDOFF.md](../references/QA_HANDOFF.md))
to a private input file. PR link + `job_id` required.

Then **Enqueue or start QA** (`bulma-bus/JOBS.md`):

Call `qa_lease.py admit` with the input file. On a claim, dispatch the
returned job and attempt. On queueing, keep the current graph and tell
the user their position (in English). Never spawn `bulma_qa`.

QA must still comment with evidence (UI video, or HTTP still /
FE screens of callers) before **this job** is done.
