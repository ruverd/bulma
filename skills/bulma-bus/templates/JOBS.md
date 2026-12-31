---
schema: 2
qa_active: ""
qa_attempt: ""
qa_claimed_at: ""
qa_waiting: ""
updated_at: ""
---

# Jobs

| id | kind | lane | status | linear | pr | worktree | worker_id |
|---|---|---|---|---|---|---|---|

`qa_waiting` = comma-separated job ids, FIFO.
`qa_active` = job id holding the single QA slot, or empty.
`qa_attempt` = unique id for that claim, or empty.
`qa_claimed_at` = ISO 8601 UTC instant of the claim or its last progress.
Both are empty when the slot is free. See [../JOBS.md](../JOBS.md).
