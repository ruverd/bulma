# Node: admit

**Verb:** route  
**Capability:** read memory, write JOBS, maybe spawn worker

Follow `../../bulma-bus/JOBS.md`.
Load `bulma-memory` (read both files). Chat follows that skill.

1. Resolve exact `owner/repo` from PR args when present, otherwise from this
   repo's forge remote. Resolve `qa_provider` via PRODUCT.md §5.
2. Init `.bulma-bus/JOBS.md` if missing.
3. `job_id` = `dev-<ticket>` or `dev-pr-<n>`.
4. Idle main → `lane=foreground`, write
   `.bulma-developer/STATE.md` (`job_id`, `lane`, `qa_provider`), then
   **deliver** or **fix**.
5. Busy main → worktree + one `general-purpose` worker. Include resolved
   `qa_provider` in worker STATE/prompt.
   Do not steal QA/triage/the other job. Stop this call.

Worker prompt: job id, worktree, ticket/PR, load
`bulma-developer` + `bulma-feature-delivery`, execute nodes
**inline** (no `bulma_*` / `bulma-fd-*` spawns), never merge,
write `jobs/<id>/RESULT.md`.
