---
name: bulma-memory
category: lib
description: >
  Use when /memory, /bulma-memory, a bulma graph or engine starts,
  the first run in a repo, CODEOWNERS or AGENTS.md list no reviewers,
  or the user states a durable preference (chat language, reviewers,
  project notes, open questions).
argument-hint: "[--project] [<note>]"
---

# Bulma memory

Durable prefs **outside git**. Not STATE. Not AGENTS.md.

Paths: [DISK.md](../bulma-bus/DISK.md).

```
$BULMA_HOME/memory.md    # you (every repo)
$BULMA_REPO/memory.md    # this repository, shared by all its worktrees
$BULMA_ROOT/memory.md    # this worktree only, when it differs from $BULMA_REPO
```

`$BULMA_REPO` is the `$BULMA_ROOT` of the repository's main worktree, so a
task worktree (Orca, Codex, Grok, `git worktree add`) reads the same project
memory as the main clone:

```bash
main=$(git worktree list --porcelain | sed -n '1s/^worktree //p')
BULMA_REPO="$BULMA_HOME/$(printf '%s' "$main" | sed 's|^/||; s|/|-|g')"
```

In the main clone `$BULMA_REPO` and `$BULMA_ROOT` are the same directory.
"Project file" below means `$BULMA_REPO/memory.md`.

No git root? Only the home file. Create a file **when writing**, not
on install. Missing file = empty.

## Load

Before the first user-facing sentence of any bulma graph, engine, or
`/memory`:

1. Resolve `$BULMA_HOME`, `$BULMA_ROOT` (DISK.md) and `$BULMA_REPO` (above).
2. Read the home file, then the project file, then the worktree file when it
   is a different path. Later files win on the same key; sections merge.
3. Chat language = home `## Chat` `language:`. Default `en`.
4. If project `## Open` has an item and this turn is not
   `wait_ci` / `execute` / a last-resort ticket ASK: ask **one**
   Open item at the end of the turn. Do not stop the graph for it.

Workers that do not chat skip this. Ship still resolves reviewers
via [PRODUCT.md](../bulma-feature-delivery/PRODUCT.md) §6.

## Worktree location

The Git fallback worktree directory is a memory preference. Read
`worktree_root` from `## Preferences` using the normal memory precedence.
If absent, use `$BULMA_HOME/workspaces`, where `BULMA_HOME` defaults to
`$HOME/.bulma`. Installation creates this default directory without creating
or rewriting memory files.

For a custom location, write to home memory, or project memory for a repo-only
override:

```markdown
## Preferences
- worktree_root: /absolute/path/to/workspaces
```

Resolve the value to an absolute path and pass it as `WORKTREE_ROOT` to
[JOBS.md](../bulma-bus/JOBS.md#worktree). A leading `~`, `$HOME` or
`$BULMA_HOME` denotes that directory; expand it as path text, never with
`eval` or command substitution from the memory value. Create the resolved
root before Git fallback creation. A custom location does not move existing
checkouts or change paths chosen by host isolation or Orca.

## Chat vs forge

| Surface | Language |
|---|---|
| Chat with the user | home `## Chat` (default English) |
| GitHub / GitLab (PR body, review, thread, issue comment, dismiss) | **English** |
| Spec, tickets, commits, CI, skill bodies | **English** |

Apply Kevin for human-facing communication. A PT-BR chat pref does not translate forge text.

## Files

Same headings. Write `## Chat` only in the **home** file. Write
`## Product` and `## Open` only in the **project** file.

```markdown
# Memory

## Chat
language: pt-BR

## Preferences
- short durable notes
- verification_recipe: docs/verification.md
- qa_provider[owner/repo]: external

## Product
reviewers: alice, bob

## Gotchas
- src/billing/**: amounts are minor units; divide once, at display
- duration: stored in seconds everywhere

## Checks
- python3 tools/prcheck.py --base origin/main

## Open
- Confirm reviewers: alice, bob (merged PRs)
```

`language:` is `en` or `pt-BR` (or another BCP-47 tag). Reviewers are
forge logins, comma-separated, never invented. `## Product` is the
**confirmed** reviewer list. How it gets filled: PRODUCT.md §6.

QA ownership uses `## Preferences`. Project memory may contain
`- qa_provider: bulma|external`. Home memory may contain an exact repo mapping:
`- qa_provider[owner/repo]: bulma|external`. Repo ids are case-insensitive;
project value wins; missing value defaults to `bulma`. `external` disables
Bulma QA for that repo, including worktrees, while leaving QA to another
system. See PRODUCT.md §5.

`second_opinion:` under `## Preferences` turns on a second critic on another
model for elevated-risk plans: `codex`, `gemini`, or `claude`. Leave it out
for `off`. It names a CLI installed on this machine, so it is usually a user
preference, not a project one. How it runs: `bulma-host` §Second opinion.

`development_review:` under `## Preferences` enables an optional alternative
executor for the fd code review node. Value: an absolute local JSON config path,
or `off`. Home → shared project → worktree precedence applies. No configuration
keeps the current reviewer. Store adapter mechanism and authorized candidate
order outside Git, never live quota as durable truth. This is independent of
`second_opinion` for plans. Contract and synthetic example:
[Development review](../bulma-host/references/DEVELOPMENT_REVIEW.md).
Do not create this preference or a personal adapter without the user's request.

`## Gotchas` and `## Checks` live only in the **project** file.

- `## Gotchas`: one line per domain fact the code does not make obvious
  (units, id conventions, provider quirks, fields that look alike). Start
  each line with a path glob or a keyword, then `:` and the fact. The coder
  gets the lines whose glob or keyword matches its files; the reviewer gets
  the lines that match the diff. A gotcha is a lead, never a finding by
  itself. Add one when a review or an incident shows a fact that the next
  change will trip on again.
- `## Checks`: one command per line that this project runs before a push
  (a guardrail scanner, a schema validator). The fd tester runs them from the
  repo root after its own commands. Never put a deploy or a destructive
  command here.

Do not duplicate a fact that already lives in the target repo
(`AGENTS.md`, `CODEOWNERS`, `REVIEW.md`).

The feature-delivery tester also supports [scoped regressions and feature line
coverage](references/TESTER_CHECKS.md) configured in this file.

## `/memory`

```text
/memory
/memory me responder e interagir comigo apenas em PT-BR
/memory --project reviewers: alice, bob
```

| Args | Write |
|---|---|
| empty | Print both files. Ask the first `## Open` item if any |
| `--project` / clearly this-repo (reviewers, assignee, repo notes, gotchas, checks, `qa_provider`) | project file |
| exact `qa_provider[owner/repo]` mapping | home file |
| else | home file |

Parse the note. Language / idioma / PT-BR / Portuguese → home
`## Chat`. `reviewers:` logins → project `## Product` (that **is**
confirmation). `gotcha:` → project `## Gotchas`. `check:` → project
`## Checks`. Other text → `## Preferences` on the chosen file.

Append or replace the matching key. Do not rewrite unrelated
sections. Do not commit these files.

## Open

Graphs may append one line under project `## Open` when a fact is
useful later and lookup failed. One question per turn. After the
answer: write the fact, delete that Open line, continue.

Open is not grill. Ticket ASK stays [DECISION_POLICY.md](../bulma-feature-delivery/DECISION_POLICY.md).

## Never

- Write memory inside a repo
- Hardcode a company's handles in a graph
- Copy a project's gotchas or checks into a skill file
- Block CI, ship, or execute to drain Open
- Interview a first-run questionnaire
- Let chat language leak onto the forge

## Verified prevention

`## Prevention` lives only in project memory. Load it with other project
sections. Each entry has a stable pattern key, stages `development`, `review`
and/or `qa`, path glob or flow keyword, concrete check and source evidence.
Pass only matching entries to the affected stage. Missing entries add no work.
Rules guide investigation and never replace current evidence or product ACs.

```markdown
## Prevention
- save-path-parity | development,review,qa | editor/save | Check manual save and autosave reject the same invalid input. | source: <verified finding URL and SHA>
```

LSTM and reviewer maintain these through [FEEDBACK.md](../bulma-bus/FEEDBACK.md).
Reuse an existing rule instead of copying it here. Keep domain facts under
`## Gotchas`. Concurrent workers hand shared writes to the coordinator.

When authorized by the user, project `## Preferences` may also record
`feedback_issues: publish` and `feedback_repo: owner/repo`. Without publication
authorization or a known destination, feedback tasks remain local drafts.
These settings never authorize issue comments, product fixes or skill rewrites.
