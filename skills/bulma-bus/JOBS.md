# Jobs, workers, QA queue

**One home.** Developer, reviewer, lstm, and QA admit/enqueue here.
Do not copy this table into those SKILL.md files.

## Disk

Under `$BULMA_ROOT` ([DISK.md](DISK.md)). **Never** the git root.

```
.bulma-bus/
  JOBS.md                 # registry + qa_active / qa_waiting
  jobs/<id>/
    STATE.md              # worker / parked job (not the foreground)
    qa-request.md         # parked QA_REQUEST
    RESULT.md             # worker return
```

Init JOBS from [templates/JOBS.md](templates/JOBS.md) if missing.

## Job id

`dev-<TICKET|pr-N>` · `rev-pr-N` · `lstm-pr-N` · `qa-pr-N`

## Main is busy

Last line of `STACK.md` is `qa` or `triage`, **or** a
**foreground** developer/reviewer/lstm job is not terminal
(`done` / `done_notes` / `escalated`).

Idle: empty stack, or only terminal jobs.

## Interrupt (user / envelope while a graph runs)

| Incoming | Active main | Action |
|---|---|---|
| developer ticket / fix | busy | **worker + worktree**. Do not steal main. |
| reviewer | busy | **worker + worktree**. Do not steal main. |
| lstm | busy | **worker + worktree**. Do not steal main. |
| `QA_REQUEST` / `/bulma-qa` | other QA `qa_active` set | **enqueue**. Never start a second QA. |
| `QA_REQUEST` / `/bulma-qa` | no `qa_active` | start QA (claim `qa_active`). |
| developer / reviewer / lstm | QA or triage on main | worker + worktree. **Do not abort QA.** |

Never two `plan`/`execute` QA runs. Browser / e2e / HTTP QA
on this machine is **one slot**.

## Developer / reviewer / lstm — admit

1. Register the job on `JOBS.md`.
2. If main is **idle** for this call → `lane=foreground`.
   Write `.bulma-<kind>/STATE.md`. Continue the graph.
   Use a worktree + branch unless already isolated.
3. If main is **busy** → `lane=worker`:
   - Create a worktree ([Worktree](#worktree)).
   - Spawn **one** `general-purpose` subagent ([Worker](#worker)).
   - Record `worktree`, `worker_id`. Chat (`bulma-memory`): job id + path.
   - **Do not** leave the graph that already owns main.

Foreground job keeps `.bulma-developer/STATE.md` (or reviewer / lstm).
Worker jobs use `.bulma-bus/jobs/<id>/STATE.md` only.

## Worktree

Every implementation task, including foreground, gets its own worktree.
Ordinary tasks branch from the repository default. A stack orchestrator
defers checkout to the member workers, which use their assigned branch
and start SHA from [STACKED.md](../bulma-developer/STACKED.md). If the host already created a
worktree, keep the **directory**. The **git branch** is still the name
below. Host isolation on `{login}/dev-4525` (or any tracker
`gitBranchName` that is not `feature/<id-lowercase>`) is not the task
branch: `git checkout -b feature/<id-lowercase>` from `origin/main` if
the name is free, else check that name out. Do not open the PR from
`{login}/<id>`.

After triage, follow the selected playbook's
[Before evidence](../bulma-feature-delivery/nodes/evidence.md). For an ordinary
existing UI route, capture Before in this worktree before the first RED.

`git fetch origin` before creating any branch or worktree.

Prefer host `spawn_worker` with worktree isolation ([bulma-host](../bulma-host/SKILL.md)).
Do not also pass `cwd` when isolation is a worktree.

Otherwise prefer Orca worktree creation when available, as mapped in
[bulma-host](../bulma-host/SKILL.md). If neither host isolation nor Orca
can create the checkout, use the git fallback below. Resolve `WORKTREE_ROOT`
through [bulma-memory](../bulma-memory/SKILL.md#worktree-location) before
creating a directory. It defaults to `$BULMA_HOME/workspaces`; a memory
`worktree_root` preference overrides it. Create `<repo>-<id>` under that root.
Do not infer a repo-local or sibling directory when the preference is absent.
Resolve `<repo>` from the main checkout name and use a path-safe job id
without `/`. A branch name such as `feature/dev-4525` is not a directory id.

```bash
git fetch origin
mkdir -p "$WORKTREE_ROOT"
git worktree add "$WORKTREE_ROOT/<repo>-<id>" -b "<branch>" origin/main
```

If a destination already exists, reuse it only when STATE identifies it as
this job's checkout and its repo and branch match. Otherwise choose a unique
`-<n>` suffix. Never overwrite, delete, or adopt an unrelated checkout.

Branch name:

- Tracker id (`DEV-4525`, `ABC-123`): always `feature/<id-lowercase>`.
  `DEV-4525` → `feature/dev-4525`. Ignore tracker `gitBranchName`.
  Ignore `{login}/<id>`.
- Free goal: `feature/<slug>`.
- Name taken: append `-<n>`. Never reuse. Never force.
- Resume with STATE: reuse STATE.branch only when it already matches
  this rule. Else move to `feature/<id-lowercase>`.

Never touch another agent's worktree, branch, or uncommitted files.
Do not nest a worktree inside another worktree.

Scope check at fd tickets, once files are known: `gh pr list` and
`gh pr diff <n> --name-only`. Overlap: DECIDE, or ASK last resort.

Never `--force`. `--force-with-lease` only on the task branch, never on
main/master.

Shipper: for ordinary delivery, rebase onto `origin/<base>` and re-run the hard gate before push. Stack members keep their incoming history.

Lockfile conflict: regenerate with the discovered `pkg`. Never hand-merge.

Shared resources: `lsof -i :<port>` before trusting a port. No migration
on a shared DB. Install deps inside the worktree with the discovered
`pkg` only if they are missing there.

Review-only `rev-pr-*` checkouts follow [review cleanup](#review-cleanup)
after publication, even while the PR remains open. All other jobs keep the
worktree until the PR is merged or closed. Cleanup is
`git worktree remove` + `git branch -D` by a human after `bulma status`
lists orphans. No auto-remove. `bulma status` also prints the cwd job
Walk when fd STATE exists (plugin health first, then the job).

Do not run the full test suite as a baseline (too heavy).

## Review cleanup

After the verdict is successfully posted and the report / `REVIEW_RESULT`
is saved outside the checkout, remove the review-only `rev-pr-*` worktree
created by this job. The worker exits first; its coordinator performs cleanup.
For a foreground review, leave the checkout before removing it.

Verify the recorded path, repository and job ownership, a clean index and
working tree including untracked files, and no running worker, terminal or
pending CI wake using the checkout. Never remove the main checkout, a reused
user checkout, another job's checkout, or one with local changes. Pending CI,
failed publication or uncertain ownership keeps the checkout for resume.

Use the host's non-forcing removal API when it preserves the branch. Orca
`worktree rm` also attempts local branch deletion; check the version-matched
CLI guide. When branch retention is required and the host has no such option,
use Git removal for an external Git checkout. For the git fallback, run
`git -C "<main-checkout>" worktree remove "<recorded-review-path>"` from outside
it. Never force removal or delete the branch. If removal refuses, retain the
checkout and report why. Record `removed` or the retention reason in STATE
and JOBS so a later resume does not assume the checkout still exists.

## Worker

Child type: general-purpose ([bulma-host](../bulma-host/SKILL.md) `spawn_worker`).
**Never** spawn types `bulma_developer` / `bulma_qa` / `bulma_triage` /
`bulma_reviewer` / `bulma_lstm`.
Worker **must not** spawn children.

Prompt must include: job id, worktree path (or “host worktree”),
PR/ticket, “execute the skill **yourself** — no bulma-* / bulma-fd-*
spawns”, never merge, open new delivery PRs ready for review.

| kind | Worker does |
|---|---|
| developer | `bulma-feature-delivery` nodes inline (or Fix contract). Open new PRs ready for review. Write `jobs/<id>/RESULT.md`. |
| stack child | `bulma-feature-delivery` end-to-end inline in its own worktree on its assigned head and base ([STACKED.md](../bulma-developer/STACKED.md)). Write `RESULT.md` under the orchestrator's `$BULMA_ROOT`. |
| stack fix | Resume that child's fd at `ci_watch` for one red check. Same branch, no force. Write `RESULT.md`. |
| reviewer | `bulma-code-review` for **one** PR only. Write `RESULT.md`. |
| lstm | `bulma-lstm` nodes inline for **one** PR. Same branch. TDD via coder contract (spawn `bulma-fd-coder` on foreground; inline on depth-1 worker). Write `RESULT.md`. |

On RESULT: update JOBS. A verified parent plan discovered by a busy-lane
worker is queued for foreground stack dispatch. A stack member returns
to its stack coordinator, which owns the wake and reserves integrated QA
for the final PR.
An ordinary developer worker with green+MERGEABLE →
[Enqueue or start QA](#enqueue-or-start-qa). CI pending → start
`bulma-goal` loop for **that** PR (one loop per PR).

## QA lease

The graph and direct reproduction share the existing `$BULMA_ROOT` and
`JOBS.md`. Use [scripts/qa_lease.py](scripts/qa_lease.py) for all QA slot
and queue changes. It serializes registry edits and reserves the slot
through each guarded command, while other graph requests can still queue.

```yaml
qa_lease_minutes: 90   # default; measured since the last recorded progress
```

A claim records the job id, a unique `qa_attempt`, and the UTC timestamp
in `qa_claimed_at`. Job ids can recur. A live claim for the same job is
busy to a new invocation. Resume using the original job and attempt
from that invocation or its matched handoff.

The slot can be reclaimed after the configured interval without progress,
or when the claiming job's directory disappears. A guarded command
already in flight keeps the slot until it exits. Legacy claims with no
attempt id still reserve the slot. A terminal legacy row (`done`,
`done_notes`, `escalated`, `handed_off`, `blocked`) or a missing job
directory is abandoned. A legacy claim with no usable timestamp can
remain active until abandoned. A runner without an attempt id cannot
resume or release a claim by matching the job id alone.

### Check, run and renew

In the examples, `$QA_LEASE` is the installed absolute path to
`bulma-bus/scripts/qa_lease.py`. Use the same root, job id and attempt id
throughout the graph.

```bash
python3 "$QA_LEASE" --root "$BULMA_ROOT" check "$QA_JOB" "$QA_ATTEMPT"
python3 "$QA_LEASE" --root "$BULMA_ROOT" run "$QA_JOB" "$QA_ATTEMPT" -- command arg
python3 "$QA_LEASE" --root "$BULMA_ROOT" progress "$QA_JOB" "$QA_ATTEMPT"
```

- `check` gates node entry and resume. Get the attempt id from this run's
  admission or prior handoff. Reading whichever attempt is current in
  `JOBS.md` or the shared STATE would let a superseded run impersonate it.
- `run` gates the effect itself. Use it for individual bounded commands
  that operate on the browser or test environment, write shared QA or bus
  state, publish evidence or issue the verdict. Put pipelines and shell
  redirects inside the guarded command. Apply the same rule to nested
  helpers and scripts. Keep idle waits and deliberation outside it.
- `progress` refreshes the timestamp after a completed milestone, including
  green steps, captured evidence, recorded findings and handoffs. Use
  `run --progress` before the job and attempt arguments when completion of
  the guarded command itself is the milestone. No timer renews the lease.
- On lease loss (exit 75 with the ownership diagnostic), stop and report
  the reason as an interrupted run. Preserve any attempt-local notes.
  Leave the shared QA state, stack, evidence and result alone. Do not
  publish a verdict, dequeue, or re-admit the old attempt.

## Enqueue or start QA

Prepare the full `QA_REQUEST` in a private file. Even standalone QA
includes its PR and job id so a queued request can be replayed.

```bash
python3 "$QA_LEASE" --root "$BULMA_ROOT" admit "$QA_JOB" --request "$REQUEST_FILE"
```

- `queued` returns the FIFO position. The helper parks the request at
  `jobs/<id>/qa-request.md`. Do not switch or change QA STATE.
- `busy` for the same live job leaves that attempt in place. Resume only
  with its already-bound attempt id.
- `claimed` returns the reserved `job_id` and `attempt`. If the queue
  already had a head, start that job first. A returned `position` tells
  where the incoming job was parked. Copy the reserved job's request to
  `ENVELOPE.md` with its attempt id and switch to QA. Bind the attempt
  to the new QA STATE. The receiving QA node uses the reservation
  without admitting it again. If the bus refuses the switch, release
  the unused reservation without `--dequeue` and report the blocker.
- `reclaimed` in a claim identifies the prior job, attempt and reason.
  The helper records the takeover in `log.md` and `RUN_LOG.tsv`. Say
  which claim was recovered and why. Under the new claim, reset the QA
  STATE from the template. Retire an existing QA or triage stack frame
  only when it belongs to the recovered attempt. Preserve unrelated
  frames and route results only to the matching caller.

Direct reproduction uses this same lease. It returns busy if the slot
is occupied or the graph FIFO has waiting work.

## Release and dequeue

Release on every terminal exit, including `blocked`, `handed_off`,
`escalated`, and the stop edges from `resolve` and `plan`. For a verdict,
write `QA_RESULT`, pop and run the matching caller's `apply_qa` before
releasing. Triage on behalf of QA retains the originating attempt.

```bash
python3 "$QA_LEASE" --root "$BULMA_ROOT" release --dequeue "$QA_JOB" "$QA_ATTEMPT"
```

A matching live owner gets `released` or a new `claimed` receipt for
the FIFO head. The next claim is reserved atomically with the release.
On `claimed`, dispatch it using the same steps as admission. A repeat,
expired or superseded release returns `not_owner` without editing
`JOBS.md` or the queue.
Direct reproduction releases without dequeueing. The next graph
admission takes any queued head first.

## Anti-patterns

- Two QA `execute` at once
- Aborting QA because a new ticket arrived
- Spawning a graph type as the worker
- Worker spawning fd coder / another graph
- Overwriting `.bulma-qa/STATE.md` for a queued PR
- Holding `qa_active` past a `handed_off`, `escalated` or `blocked` exit
- Taking over an expired claim without saying so in chat
- `git worktree add` when `isolation: "worktree"` is available
