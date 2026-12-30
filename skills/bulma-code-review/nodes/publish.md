# 9. Publish — one artifact, fixed template

While preparing the artifact, check confirmed findings in the bound ledger
for verified recurrence. Follow [Find existing bad examples](../../bulma-bus/FEEDBACK.md#find-existing-bad-examples)
on the checked head. If it identifies a verified example related to an
existing finding, recommend the correction there in one optional sentence.
Keep any verified follow-up outside that correction in the private report.
This lookup does not change the bound finding, severity, verdict or artifact
count.

Run [PREFLIGHT.md](../references/PREFLIGHT.md) immediately before POST, including
promotion and any retry that could write. A changed head returns to review; refresh room and
CI evidence too. Use the same checked SHA in `commit_id`, STATE and the marker.
Never approve while body or inline comments raise a Critical/High.
Pending CI returns to **wait_ci** without POST, even with findings or `--force`.
A manually reviewed draft still receives a `reason=draft` deferral with the
actual completed pass if it remains a draft at publication. Check the live
draft state before posting.
A retained analysis is never approval authorization; preflight and gate.py still run.
For every deep or light pass, keep `behavior-checks.json` alongside the
bound ledger. The review payload gate verifies the recorded head, cases,
and linkage to material findings. Complete missing review work before
reporting a verdict or a `review_pending` deferral.

### Review (APPROVE / REQUEST_CHANGES)

One atomic call. Put every material finding from the final bound ledger in
the body. Findings with valid patch anchors can also get inline comments.

Use `scripts/publish.py` for both verdicts and Deferred comments. The exact
payload must pass `gate.py` before publication.

```bash
PAYLOAD=$(mktemp /tmp/bulma-review-XXXX.json)   # session scratchpad if one is set
# {"commit_id","event":"APPROVE|REQUEST_CHANGES","body":"...","comments":[{"path","line","side":"RIGHT","body"}]}
python3 scripts/publish.py --repo "$REPO" --pr "$PR" --dir "$REVIEW_DIR" \
  --payload "$PAYLOAD" --me "$ME" --head "$HEAD_SHA" --ledger "$REVIEW_DIR/bound.json"
```

In the complete-coverage workflow, add `--checkout "$CHECKOUT"` to the command
and pass the same `--prior-dir` used for legacy adoption, if applicable.
Copy the planner's `review_scope`, `diff_base` and `from` marker fields
verbatim, along with the selected pass and risk. The gate recomputes
the scope from the live snapshot and review history, checks every planned
hunk and validates carry-forward evidence. A clean same-head promotion
keeps the scoped deferral's marker fields and uses the current preflight
and retained behavior checks.

There are three verdicts: APPROVE, REQUEST_CHANGES (reviews) and DEFER (an
issue comment, below). The gate rejects a `COMMENT` event. Another bot's
approval on the head does not change an APPROVE.

| Gate exit | Next |
|---|---|
| 0 | posted; post-verify below |
| 1 | nothing posted yet. Each `BLOCKED` line is a real approval block. Do not dismiss my standing approval. A code defect still posts REQUEST_CHANGES. A draft, conflict, or red CI DEFERS. Template, marker or deep-pass lines are mine to fix before re-running the gate. Never fall back to COMMENT. Record STATE `gate=blocked` |
| 4 | nothing posted yet. Another reviewer's change request (not dismissed) or blocking review concern is open. Post the same body as a DEFER issue comment, header `## ⏸️ Deferred: <repo>#<pr>`, marker `reason=review_pending` and the reviewed `pass=`. Link their review. Say the diff was reviewed and found clean. Do not dismiss my approval |
| 5 | nothing posted yet. CI or evidence could not be read. Post a DEFER issue comment, marker `reason=ci_unknown`, CI cell `not verified (tooling)`. Put every other gate line in the private job report, not on the PR. Do not dismiss my approval |

For REQUEST_CHANGES, copy each final ledger title in bold into its own
numbered body entry, including acceptance findings. The gate checks these
titles, the severity totals and the number of unique `open=` keys against
the ledger. Fix a missing entry in the same payload before posting. Keep the
summary concise so there is room for all material findings in the body.

`422` means an invalid position and kills the whole review atomically. Retry
**once** with `comments: []` and all findings in the body, then record
`inline_failed` in the chat summary. No further retries.
Re-run preflight and the gate before that retry and preserve severity/verdict. Do not retry
an ambiguous network failure until checking whether the review was created.

### Body template — identical for all verdicts, only the header changes

Section order is fixed. The words inside are Voice, not labels pasted as the comment.

The `Model` row is optional: include only executing reviewer identities supported
by runtime/system evidence for this pass. Omit unknown/undefined/null values and
ambiguous aliases; omit the row entirely when none are known. Never publish
reasoning effort. Apply this to APPROVE, REQUEST_CHANGES, DEFER, dry-run and
`422` retries. For retained analysis, preserve each known contributing reviewer
with its role. A critic or publisher does not replace the verdict reviewer.
Keep all findings and verdicts even when attribution is omitted. Escape Markdown
delimiters and newlines. See [PR attribution](../../bulma-host/PR_ATTRIBUTION.md)
for the shared known-only formatter and identity provenance rules.

```markdown
## ❌ Changes requested: <repo>#<pr>

1 blocker, 2 majors and 1 medium. The seat picker has an unchecked seat cap and a retry-state defect.

| | |
|---|---|
| Model | <reviewer_model> |
| Reviewed head | <full reviewed_sha> |
| Pass | deep, 1st review (very large PR: `deep, batched (N batches)`) |
| CI | green on <sha>, <run links>; not run: PRs into `<base>` do not trigger build or test workflows; CI did not run; or not verified (tooling) |
| Review context | clear (optionally link non-blocking notes), or linked blocking concerns |
| Coverage | 12 of 12 changed files |
| Findings | 1 blocker · 2 majors · 1 medium |
| Acceptance | 1 done · 1 missing |
| Merge guidance | Hold merge until the required mutation-red results or an accepted waiver are recorded. |
| Review focus | `src/x.ts:30-60` seat cap rules; the rest is mechanical |

### 🛑 Blockers
1. `src/x.ts:42`. **Retry keeps the old count.** If the user retries after a failure, `attempts` still has the old number and the cap never fires. Reset it before the new run.

### ⚠️ Majors
1. `src/y.ts:10`. **Empty list has no test.** Add one that asserts the empty state.
2. `src/a.ts:42`. **Seat cap is not checked again before the write.** Validate there. _(still open from 9b2f1ac)_

### ⚠️ Mediums
1. **Required mutation-red results are absent.** [Acceptance criterion](https://example.com/ticket). Add the three failing test names and results, or an accepted waiver.

### 🔎 Not verified
- api-v2's response to a duplicate submit was not readable from here. I assumed a 409; without it this path double-writes.

<details><summary>Nits (skip these if you want)</summary>

- `src/y.test.ts:14`. The test name should start with `should`.
</details>

<details><summary>Coverage</summary>

| File | Checked |
|---|---|
| `src/x.ts` | logic, contract, tests |
</details>

<details><summary>Acceptance</summary>

| Criterion | Status |
|---|---|
| User can retry after a failure | done |
| Seat cap is enforced on the write | missing |
</details>

<details><summary>Skipped axes</summary>

- Perf. No render, query or effect change in the diff.
</details>

<!-- bulma-review: v=1 pass=deep sha=<full reviewed_sha> blockers=1 majors=2 mediums=1 reason=-
     open=acceptance:mutation-red-results|src/x.ts:42:unreset-retry-count|src/y.ts:10:missing-empty-list-test|src/a.ts:42:seat-cap-not-rechecked
     risk=low critic=skip round=1 first=<full reviewed_sha> preflight=1 policy=2 -->
```

The line under the header starts with the count: "1 blocker, 2 majors and 1 medium.",
"Nothing to fix." on a clean APPROVE, or the DEFER reason. Then one sentence
on what the findings have in common. A reader who stops after that line knows
whether there is work to do.

`Review focus` names the one to three hunks where judgement adds
the most: product intent, a pattern others will copy, a risky rule, taste in
UI. Everything else the checks above already covered. Write "spot check" when
nothing stands out, and never use it to repeat a finding.

The marker is written on **every** artifact, including gate DEFERs (`pass=none`,
`open=-`). Without it the next run loses the ledger and re-reviews from scratch.

Headers: `## ✅ Approved: <repo>#<pr>`, `## ❌ Changes requested: <repo>#<pr>`,
`## ⏸️ Deferred: <repo>#<pr>`. There is no other header; "Reviewed, no
blockers" is not a verdict. The table rows `Reviewed head`, `CI`, `Review context`, and `Coverage` are
required on every review body. `Model` is optional and known-only; `gate.py`
rejects empty/unknown attribution and any `Reasoning effort` row. There is no Human sign-off row. Findings in the bind `body` bucket
name both where the break surfaces and the changed hunk that causes it. Sections with no content are omitted. Omit
Acceptance when `AC.md` is `none`. Add Merge guidance when a requirement keeps
the PR from merging. For verified missing pre-merge evidence, start the row
with `Hold merge` and state what clears the hold. Keep applicable QA and human
approvals visible in that guidance. Inline findings still appear in the body
list so the summary stands alone. Acceptance findings use the linked criterion
and evidence instead of a code location. Do not print `axis` labels on the PR; the
Acceptance table is the spec report, and a standards finding already quotes
the rule.

### Inline comment — one shape only

Two to four sentences. First line is the severity and the break. Then when it
happens and what to change. No `Trigger:` / `Fix:` labels on the PR.

For confirmed behavior defects in either inline or body findings, evaluate
[executable prevention](../../bulma-bus/FEEDBACK.md#make-a-confirmed-fix-executable).
When a feasible CI check would catch the trigger and coverage is missing,
include one concrete regression suggestion in the fix, with the input and
expected result. Phrase it as a recommendation in the existing finding.
Keep the defect's severity and verdict based on current evidence. An optional
prevention suggestion does not create a separate finding or approval gate.

```markdown
🛑 **Blocker.** `send` gets null.

On first render `user.email` is still undefined, and this calls `send` anyway. Guard before the call and add a render test that asserts `send` is not called until the email loads.
```

`⚠️ **Major.**` for majors; `⚠️ **Medium.**` for mediums. Acceptance findings belong in the body, with the required stage, criterion source and missing evidence instead of a fake code line. Include their stable `acceptance:<criterion-slug>` key in marker `open=`. No praise. No questions. No list of other ways to
fix it.

A finding with `instances` names the pattern and ends with "Same in" plus the
other `path:line` entries. The fix sentence covers all of them:

```markdown
⚠️ **Major.** `limit` from the query string is never bounded.

A caller can send `limit=100000` and the handler loads every row. Clamp it at the schema. Same in `src/routes/teams.ts:41` and `src/routes/users.ts:57`.
```

### DEFER — issue comment, never a review

Use the same scope arguments with `publish.py --defer-body` after a completed
scoped review. A pre-diff deferral uses `pass=none` without scope marker fields.

```bash
BODY=$(mktemp /tmp/bulma-defer-XXXX.md)
python3 scripts/publish.py --repo "$REPO" --pr "$PR" --dir "$REVIEW_DIR" \
  --defer-body "$BODY" --me "$ME" --head "$HEAD_SHA" --ledger "$REVIEW_DIR/bound.json"
```

Same template. A DEFER does not dismiss my standing approval
([PREFLIGHT.md](../references/PREFLIGHT.md) §Retire my stale approval). The marker carries the reason
(`reason=ci_red`, `reason=draft`, ...). A DEFER is only for CI red, pending or
unknown, draft, merge conflict, another reviewer's open (not dismissed)
change request or evidence-backed blocking concern. Report any outstanding
acceptance evidence with the verdict and keep the merge hold in Merge guidance.
Coverage, critic failure, a moved head and
uncertainties never DEFER and never post a COMMENT review. The line under the header is a sentence, not a status code.
For pre-review `ci_red`, state the outcome explicitly, for example
"Code review was skipped because the required lint check failed." Use
"was cancelled" when GitHub recorded a cancellation. For a pre-review
`draft` deferral, say "Code review was skipped because this pull request
is a draft." If GitHub reports it ready before publication, return to
admission on the live head. Never
write `I did not inspect the diff` for an open change request or a tooling
error: those DEFERS come after the diff was reviewed. Under `### ❓ Open`, name the reason: failing
checks with log links (max 8), the draft or conflict, the files you could not
Never call `gh pr review` on a DEFER.

### Rate limits and recovery

The publisher tries REST first. It uses GraphQL for a verified primary REST
quota rejection only, after verifying the live PR, posting account and
GraphQL quota. A secondary limit returns the failure and any `Retry-After`.
The normal preflight and publication gate apply on both paths.

Keep `$BULMA_HOME/github-publications.sqlite3` on the persistent review host
and shared across its review workers. It reserves each publication before
the first write. If the result is ambiguous, a retry of the same publication
only looks for the exact saved artifact on GitHub. If the artifact is still
unconfirmed, retain the reservation and report the publication as unverified.
Do not send directly or clear a reservation because of a timeout.

### Post-verify

Read the posted ID, URL, author and saved body from the JSON receipt.
For reviews, compare the receipt's `commit_id` to `reviewed_sha`. Check the
live head with `gh pr view "$PR" --repo "$REPO" --json headRefOid --jq .headRefOid`.
A concurrent push makes the review stale. Report it in the private job report
and review the new head. Do not dismiss the approval unless that review posts
REQUEST_CHANGES for a code defect.

Verify both attribution rows in the saved body before reporting the publication
complete. Repair missing or incorrect attribution on the existing artifact.
For DEFER, report the comment URL. For `--dry-run`, print the payload and label
the chat summary `DRY-RUN`.
