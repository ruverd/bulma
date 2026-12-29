# Bulma feature delivery — graph

## Spine

Bundled primitives.

```
goal / resume
  → mcp_context
  → triage
       ├ tracker or explicit stack → stack: same delivery workers, then umbrella
       ├ scope=fullstack → fullstack (same branch, git worktrees; Orca optional) then this path per worker
       ├ full_feature → grill → spec → tickets → plan_critic → implement* → blast? → quality → review → tester
       ├ debug_fix    → diagnose → one ticket → implement → blast? → quality → review → tester
       └ light_change → tickets (single) → implement → blast? → quality → review → tester
  → (more tickets? implement next)
  → evidence
  → shipper → ci_watch
```

Each ticket completes blast when applicable and quality before independent review
and tester. Review uses the host `development_review` primitive when locally
configured; absent configuration keeps the existing separate session worker.
One alternative attempt per round, operational fallback only, unchanged verdict
criteria and round limits. A failed verdict is never an executor retry.
Bind the last ticket's validation gates to the final candidate using
[PUBLICATION.md](PUBLICATION.md). Then capture **evidence** and ship.

`implement*` is one fresh coder subagent **per ticket**. Verify the
ticket before starting the next (bundled
`principle-sequence-verifiable-units`).

Grill is bounded discovery, with a requested interview as an optional mode.
Compact discovery/spec/tickets form one planning pass over one contract; the
node names remain separate for resume compatibility.
Grill, spec, and tickets run on the **main thread**. `plan_critic` is
main-thread too, except `risk=elevated` which spawns a read-only worker.
Implement / review / diagnose / tester / evidence / quality / shipper / ci
are nodes (subagents where the adapter says so).

## Edges

| From | Condition | To |
|---|---|---|
| start | resume with live STATE | current node (skip finished when invariants match) |
| start | fresh goal / ticket | **mcp_context** |
| mcp_context | mcp_gate=passed / passed_partial | **triage** |
| mcp_context | mcp_gate=failed | **STOP** + English error |
| triage | verified tracker or explicit stack plan, shipping | **stack** per [STACKED.md](../bulma-developer/STACKED.md); fd alone stops at CI green for each PR |
| triage | final stack member, parent contract and child proof loaded | **quality** on the integrated candidate |
| triage | work_kind=spike | **diagnose** read-only, then playbook check → `done_report` |
| triage | scope=fullstack and work_kind≠spike | **fullstack** (FULLSTACK.md) |
| triage | path=full_feature | **grill** |
| triage | path=debug_fix | **diagnose** |
| triage | path=light_change | **tickets** (single) |
| triage | path unclear | DECIDE the narrower path; ASK only last-resort policy |
| grill | implementation decisions resolved | **spec** |
| grill | ungrillable | prototype, then DECIDE or ASK |
| grill | ASK in flight | `waiting_user` **stop dependent work** |
| spec | SPEC.md written | **tickets** |
| tickets | tickets written, seams decided, path=full_feature and risk≠low | **plan_critic** |
| tickets | tickets written, no critic owed, delivery_mode=stack | **stack** |
| tickets | tickets written, seams decided, else | **implement** (first unblocked ticket) |
| plan_critic | pass or skip, delivery_mode=stack | **stack** |
| plan_critic | pass or skip, delivery_mode=delivery | **implement** (first unblocked ticket) |
| plan_critic | revise + loops left | apply on main, **plan_critic** |
| plan_critic | revise + loops exhausted | DECIDE residuals; take the settled **implement** or **stack** edge, or **escalate** if every path is a guess |
| diagnose | root cause + fix slice + required baseline verified | **implement** (one ticket) |
| diagnose | this is a feature | re-route **grill** |
| diagnose | ASK needed | `waiting_user` |
| implement | DONE, not light_change or risk=elevated | **blast** |
| implement | DONE, light_change and risk≠elevated | **quality** |
| implement | NEEDS_CONTEXT / BLOCKED | ASK or escalate |
| review | spec_verdict=fail or quality_verdict=fail + loops left | **implement** (same ticket) |
| review | either fail + loops exhausted | **escalate** |
| review | spec_verdict=pass and quality_verdict=pass | **tester** |
| tester | fail + loops left | **implement** |
| tester | fail + loops exhausted | **escalate** |
| tester | pass + more tickets | **implement** (next) |
| tester | pass + no more tickets | **evidence** |
| evidence | done, final tree matches validated tree | **shipper** |
| evidence | product tree changed | **review** (then tester and evidence) |
| blast | done | **quality** |
| quality | ok | **review** |
| quality | blocked | **escalate** |
| shipper | publication revalidate: quality + attempts left | **quality** |
| shipper | publication revalidate: review + attempts left | **review** (refresh affected quality first) |
| shipper | publication revalidate: tester + attempts left | **tester** |
| shipper | publication revalidate: evidence + attempts left | **evidence** |
| shipper | publication blocked and verification cannot recover, or attempts exhausted | **escalate** |
| shipper | PR created or recovered | **ci_watch** |
| shipper | `--no-pr` | `done_local` |
| ci_watch | all required green or verified stack-child out_of_scope | **done** |
| ci_watch | fail + loops left | **implement** (fix, then quality/review/tester/evidence/shipper) |
| ci_watch | loops exhausted | **escalate** |
| plan/implement | missing contract or open blocker | **blocker_handler** |
| blocker_handler | blocker Done | resume implement |
| blocker_handler | blocker open | `waiting_blocker` → **end session** |
| any | user must decide | `waiting_user` **stop dependent work** |
| any | context/limit | **handoff** |

## Defaults

```yaml
open_pr: true
thermo_nuclear: elevated_or_structural
ci_green_required: true
ci_fix_loops: 5
review_fix_loops: 2
test_fix_loops: 2
plan_critic_loops: 1
tdd: required_for_behavior_change
subagents_on_implement: always
never_merge: true
new_pr_status: ready_for_review
chat_language: en  # user-facing messages; this file is English
voice: kevin
decide_by_default: true
ask_last_resort_only: true
architect_checkpoint: last_resort_only
```

## Skills

See [PSTACK.md](PSTACK.md). Grill is [GRILL.md](GRILL.md). Voice is [VOICE.md](VOICE.md).

Task proof: [PLAYBOOKS.md](PLAYBOOKS.md). Select at triage; complete baseline
obligations before product edits. Check proof before final evidence or
`done_report`. An incomplete required step returns to its owning node within
existing loop caps, or escalates. It never permits skipping an earlier gate.

## Anti-patterns

- Declaring **delivered** with CI red/pending
- full_feature on every small bug
- Main thread writing product code
- Shipping a stack out of verified head/base order
- Product changes after final review without revalidation
- Shipping without TDD evidence on behavior change
- Auto-merge
- Interviewing the user through the grill tree
- Pasting GRAPH.md or the parent tool catalog into a worker
- Spawning plan_critic on debug_fix or light_change
- Spawning plan_critic on every full_feature (normal is main-thread)
