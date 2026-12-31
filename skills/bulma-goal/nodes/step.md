# Node: step

**Verb:** dispatch **one** action, then end the turn.

## Rules

- Exactly one action per wake. Never chain two.
- Dispatch by loading the graph on this thread or by writing a bus envelope
  ([PROTOCOL.md](../../bulma-bus/PROTOCOL.md)). Never spawn `bulma_developer`,
  `bulma_qa` or any other graph type as a child.
- Run QA admission with the helper in
  [JOBS.md](../../bulma-bus/JOBS.md#enqueue-or-start-qa). Dispatch the returned
  reservation or report the queue position.
- `qa_provider=external` never touches the QA queue or comments. At green CI +
  MERGEABLE, set `status=handed_off`, cancel the wake, report external
  ownership, leave the PR Draft, and stop.
- After dispatching, if work is still open, `schedule_wake`
  ([LOOP.md](../references/LOOP.md)) and stop.

## Actions

| Inspect said | Action |
|---|---|
| No PR | developer `deliver` |
| CI pending | none. Stop and wait for the next fire |
| CI red | developer `fix` / fd ci loop |
| Green, not MERGEABLE | developer `mergeable` |
| Green + MERGEABLE, `qa_provider=external` | external handoff; cancel wake; stop |
| Green + MERGEABLE, `qa_provider=bulma`, no QA comment on head SHA | enqueue-or-start QA |
| QA `FAIL` + `PR_BUG` | developer `fix` |
| QA `PASS` / `FAIL`-unrelated / `BLOCKED` documented | **complete** |

## Never

- Merge or change an existing PR's draft status.
- Sit in `gh pr checks --watch`.
