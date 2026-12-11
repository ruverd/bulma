# 4. Fetch — patches first, file bodies later

Failing and pending build/test names come from `actions.json` in the
snapshot (`gh run list` / `gh run view`), not from `gh pr checks`.
When a run failed and the review needs the failing step:

```bash
gh run view "$RUN_ID" -R "$REPO" --log-failed
```

Do not Read product files until Phase 1 has written `AC.md`.

## 4.0 Patches and file list

Write both under `$BULMA_ROOT/.bulma-code-review/`:

- `PATCH.diff` — the unified diff this pass will bind against
- `FILES.txt` — one changed path per line

**Deep** — full PR diff: copy `PR_PATCH.diff` from the collected snapshot
([PREFLIGHT.md](../references/PREFLIGHT.md)). Do not call `gh pr diff`; GitHub
refuses diffs over 20,000 lines or 300 files with HTTP 406, and the snapshot
already fell back to a local `git diff base...head` for those.

Save the full PR path list as `PR_FILES.txt` for the sensitive-path list in
[PREFLIGHT.md](../references/PREFLIGHT.md). That list stays in the private job
report. Use paginated
`gh api "repos/$REPO/pulls/$PR/files?per_page=100" --paginate`, including
`previous_filename` for renames. Incomplete file evidence blocks approval.

In the [complete-coverage workflow](pass_decision.md#complete-coverage-requested-by-the-host),
the planner writes both pass files and selects full or delta coverage.
Default **light** starts from the incremental diff between exact commits:

```bash
git diff "$OLD_SHA..$HEAD_SHA"
```

Fetch the exact commits into the review checkout first. Save the unified diff
as `PATCH.diff` and its changed paths as `FILES.txt`. Missing old SHA or a
force-push/rebase → full PR diff and **deep** pass, noting `stale_base` in chat,
unless [pass_decision.md](pass_decision.md) §Rebase only proved the same content.
A prior REQUEST_CHANGES, or DEFER/COMMENT `coverage|uncertainty|critic_failed` (older runs), of mine
also forces the full PR diff and a deep pass
([pass_decision.md](pass_decision.md)).
Read source from `HEAD_SHA`, never from a moving branch or unrelated checkout.
Verify the PR head before and after fetching its diff; retry if it moved.

## 4.1 Risk

```bash
python3 scripts/classify-risk.py --files-from FILES.txt --patch PATCH.diff \
  --changed-files "$CHANGED_FILES" --churn "$((ADDITIONS + DELETIONS))"
```

`$CHANGED_FILES`, `$ADDITIONS`, `$DELETIONS` come from the §2 `gh pr view`
payload. `scripts/` sits next to this skill's `SKILL.md`. Print `high` or
`low`. Write that value to STATE `risk`. Risk controls the depth of
[behavior checks](review.md#phase-9d--behavior-checks-across-files) and high
risk enables the [critic](critic.md). The pinned snapshot records the
whole-diff risk.

Do not guess risk. Do not skip the script.
In complete coverage mode, use the planner's risk. It checks the selected
patch and preserves high risk on the full PR.

## 4.2 Carry-forward — after Phase 1

Re-verify every entry in `prior_code_review.open` before this run can publish.
Use the published review and its inline threads for evidence. These reads are
outside the light file cap. Each re-read path is a `--allow-path` for
bind-findings.py. Include the re-verified entries when consolidating the full
pass or the batch results.

| Entry | Action |
|---|---|
| `acceptance:<criterion-slug>` | recheck the linked criterion and current PR evidence; close only when results exist or an explicit accepted waiver is recorded |
| its file appears in the incremental diff | re-verify against the new code |
| its file is untouched | `Read` that file at the head SHA and re-verify |
| still reproduces | re-publish it, same severity, suffixed `carried from <sha7>` |
| no longer reproduces | drop it in silence |
| its file was deleted, or the code it pointed at is gone | drop it in silence |

An author reply, a comment, or a pushed commit is **not** evidence that a carried
finding was fixed. Only the code at the head SHA is, except acceptance findings,
which require the specified results or an explicit accepted waiver. A run that cannot re-verify
an entry (file unreadable, cap exhausted) treats it as unresolved and keeps it.

With complete coverage, record the revalidation in `carry-forward.json`
when the prior artifact has open keys. Set `head` to the pinned SHA and
`review` to the prior artifact URL from the planner. Under `findings`,
include one entry keyed by each prior open key with `status` (`carried` or
`closed`) and `evidence` naming exact-head code or accepted evidence and
the observed behavior. Keep each carried key in the publication marker,
with the original severity even if its anchor moved. Use private evidence
to explain each closure.

A reply that disputes the finding is different from a reply that claims a fix.
When the author says why it is not a bug ("the caller already filters nulls",
"intentional, see the spec"), test that reason as the finding's `refutation`
against the head SHA. It holds → drop the entry and resolve my thread. It does
not hold → carry the entry and answer the reason in one sentence with the
`path:line` that disproves it. Never carry an entry without engaging the reason.

## 4.3 Product-file Read — after Phase 1

**Deep** — run `scripts/batch-plan.py plan` first. When it says
`"batched": true`, follow [batches.md](batches.md) instead of this section.
For an explicit host requirement to cover the whole diff, run the plan with
`--full-coverage` and use its file and hunk ledger.
Otherwise `Read` each changed file in full, highest churn first, up to the cap.

**Light** — do not Read whole files except §4.2 and up to 4 files to confirm a
suspicion.
