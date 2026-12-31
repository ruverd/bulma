# 1. Resolve

Argument: **one** PR URL, **one** PR number, or empty (PR of the current branch).
If the invocation already listed 2+ PRs, the orchestrator (§0) handled fan-out —
this section only ever sees a single target (main thread or one child).

```bash
gh auth status                       # stop and print output if unauthenticated
gh repo view --json nameWithOwner --jq .nameWithOwner   # → REPO when arg is a number
ME=$(gh api user --jq .login)
```

Load `bulma-memory` before the first chat sentence.

Before gates, resolve `reviewer_model` and `reviewer_effort` using
[bulma-host](../../bulma-host/SKILL.md) §Review model identity and record it in
this pass's STATE. Refresh it for each pass, including a resumed CI wait.
Each worker resolves its own values; never reuse a prior pass's attribution.
Read actual reasoning effort from runtime metadata or explicit system settings,
not a requested tier, config default or parent. Use `unknown` when unavailable.
Retained analysis keeps its originating model/effort pair; if another session
continues that analysis, record both pairs with their roles instead of replacing
the original reviewer with the publishing session. These pairs are internal
telemetry: public output omits effort and any unknown or ambiguous model. Keep
runtime/system identity provenance with each contributor; model prose is not
identity evidence. Critic findings keep their source without replacing reviewer
attribution.

Flags: `--deep` force deep, `--light` force light, `--dry-run` run everything and
print to chat but post nothing, `--force` review despite required CI failure,
`--draft` opt into manual draft inspection. `--deep` and
`--light` override §2 only; nothing but `--force` relaxes a §3 gate, and it relaxes
the failure/unknown CI inspection rows alone. A CI read failure
(`unverified`) is not one of those rows: the review continues and the
artifact says CI unverified. `--draft` relaxes only draft admission. Conflict
and verified required pending CI always gate inspection.

Stop if the repo or PR cannot be resolved. Never guess a repo.
