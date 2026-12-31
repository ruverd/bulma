# Node: report

**Verb:** summarize

Chat in English. Two to four sentences, then a table.
Do not paste GitHub reply bodies.

Enter for successful completion only after [ci_watch.md](ci_watch.md) confirms
all checks green on the live PR head. Re-fetch the head before reporting;
drift returns to verify. Red/pending/unknown CI keeps the job open. An
escalation reports blockers and never sets `done` or a successful LSTM_RESULT.
Cancel the CI wake only on green completion, closed/merged PR or escalation.

```
# LSTM: <repo>#<pr>

| | |
|---|---|
| Head | <sha7> |
| CI | green at <full SHA> + check URLs, or explicit escalation/blocker |
| Conflict | n/a \| rebased \| still dirty |
| Reviews | ids … (new / already processed) |
| Dispositions | N fix · N skip · N unclear |
| Patched | yes \| no |
| Sign-off | not requested \| pending \| evidence ready, human approval pending |
| QA evidence | tested SHA + attached QA comment URL, or blocker |
| Ack | 👍 + reply on comment ids … (none missing) |
| Dismissed | fully addressed review ids … \| none |
| Summary | COMMENT URL |
| Pending actions | reviewer requests / API failures … \| none |
| Resolved | N threads |
| Re-request | yes \| no |
```

Stacked (`LSTM_REQUEST` inbound): write `LSTM_RESULT` envelope and pop.

Invoked alone: chat only. Never merge. Never `gh pr ready`.

Before closing, run [learn.md](learn.md) if feedback is still unassessed,
including on escalation. Do not repeat an attempted write that remains pending
without new evidence. Include prevention saved, task draft path or issue URL,
no-action reason and pending feedback failures. Keep product and feedback
outcomes separate.
