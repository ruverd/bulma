# Node: verdict

**Verb:** close

1. Check the bound attempt, including on return from triage. Map TRIAGE_RESULT via [../references/HANDOFF.md](../references/HANDOFF.md).
2. **Post the PR comment** with evidence attached (UI video
   and/or HTTP stills) —
   [../references/COMMENT.md](../references/COMMENT.md)
   (`../scripts/publish-evidence.sh`, never `gh gist create` on
   binaries). No comment → this node has not finished.
   Write `video_url` and `comment_url` into STATE under the lease guard.
3. Under the lease guard, write `QA_RESULT` and pop the matching stack frame.
   Renew at this handoff.
4. Run the matching caller's `apply_qa` (if developer is on the stack)
   **before** starting another QA. Check the attempt before applying the
   handoff and renew after the caller records the result.
5. Release and dequeue with [JOBS.md](../../bulma-bus/JOBS.md#release-and-dequeue).
   If the helper reports `not_owner`, stop without touching the queue or stack.
6. If `.bulma-goal/STATE.md` has `loop_id` and COMPLETE.md is satisfied
   (or a head-SHA comment now exists), `scheduler_delete` that loop.

Never FAIL a suspected product bug without triage unless unambiguous.

This node is not the only exit. `blocked`, `handed_off` and `escalated`
release the lease too — `../../bulma-bus/JOBS.md`.

For `purpose: human-signoff`, attach the completed per-request coverage matrix
and sanitized setup/cleanup summary to the QA comment. Return request ID, tested
SHA, comment URL and evidence/matrix path in `QA_RESULT` to `lstm`. Unwalked
required cases or missing attachments cannot PASS. Label the result automated
behavioral evidence; human approval remains pending. LSTM applies the result
through its request_qa node after pop, without developer ready/merge actions.
