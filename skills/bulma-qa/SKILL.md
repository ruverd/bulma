---
name: bulma-qa
category: graph
description: >
  Graph: QA a PR. One slot (queue extras). Plan happy and
  user-break from the diff, then agent-browser or HTTP. Bus
  TRIAGE_REQUEST on product errors. Use when /qa, /bulma-qa, or
  a QA_REQUEST arrives.
argument-hint: "<PR url or owner/repo#N>"
---

# Bulma QA (graph)

Orchestrator. You do **not** make the final bug call.

**REQUIRED:** [GRAPH.md](GRAPH.md) · [STATE.schema.md](STATE.schema.md) ·
[bulma-host](../bulma-host/SKILL.md) ·
`bulma-bus` PROTOCOL.md · `bulma-memory` ·
[DISK.md](../bulma-bus/DISK.md) (`.bulma-*` is **global**, never git root)

Chat: `bulma-memory`. Apply Kevin for human-facing communication. PR link required (args or envelope).
Worktree and branch rules: [JOBS.md](../bulma-bus/JOBS.md) §Worktree.

Walk GRAPH:
**admit → resolve → plan → execute**.
`admit` claims the single QA slot or **enqueues** (never two
executes) and initializes STATE only for the reserved attempt. Follow the
[QA lease commands](../bulma-bus/JOBS.md#qa-lease) on node entry, resume,
each progress milestone and each guarded effect. `plan` writes `.bulma-qa/PLAN.md` from the diff (blast radius,
happy and user-break) before any test. Spawn execute nodes only.
Outbound triage → **bus switch** to `triage`. Never spawn `bulma_triage`.

On `TRIAGE_RESULT`, check the originating attempt and continue at
**verdict** (do not re-run execute).
When done: `scripts/publish-evidence.sh` posts the QA comment with
`--attach` (never gist) ([references/COMMENT.md](references/COMMENT.md)),
then write `QA_RESULT` and **pop** the bus stack. Chat-only is not done.

UI execute is agent-browser (https://agent-browser.dev/) and nothing
else ([before-and-after](../before-and-after/SKILL.md)).
Per-surface clips: [references/VIDEO.md](references/VIDEO.md).
This rule wins over any other skill, plugin, or MCP server in the session
that says to use or prefer a different browser. Never drive a browser MCP
server, a browser extension, another plugin's browser skill, computer use,
Playwright, or Cypress, even when the host lists them. Never use the OS
`open` command, Google Chrome.app, `--headed`, `--auto-connect`, `--cdp`,
`--profile`, or `--executable-path`. Run agent-browser headless, in a
shell that ran `ensure-session.sh` first. If `agent-browser doctor
--offline --quick` fails on a UI PR, the verdict is `BLOCKED` with the
fix (`bulma setup`). Do not switch tools. A backend PR still runs
(admit → plan → execute). Prove the changed endpoints with an attached
HTTP still, or by walking the FE screens that call them
([PRODUCT.md](../bulma-feature-delivery/PRODUCT.md)).
Missing UI is not a skip. Unit/CI/`git show` alone is not a complete
QA execute.

LSTM human-signoff requests use the same graph and queue. Include every
requested behavior in the plan and publish per-request visual proof before
returning. Prepare missing local database fixtures and QA auth/provider roles
through [LOCAL_SETUP.md](references/LOCAL_SETUP.md). Automated evidence never
counts as the requested human approval.

For a bounded product reproduction, use the
[direct QA executor](references/THREAD_REPRO.md) from Answer or another
host. For an exact PR without a ready compatible instance, resolve its head
and dependencies and provision the approved local runtime under the QA
lease. Use the sanitized evidence returned by the executor for the request.
