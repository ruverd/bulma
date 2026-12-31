# Node: reply

**Verb:** acknowledge and complete the review lifecycle.

Commands: [GITHUB.md](../references/GITHUB.md). Enter only after prove passes,
or verify finishes a skip-only run. Never dismiss a failed or unresolved fix.

1. For every in-scope comment, react with 👍 and reply with its disposition,
   final SHA and evidence. Rewrite through bundled `kevin` before POST. English.
   React to the parent review once. Preserve per-comment answers for grouped fixes.
2. Publish one COMMENT summary per final SHA and analyzed comment set, including
   fixed/skipped items, test evidence and remaining concerns. A body-only COMMENT
   review can serve as this summary. Use a stable marker and check existing
   artifacts on resume or ambiguous network failure before posting again.
3. Resolve each conversation whose claim is proved fixed on the final head,
   after its reply. Skip/disputed or unresolved comments stay open.
4. When code changed and prove passed, dismiss active `CHANGES_REQUESTED` reviews
   whose entire feedback, including body findings, is proved addressed. Include
   fix SHA, evidence and summary URL in the dismissal reason. Run
   `review-actions.py --complete` with the whole-PR snapshot and coverage in
   [GITHUB.md](../references/GITHUB.md). The command reconciles each reviewer
   independently, then checks readiness. Never dismiss an APPROVED review
   or a review with unresolved findings or human sign-off.
5. Mark an open draft ready through that command only. Require confirmed
   replies, summary and applicable thread resolutions, no active change
   requests or other actionable feedback, no pending human sign-offs or release
   blockers, and matching proof plus applicable gates. When the Charlie
   `release-blocker` label is present, prove the findings it represents before
   readiness and remove it only at that same gate. Report each result separately.
6. Refresh review state. Re-request each original reviewer only when code changed
   and their latest decisive status is not `APPROVED`, overall review decision is
   not `APPROVED`, and they are not already requested. Record successful requests
   by reviewer + fix SHA. A later COMMENTED review does not erase an approval.
7. Record completed replies, resolutions, dismissals, readiness, label removal,
   summary URL and requests only after GitHub confirms them. Failed permission
   or API actions remain pending and appear in report. Continue independent
   replies. New head during mutations returns to verify/prove.

Run completion even when every comment was already acknowledged and this run
has pending proved review actions. When CI is still running and the PR is
otherwise eligible for readiness, poll on the same head with short checks as
in [ci_watch.md](../../bulma-feature-delivery/nodes/ci_watch.md), within the
run's budget. Refresh the gate evidence and rerun completion once it passes.
Save resumable completion state for a pending check or API failure. Reassess
coverage if feedback changed. Report the exact ID and error for any unconfirmed
dismissal. If a processed change request remains active and wasn't eligible,
report its missing coverage or failed guard. Refresh the PR's
`reviewDecision` and reviews before planning re-requests. Dismissal does not
grant reviewer approval.

Skip-only runs still reply and comment. They need saved feedback-fix proof
on the same head to resume pending completion actions. A new
comment ID needs its own reply even if it repeats an old finding. `done` requires
all applicable actions confirmed or a report that explicitly names pending API
failures; processed comment IDs alone do not prove the lifecycle completed.

Human sign-off requests also require
[request_qa.md](request_qa.md), including skip-only runs. Before a completion
reply, check fresh QA attachments and per-request coverage. Pending requests
receive blocker/evidence status only. Link the QA comment and per-criterion
proof in requesting threads and the summary. Keep actual human approval
requests open and do not dismiss their CHANGES_REQUESTED review on automated
QA evidence alone. Evidence-ready means ready for the human to decide.
