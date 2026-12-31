# 2. State → pass decision

```bash
gh pr view "$PR" --repo "$REPO" --json number,title,body,state,isDraft,mergeStateStatus,headRefOid,baseRefName,baseRefOid,headRefName,reviewDecision,latestReviews,additions,deletions,changedFiles
```

Run [PREFLIGHT.md](../references/PREFLIGHT.md), then read our latest artifact
for pass selection and the gate's separate `prior_code_review` for finding
history. The latter names the SHA, URL, pass and open keys of our latest code
review, even if it was dismissed or followed by a pre-diff defer. Use its
cached body and inline comments to recover each finding and its evidence.
Filter by `$ME` only for our ledger. Keep room evidence from all authors.

```
<!-- bulma-review: v=1 pass=deep|light|none sha=<sha> blockers=<n> majors=<n> mediums=<n> reason=<slug>
     open=<path>:<line>:<slug>|<path>:<line>:<slug> risk=low|high critic=skip|ran|failed
     round=<n> first=<sha> preflight=1 policy=2 -->
```

`round=` counts my REQUEST_CHANGES artifacts on this PR, this one included
(`0` when this artifact is not a change request and none came before).
`first=` is the head SHA of my first deep pass on this PR. A marker without
these fields counts its REQUEST_CHANGES reviews
from the review list and takes `first=` from the oldest `pass=deep` marker.

`reason=` carries the DEFER reason (`ci_red`, `ci_unknown`, `draft`,
`conflict`, `review_pending`, `review_context_unknown`) on every DEFER. There
is no COMMENT review verdict; older COMMENT markers are read as withdrawn.

`pass=none` means the run stopped at a §3 gate and **read no code**. Any decision
below that leads to APPROVE must check for a `pass=deep|light` marker first.

`open=` lists every **blocker, major and medium** published by that run, `-`
when none. Nits are said once and never carried. Re-verify each entry in the
prior code review during both deep and light passes (§4.2). A draft, conflict,
other pre-diff gate, or dismissal supplies no evidence that a finding was fixed.
Slugs are short kebab-case labels of the finding title. Acceptance mediums use
`acceptance:<criterion-slug>` instead of a code location. Older markers without
`mediums=` mean zero mediums; all new markers include the count.

A review under an older policy still supplies history and carry-forward
evidence. It cannot supply a reusable verdict. Use the preflight
`same_head_verdict` URL for same-head reuse, then apply the current evidence and
context checks. A same-head review without current policy provenance needs
a fresh pass.
Missing `preflight=1` or retained one-hop evidence cannot qualify for skip or
promotion. Run a fresh deep pass under the new rules, preserving prior findings.
`preflight=1` identifies this protocol; it does not mean the gates passed.

| Last artifact | Decision |
|---|---|
| none | **deep** |
| `prior_code_review.open` contains an acceptance key | recheck PR evidence and waivers even on an unchanged SHA before skip; changed evidence needs a fresh verdict, APPROVE after our change request still requires deep |
| `sha == headRefOid`, eligible `same_head_verdict`, no gate or evidence change | **skip** — post nothing, report in chat |
| `sha == headRefOid`, DEFERRED `policy=2`, `pass=deep\|light`, `reason=ci*` or `review_pending`, that gate now clear (CI green or `out_of_scope`; the change request approved or dismissed), `blockers=0 majors=0 mediums=0` | **promote** — §8.1, refresh case evidence |
| `sha == headRefOid`, COMMENTED (any reason, older runs) | **deep** — a COMMENT is not a verdict. Post one |
| `sha == headRefOid`, DEFERRED `pass=none` `reason=ci_pending`, CI still pending | **wait_ci** — [LOOP.md](../LOOP.md). No new comment. |
| `sha == headRefOid`, DEFERRED `pass=none` (gate), the gated condition is gone | **deep** — nothing was reviewed yet |
| `sha == headRefOid`, legacy DEFERRED `reason=acceptance_pending` | Run a normal code review under the current policy. Recheck the requirement, stage and evidence, and carry forward open findings. |
| `sha == headRefOid`, DEFERRED `policy=2`, the gated condition still holds (not `ci_pending`, not `review_context`, not `review_context_unknown`) | **skip** — report the same reason in chat, post nothing |
| `sha == headRefOid`, DEFERRED with `reason=uncertainty`, `coverage`, `critic_failed` or `head_changed` (withdrawn) | **deep** — re-review and post a code verdict |
| `sha == headRefOid`, DEFERRED `reason=review_context` or `review_context_unknown` | **deep** — that defer skipped the diff. Review it |
| `sha != headRefOid`, latest marker `pass=none` | **deep** on the full diff; use any earlier code review for carry-forward |
| any `sha`, my last change request (including a dismissed code review with open findings), or a DEFER/COMMENT with `reason=coverage\|uncertainty\|critic_failed`, with no deep pass of mine after it | **deep** on the full PR diff, carry-forward still applies |
| `sha != headRefOid`, prior marker `pass=deep\|light`, same content (§Rebase only) | **rebase** — re-verify the ledger, no new diff review |
| `sha != headRefOid`, prior marker `pass=deep\|light` | **light** on `sha..headRefOid` |

A second DEFER for a reason already posted under this policy on the same SHA with unchanged evidence is a duplicate artifact:
skip and report in chat instead. `ci_pending` is never posted; that path is wait_ci.

## Complete coverage requested by the host

After same-head skip, wait and promotion checks, use the planner's verified
scope for any admitted diff review. It replaces the table's deep/light choice.
Run it in the pinned checkout after the preflight snapshot and Phase 1:

```bash
python3 scripts/batch-plan.py plan --dir "$REVIEW_DIR" --full-coverage \
  --checkout "$CHECKOUT" --me "$ME"
```

- First review, new evidence that requires a review on the same head, an
  unverified prior review, missing history, rewritten history or a different
  merge base → **deep** over the entire pinned PR diff.
- A different head descending from the last verified code-review head on
  the same merge base → **light**, covering every file and hunk from that
  SHA to the pinned head. This includes follow-ups to our change requests.
- Gate-only deferrals never advance the baseline. Dismissal preserves review
  coverage and findings. Reuse a verified decisive artifact for an ordinary
  repeat request on the same live head.

The planner uses scope markers from our own completed reviews. For a
pre-scope deep review, supply `--prior-dir` if its archive contains
`verified-review.json`, the pinned snapshot and complete full-coverage
batches. The planner matches the archive to the exact prior artifact. Supply
the same archive to the publish gate. If Git objects are missing, fetch the
exact head and base SHAs and retry before settling on full coverage.

Record the planner's marker fields and complete [all planned batches](batches.md).
Follow affected callers and contracts at the pinned head, including unchanged
files, and re-verify all prior material findings. An exact-head clean scoped
deferral can promote under the usual live gates and case-evidence refresh.

## Default deep/light selection

A light pass only reads the delta, so it can only keep an approval-shaped
verdict that was already APPROVE. Whatever the earlier deep pass missed is
never looked at again unless the flip back to APPROVE reruns Phases 5–6 on the
full diff. `gate.py` enforces this from the markers.

If my approval stands on an older SHA, leave it in place through this pass.
Dismiss it only after REQUEST_CHANGES for a code defect on the new head
([PREFLIGHT.md](../references/PREFLIGHT.md) §Retire my stale approval).

Skip output is chat-only: state the reason and the SHA. Do not touch the PR.
If another reviewer has an open change request, do not skip. Review the code:
REQUEST_CHANGES for a proven blocker or major, otherwise DEFER `reason=review_pending`.
A dismissed change request is not open. Reevaluate
`review_context`, `review_context_unknown`, and `head_changed` deferrals on
every run. A prior `reason=human_signoff` is withdrawn: do not skip on it.
Use the current preflight result to decide whether the earlier concern still
blocks approval. Promotion always re-runs the full preflight, including the sensitive-path
list and CI evidence. The sensitive-path list stays in the private job report.
When reusing prior test analysis, refresh its case evidence as described in
[PREFLIGHT.md](../references/PREFLIGHT.md#case-level-ci-evidence), including for
light passes, rebases and promotions.

## Rebase only

A rebase or a merge from the base moves the head without changing what the
PR does. Compare the PR's own change at both SHAs, each against its own
merge base:

```bash
pid() { git diff "$(git merge-base "origin/$BASE" "$1")" "$1" | git patch-id --stable | cut -d' ' -f1; }
[ "$(pid "$PRIOR_SHA")" = "$(pid "$HEAD_SHA")" ] && echo same
```

Fetch both commits into the review checkout first. Equal ids mean the same
content. Then:

- Re-verify every `open=` entry at the new head, as §4.2 carry-forward does.
- Limit further reads to the failure-case evidence refresh in preflight.
- Run the full preflight again. CI must have run on the new head, because a
  new base can still break the build.
- Prior APPROVE with a clean ledger → APPROVE, first line "Rebase only, same
  change as <sha7>." Prior REQUEST_CHANGES → the carried findings decide, and
  invariant 19 still applies.
- Marker `pass=light reason=rebase`, `blockers`/`majors`/`mediums`/`open` from the
  re-verified ledger.

Different ids, a missing prior SHA, or a failed command → **light** or
**deep** as the table says. Never guess "rebase only" from commit messages.

## Convergence

Two agents can trade fixes and reviews for many rounds when every deep pass
finds something new in code that was there from the start. That costs a
commit and a review per round and teaches the author nothing.

Before reviewing a new head, use the previous code review to map the fix and
its callers. Read the delta from that SHA to the pinned head, then complete the
selected pass. With complete coverage, finish every batch in the verified scope.
Use the full diff to check the PR's contract, including the affected rollout,
retry and negative paths where they apply.

For each material finding, compare the actual trigger and affected behavior
against the prior reviewed SHA and, when needed, an earlier reviewed SHA:

- A published issue that still reproduces is carried. Keep its key if the
  anchor moves or its manifestation changes. Mention what the fix addressed
  and what still fails.
- If the same problem was reachable on an earlier reviewed SHA but absent from
  our published findings, say it was missed and cite that SHA.
- If the behavior first became reachable or worsened after the last reviewed
  SHA, cite the causal change. An unchanged finding location can still have
  a new caller or a changed contract.
- If the older behavior cannot be established, record that limit. A diff
  anchor, renamed file, first-pass SHA, or review count alone does not prove
  when the problem began.

This history does not change severity. Apply the standard comparison against
the PR base for defects that predate the PR itself. Recheck mandatory evidence
on each pass. Keep `round` and `first` as history in the marker. When the same
area keeps breaking, explain the common cause once in the summary.

## Retained analysis from pending CI

Before selecting a new pass, refresh preflight and `CONTEXT.json` in `review_dir`.
This context contains the current tracker acceptance criteria and content hashes
of every repository rule file used by the review. Refresh those sources, not a
copy of the old context. Missing tracker/rule evidence invalidates reuse.
Run `scripts/snapshot.py check --dir "$REVIEW_DIR" --context "$REVIEW_DIR/CONTEXT.json"`.
Success reuses only completed code analysis, including carried findings and
coverage. Refresh case evidence before resuming at verdict with live CI and
room evidence. The retained pass must meet the chosen deep/light policy. In
complete coverage mode, keep its batch and carry-forward evidence for the
publish gate, which checks the prior review again. A changed head, base, PR
text, context, policy or artifact invalidates the cache. Never turn an
unfinished review into a completed analysis just to save work.
