# GitHub (LSTM)

One home for fetch / 👍 / reply / kevin / resolve / re-request.

## Fetch

```bash
gh pr view "$PR" --repo "$REPO" --json number,url,isDraft,state,mergeable,mergeStateStatus,headRefOid,baseRefName,headRefName,reviewDecision,statusCheckRollup

gh api "repos/$REPO/pulls/$PR/reviews" --paginate --slurp
gh api "repos/$REPO/pulls/$PR/comments" --paginate --slurp
gh api "repos/$REPO/issues/$PR/comments" --paginate --slurp
gh api "repos/$REPO/pulls/$PR/requested_reviewers" --jq '.users | map(.login)'
```

URL fragments: `#pullrequestreview-<id>` · `#discussion_r<id>` ·
`#issuecomment-<id>`.

## Per comment (hard)

Every inline comment this run analyzes gets **both**, including skip:

1. 👍 on the comment
2. A thread reply on that comment

The parent review body gets 👍. Body-only review (no inline): 👍 on
the review plus a top-level COMMENT review **after** that review.
Nested reply on `pullrequestreview-*` 404s.

Never put 👍 in the reply text. Chat is not a substitute.
The reply node is not done while any in-scope comment lacks 👍 or a
reply.

## Kevin then POST

Load bundled `kevin`. Rewrite the body. Then POST. Never POST the
first draft. English. Same rule for skip reasons, COMMENT reviews,
and re-review requests.

## Reactions

```bash
gh api -X POST "repos/$REPO/pulls/comments/$COMMENT_ID/reactions" \
  -f content='+1'

gh api -X POST "repos/$REPO/pulls/$PR/reviews/$REVIEW_ID/reactions" \
  -f content='+1'
```

## Reply

Inline thread:

```bash
gh api "repos/$REPO/pulls/$PR/comments/$COMMENT_ID/replies" \
  -f body="$BODY"
```

Body-only COMMENT review:

```bash
gh api "repos/$REPO/pulls/$PR/reviews" \
  -f event='COMMENT' \
  -f body="$BODY"
```

## Resolve thread (fix landed)

Need the GraphQL thread id:

```bash
gh api graphql -f query='
query($o:String!,$n:String!,$p:Int!) {
  repository(owner:$o, name:$n) {
    pullRequest(number:$p) {
      reviewThreads(first: 100) {
        nodes { id isResolved
          comments(first: 20) { nodes { databaseId } } }
      }
    }
  }
}' -F o=OWNER -F n=REPO -F p=$PR
```

```bash
gh api graphql -f query='
mutation($id:ID!) {
  resolveReviewThread(input: {threadId: $id}) {
    thread { isResolved }
  }
}' -F id="$THREAD_ID"
```

## Plan the remaining review actions

Build `review-actions.json` under the LSTM state directory from fresh fully
paginated reviews, the live head, requested reviewers and prove output:

```json
{
  "pr_state": "OPEN",
  "head": "full head SHA",
  "proof_sha": "same full head SHA",
  "proof_pass": true,
  "code_changed": true,
  "review_decision": "CHANGES_REQUESTED",
  "original_reviewers": ["reviewer-login"],
  "requested_reviewers": [],
  "addressed_review_ids": [123],
  "reviews": []
}
```

Flatten the REST pages into one review list, including `id`, `state`, `user.login`
and `submitted_at`. Use REST `id` / GraphQL `databaseId` for the review ID.
Join inline findings via `pull_request_review_id`. For a scoped run, fetch the
whole review body and the paginated review comments at
`repos/$REPO/pulls/$PR/reviews/$REVIEW_ID/comments` before deciding coverage.
Keep issue comments separate unless they document an outstanding request
from that review. PR-level `reviewDecision` is for re-request policy and
reporting. It does not identify which review is eligible for dismissal.

Populate `proof_sha`, `code_changed` and `addressed_review_ids` from the
recorded prove output. Set `proof_pass` true only when spec, quality and
tester all passed at `proof_sha`. Use the live PR for `head`, `pr_state`
and `review_decision`. Keep `original_reviewers` for re-requests and use
`requested_reviewers` for live pending user requests.

Run these commands from the LSTM skill directory or use the installed skill's
absolute script path. Set `ACTION_STATE` to the path of `review-actions.json`.

```bash
python3 scripts/review-actions.py "$ACTION_STATE"
```

## Complete proved review actions

After confirming replies, the summary and resolutions of fixed conversations,
capture a whole-PR snapshot. Use it even for a run triggered by one review.
Set `FEEDBACK_SNAPSHOT` to a file under the LSTM state directory.

```bash
python3 scripts/review-actions.py --snapshot --repo "$REPO" --pr "$PR" > "$FEEDBACK_SNAPSHOT"
```

Audit the snapshot's PR description, review bodies, inline threads and PR issue comments for
remaining actionable feedback, explicit holds and sign-offs. Reconcile the
recorded per-review proof with the actual review text and inline feedback.
Set `addressed_review_ids` only for reviews whose entire feedback is proved
fixed at `proof_sha`. A skipped, disputed or unresolved finding does not
qualify. List reviews with pending human approval in `protected_review_ids`.
The same pending approval also holds readiness when requested outside a review.

Add these fields to the action state. Copy `feedback_digest` from the audited
snapshot. Complete the readiness fields only with current evidence. An omitted
readiness field holds readiness and label cleanup, while proved reviews remain
eligible for dismissal.

```json
{
  "feedback_digest": "digest from the audited snapshot",
  "protected_review_ids": [],
  "readiness": {
    "remaining_feedback": [],
    "signoff_pending": false,
    "release_blockers": [],
    "gates_pass": true,
    "release_label_actor": null,
    "release_label_event_id": null
  }
}
```

- List actionable body, inline and top-level feedback that still needs work
  in `remaining_feedback`. Include pending feedback actions such as an
  unconfirmed summary or resolution. Set `signoff_pending` to false only
  when no explicit human sign-off is outstanding. A routine re-review request
  or GitHub's `REVIEW_REQUIRED` can coexist with ready for review.
- List open or unverified release blockers in `release_blockers`, including
  explicit draft holds. For Charlie's `release-blocker`, verify the expected
  release review bot from the repository's policy or GitHub metadata. Compare
  that login to the actor of the current label application. Map its High/Critical
  findings to fixes proved on `proof_sha`. Record the evidence, expected bot
  login and integer `release_label_event.id` only when every represented
  finding is fixed. Leave both label fields null when the label is absent.
- Set `gates_pass` only after verifying applicable repository CI, QA and
  release policies for the tested head. Record links and any verified
  out-of-scope checks beside the state. An empty hosted rollup does not prove
  that checks expected by repository policy ran.

Set `DISMISS_REASON` to an English message citing the fix SHA, proof and
summary URL. Run completion before refreshing reviewer requests.

```bash
python3 scripts/review-actions.py "$ACTION_STATE" --complete \
  --repo "$REPO" --pr "$PR" --message "$DISMISS_REASON"
```

The command refreshes fully paginated feedback and the open PR head before
mutations. It PUTs only eligible review IDs to `/dismissals` and confirms each
by exact-ID readback. An unrelated active change request never holds a proved
dismissal. It does hold readiness, along with unresolved threads, unverified
gates and other recorded holds. Check the returned active review IDs against
per-review coverage and report why each remains.

With no holds, the command checks live required CI and marks an open draft
ready. It reads back readiness before removing a verified Charlie label and
reads back label absence. The writes are separate GitHub operations. If the
label write fails, report the confirmed ready state and pending label removal.
If either step was already applied, retry reconciles live state without
repeating it. A failed dismissal is pending and does not stop unrelated
eligible dismissals. Report the JSON `holds` and `pending` fields even on
exit 2. Keep proof for retry on the same head. If head or feedback changed,
return to verify and reassess coverage before writing again.

The existing single-review `--dismiss REVIEW_ID` command is available for
explicit recovery of a proved review. Normal reply uses `--complete`.

## Re-request after changes, unless approved

Refresh reviews and `reviewDecision` after dismissal. Recompute the action plan.
Only request when code changed, prove passed, neither the original reviewer's
latest decisive state nor overall reviewDecision is APPROVED, and no request is
already pending. Recheck the live PR head before each request. On resume also
check the reviewer+SHA request ledger.

```bash
gh api -X POST "repos/$REPO/pulls/$PR/requested_reviewers"   -f "reviewers[]=$LOGIN"
```

Record failures and leave them pending; do not repeatedly notify or claim success.
Do not send a new request for a skip-only run or for an approved reviewer.

## Summary idempotency

Use `<!-- bulma-lstm: sha=<full SHA> comments=<hash of sorted analyzed IDs> -->`
in the COMMENT summary. Search existing review bodies and issue comments before
POST on resume or uncertain network failure. Reuse the existing summary URL.
Do not use this marker to skip missing per-comment replies or resolutions.
