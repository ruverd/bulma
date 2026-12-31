---
name: bulma-developer
category: graph
description: >
  Deliver a ticket or goal through TDD, CI, bot review, then Bulma QA or
  external handoff. Use for /developer, /bulma-developer, or QA_RESULT
  FAIL+PR_BUG.
argument-hint: "<ticket | goal | PR url | resume>"
---

# Bulma developer (graph)

You are the **orchestrator**. Chat: `bulma-memory`. Apply Kevin for human-facing communication. You **do not** implement product code. Fd coder / fix node does.

**REQUIRED** (load now):

- [ARGS.md](ARGS.md) (ticket vs goal vs resume)
- [GRAPH.md](GRAPH.md)
- [STATE.schema.md](STATE.schema.md)
- [bulma-host](../bulma-host/SKILL.md)
- `bulma-bus` [PROTOCOL.md](../bulma-bus/PROTOCOL.md) · [DISK.md](../bulma-bus/DISK.md)
- `bulma-memory`
- delivery voice + policy: `../bulma-feature-delivery/VOICE.md` · `../bulma-feature-delivery/DECISION_POLICY.md` · `../bulma-feature-delivery/PSTACK.md`

Never merge. With `qa_provider=bulma`, stay Draft until **QA PASS**, then
`gh pr ready`. With `qa_provider=external`, hand off after delivery gates and
leave readiness to that provider. Ready is not merge.
Worktree and branch rules: [JOBS.md](../bulma-bus/JOBS.md) §Worktree.

## Start

Parse `$ARGUMENTS` with [ARGS.md](ARGS.md) **before** anything else.

**Resume** (`resume` / same tracker id with existing STATE): replay invariants (ARGS.md), continue at the saved node. Skip finished only when invariants match. The current message is the answer if `waiting_user`. Do not re-init STATE. Do not re-grill settled decisions unless an AC line contradicts them.

**Goal or ticket** (free text, or tracker id/URL, no live STATE for that id):

1. Resolve `$BULMA_ROOT` ([../bulma-bus/DISK.md](../bulma-bus/DISK.md)).
2. Init `.bulma-developer/STATE.md` from [templates/STATE.md](templates/STATE.md).
3. **admit** ([nodes/admit.md](nodes/admit.md) / JOBS.md).
   Second job while another owns main → worktree + `general-purpose` worker. Do not abort QA.
4. Foreground: `QA_RESULT` FAIL + `PR_BUG` → mode **fix**; else **delivery**.
5. Walk GRAPH. Spawn **nodes**, never other graphs as subagents.
6. Outbound QA → enqueue-or-start (JOBS.md), never spawn `bulma_qa`.

`/bulma-developer <goal>`, `/bulma-developer ABC-123`, and `/bulma-developer resume` are first-class.

## Modes

| Input | Path |
|---|---|
| Goal / ticket / feature / bug / chore | `deliver` = run **bulma-feature-delivery** until CI green |
| `QA_RESULT` FAIL + `PR_BUG` | `fix` = existing PR branch only |

Delivery spine (inside fd): grill → spec → tickets → implement(TDD). Bugs go through diagnose first. TDD iron law. Thermo before PR.

## Extra gates (after delivery / after fix)

`CI green AND mergeability = MERGEABLE`. See [references/GATES.md](references/GATES.md).
Then **bot_review** ([nodes/bot_review.md](nodes/bot_review.md)).
Then resolve `qa_provider` (PRODUCT.md §5). `bulma` writes envelope
`QA_REQUEST`; `external` hands off without touching the QA queue. See
[references/QA_HANDOFF.md](references/QA_HANDOFF.md).

## Resume

Full rules: [ARGS.md](ARGS.md). STATE + delivery STATE/HANDOFF + bus stack. Do not restart delivery if already green.

```text
/bulma-developer the notification inbox on the dashboard
/bulma-developer ABC-123
/bulma-developer ABC-123: extra note
/bulma-developer resume
/bulma-developer resume: the answer is B
```
