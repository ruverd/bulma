# 6. Severity

| Tier | Meaning | Effect |
|---|---|---|
| **blocker** | proven defect, security flaw, broken contract (a reachable caller crashes, writes wrong data or loses data), data loss; request body written into role, tenant, price, or flag/permission | REQUEST_CHANGES |
| **major** | closed list only: new logic without a test; swallowed error or silent catch or masking fallback; missing error or loading state on a new data flow; `any` or cast that erases a real check; documented repo rule broken; a new helper, hook, query or component that duplicates an existing one (existing `path:line` named, same inputs and outputs); contract change whose unhandled callers degrade without a crash or bad write (wrong empty state, missing field); a new special-case branch bolted onto an unrelated flow (concrete path and trigger); user input concatenated into SQL, HTML, shell, or href; broad catch, or `?.` skipping a required operation | REQUEST_CHANGES |
| **medium** | a demonstrated issue below Major, or verified missing mandatory acceptance evidence | report in the review and carry forward |
| **low / nit** | everything else, including the reviewer preferences below | collapsed Nits block, max 5, never blocks |

Introduced or worsened by this PR, wherever it surfaces. A break in an
unchanged caller or test counts when a changed hunk causes it (`cause_path`).
Pre-existing problems the PR merely touches are nits. A defect reachable when
a flag is on keeps its severity.

### Acceptance evidence

Existing blocker/major definitions take precedence; missing evidence never downgrades a proven code defect.

Quote the exact requirement and source, verify the missing result on the
reviewed head, and record its required stage. For evidence explicitly required
before merge, keep the Medium finding and DEFER `reason=acceptance_pending`
when there is no proven Blocker/Major. Include the requirement, source and
missing evidence in the body. Validation required after deployment remains due
at that stage and allows APPROVE if all pre-merge gates pass. Close a prior
finding when matching evidence or an accepted waiver is present. Optional
evidence stays advisory. Establish the requirement and omission before
classifying an evidence gap.

### Reviewer preferences — always nits

Personal standards, not repo rules. They are worth saying once and never worth
blocking a merge over. A preference stated in the repo's `CLAUDE.md` stops being a
preference and becomes a **major** under §6 instead.

- `it(...)` descriptions start with `should`
- names spelled out, not abbreviated — `knowledgeCheck`, never `kc`
- a file this PR pushed from under 1000 lines to 1000 or more
- at most one code-judo nit: name the layer, branch, or helper to delete
- new validation covered only by a happy-path test
- a comment this PR added or changed that contradicts the code, or only restates it
- a new nested ternary, or new nesting an early return would flatten
- a new optional-field bag that admits illegal combinations (no `as`/`!` in the diff)

Always silent, not even a nit: a missing release-notes or root changelog entry
when no repo rule file requires one.

A preference with no `path:line` in the diff is dropped, like any other nit.

## 7. Coverage — required before APPROVE

One row per changed file with what was verified. Silence is not evidence. A file
left unverified because of a cap blocks APPROVE. Re-run the missing batches
once. Still incomplete: REQUEST_CHANGES when the ledger has a proven blocker or major,
otherwise post nothing this run and report the uncovered files in chat. Never
a COMMENT review and never a DEFER.
A very large PR is batched ([batches.md](batches.md)) before this rule
applies; coverage counts the merged rows from every batch.

## 8. Verdict

Refresh [PREFLIGHT.md](../references/PREFLIGHT.md). Reaching this section does
not prove that earlier CI or review-context evidence is still current.

Pending CI is checked before selecting a publication verdict, including REQUEST_CHANGES.

Apply [pass_decision.md](pass_decision.md) §Convergence on re-review.

Carried findings that still reproduce (§4.2) count exactly like new ones. APPROVE
requires zero surviving blockers and majors, new **and** carried. Publish
Medium and Low findings with the verdict. Evidence and severity are separate
inputs: a verified pre-merge requirement can defer even with green CI.

**Three verdicts only: APPROVE, REQUEST_CHANGES, DEFER.** A `COMMENT` review
("Reviewed, no blockers") is never a verdict. REQUEST_CHANGES requires a blocker or major with demonstrated impact. APPROVE
when findings are advisory and all approval gates pass. **DEFER is
only for:** CI red, pending past the loop, or unreadable; draft; merge
conflict; missing explicitly required pre-merge evidence; another reviewer's open change request or blocking review concern. A change
request that someone dismissed is no longer open: it does not block and does
not DEFER, whoever dismissed it.

| Findings | Verdict |
|---|---|
| ≥1 blocker (new or carried) | **REQUEST_CHANGES** |
| ≥1 major (new or carried), 0 blocker | **REQUEST_CHANGES** |
| Missing explicitly required pre-merge evidence, 0 blocker/major | **DEFER** `reason=acceptance_pending`, quote the requirement, link its source and name the missing result |
| Medium or Low only, all pre-merge gates pass | **APPROVE**, report the findings and any post-deploy gate |
| clean, another reviewer's active change request or a blocking review concern is open | **DEFER** `reason=review_pending`, link it. The diff was reviewed; marker keeps `pass=deep\|light` |
| clean, another reviewer's change request was dismissed | not open. **APPROVE** when the other gates pass |
| clean, room unknown because a read failed | **DEFER** `reason=review_context_unknown`. The read error stays in the private job report |
| head moved and delta not reviewed | re-review the delta; if pushes keep moving it, post nothing this run |
| advisory findings at most, full coverage, room clear, CI proven on reviewed live head, or `out_of_scope` for the base | **APPROVE** |
| any findings, CI pending | retain completed analysis, **wait_ci**, no publication yet |
| clean, full coverage, CI red (`--force` run) | **DEFER** `reason=ci_red`, marker keeps `pass=deep\|light` |
| clean, full coverage, CI readable but unknown (`--force` run) | **DEFER** `reason=ci_unknown`, marker keeps `pass=deep\|light` |
| ≥1 proven blocker or major, CI unverified | **REQUEST_CHANGES**, CI cell `not verified (tooling)` |
| clean, CI unverified | **DEFER** `reason=ci_unknown`, CI cell `not verified (tooling)`, marker keeps `pass=deep\|light` |
| clean, coverage incomplete | no artifact this run; report the uncovered files in chat |
| an uncertainty (fact outside the repo and CI) | no verdict effect. List it under Not verified; the verdict comes from the findings |
| risk high, critic did not complete, no blocker/major | retry the critic once; still failed → no artifact this run, report `critic=failed` in chat |
| prior own REQUEST_CHANGES or an older coverage, uncertainty or critic failure | require a deep pass or a [verified complete delta](pass_decision.md#complete-coverage-requested-by-the-host) with every carried finding reconciled and no blocker or major still open |
| empty delta after my own APPROVE, all approval gates above pass | **APPROVE**, body says no code changes |
| `gate.py` exits 1 | do not APPROVE. REQUEST_CHANGES if the ledger has a proven blocker or major; DEFER for missing required pre-merge evidence or CI red/pending; otherwise fix the payload (template, marker, deep pass) and re-run the gate. Never fall back to COMMENT. Do not dismiss my approval |
| `gate.py` exits 4 (another reviewer's open change request or blocking concern) | **DEFER** `reason=review_pending` with their links |
| `gate.py` exits 5 (CI or evidence unreadable) | **DEFER** `reason=ci_unknown`, CI cell `not verified (tooling)`. Other lines stay in the private job report |
| another bot already approved this head | **APPROVE** anyway. A second bot approval is still an approval |

A sensitive-path list stays in STATE and the private job report. It does not
DEFER and it does not block APPROVE. Use the shared preflight check to decide
whether review context is clear. Link relevant non-blocking notes as context. A prior DEFER with
`reason=human_signoff`, `review_context`, `review_context_unknown`,
`coverage`, `uncertainty`, `critic_failed` or `head_changed` is withdrawn
policy: do not skip on it. Never write `I did not inspect the diff`
when the diff was reviewed.

Dismiss my standing approval only when this pass posts REQUEST_CHANGES for a
code defect on a new head ([PREFLIGHT.md](../references/PREFLIGHT.md) §Retire my stale approval).
A DEFER or a blocked pass does not dismiss it.

Critical/High maps to blocker/major, including any such finding in our inline
comments or body. The final payload cannot contain those severities alongside
APPROVE. Body findings rejected only for inline placement still count.

### 8.1 Promote

All must hold: SHA unchanged, prior artifact was a DEFER with `reason=ci*` or `reason=review_pending` (now clear), its
marker says **`pass=deep` or `pass=light`**, `policy=2`, `blockers=0 majors=0 mediums=0`, `open=-`. Then
re-run every approval gate, including room and head-bound CI. CI that is
`out_of_scope` for the base counts as green here; the first line then says
"I already reviewed this SHA. CI does not run on PRs into `<base>`, so this is
the approve." Name the
sensitive-path list in the private job report. It does not block promotion.
Older-policy markers and markers without preflight/one-hop evidence require a fresh deep pass.
Promotion also needs the original head-pinned behavior checks. If that
record is missing, run the normal deep pass before promotion.
Apply the [case evidence refresh](../references/PREFLIGHT.md#case-level-ci-evidence)
before promotion. If this requires a new review, use the normal pass and bind
its findings. Otherwise write `bound.json` as
`{"kept":[],"body":[],"dropped":[]}` from the clean marker for `gate.py`.
Only then post APPROVE whose body links the earlier comment. First line: "I already
reviewed this SHA while CI was still running. Checks are green now, so this is
the approve." Marker keeps the prior `pass=` and adds `reason=promote`.

`pass=none` never promotes — that marker proves no code was read. Run a deep pass.
