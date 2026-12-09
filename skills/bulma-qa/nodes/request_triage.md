# Node: request_triage

**Verb:** switch  
Envelope `TRIAGE_REQUEST` using [../references/HANDOFF.md](../references/HANDOFF.md).
Include the bound `job_id` and `qa_attempt`. Attach every `## F<n>` from `.bulma-qa/FINDINGS.md` (or `payload_path`
if huge). PR link required.

STATE: `status=triage_requested`, `qa=PENDING_TRIAGE`,
`findings_path=.bulma-qa/FINDINGS.md`.

Write the handoff and switch under `qa_lease.py run --progress`. Switch to `triage`. Do not spawn `bulma_triage`.
Do not post a PR comment yet.
