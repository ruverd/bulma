# Node: resume

**Verb:** continue

Load `.bulma-lstm/STATE.md`. Reconcile `pr_url` / `sha` with `gh pr view`.
If `waiting_user`, the current message is the answer. Then jump to
`status` (verifying / patching / replying / rebasing). Do not re-ack
comment ids already in `processed_comment_ids`. Missing acks →
**reply**, even if the parent review id is listed.

For `status=qa_requested`, load [request_qa.md](request_qa.md). Reconcile the
parked request/queue or apply the matching `QA_RESULT`; never enqueue a duplicate
or re-run completed QA. A stale head needs fresh proof. `evidence_ready` is not
human approval, including after resume.

For `status=learning`, resume [learn.md](learn.md). Reconcile source keys and
issue markers before writing. New comments or a moved head return to verify;
old learning does not prove the new head. A completed run with new feedback
needs a fresh assessment even if earlier feedback was already recorded.

For `ci_watching`, resume [ci_watch.md](ci_watch.md) with a fresh full check
snapshot. For `ci_fixing`, reconcile the saved failure, attempts and pushed head
before continuing [ci_fix.md](ci_fix.md); do not replay a push or rerun whose
result already exists. Preserve CI attempt counters and one wake per PR.
An external head change returns to verify and invalidates old CI/proof/QA.
Even an earlier `done` run must recheck CI when explicitly resumed; current red
checks trigger automatic repair, with no `--force` or new review required.
