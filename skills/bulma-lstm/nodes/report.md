# Node: report

**Verb:** summarize

Chat in English. Two to four sentences, then a table.
Do not paste GitHub reply bodies.

```
# LSTM: <repo>#<pr>

| | |
|---|---|
| Head | <sha7> |
| Conflict | n/a \| rebased \| still dirty |
| Reviews | ids … (new / already processed) |
| Dispositions | N fix · N skip · N unclear |
| Patched | yes \| no |
| Sign-off | not requested \| pending \| evidence ready, human approval pending |
| QA evidence | tested SHA + attached QA comment URL, or blocker |
| Ack | 👍 + reply on comment ids … (none missing) |
| Dismissed | confirmed review ids … \| none |
| Changes requested | current PR reviewDecision; still-active review ids in scope and why |
| Ready for review | confirmed / already ready / held with reason / unconfirmed |
| Charlie release blocker | removed / absent / held with reason / unconfirmed |
| Summary | COMMENT URL |
| Pending actions | reviewer requests / API failures … \| none |
| Resolved | N threads |
| Re-request | yes \| no |
```

Stacked (`LSTM_REQUEST` inbound): write `LSTM_RESULT` envelope and pop.

Invoked alone: chat report only. All readiness mutations belong in **reply**. Never merge.

Before closing, run [learn.md](learn.md) if feedback is still unassessed,
including on escalation. Do not repeat an attempted write that remains pending
without new evidence. Include prevention saved, task draft path or issue URL,
no-action reason and pending feedback failures. Include any verified bad
example correction suggestion with its assessment path. Keep product and
feedback outcomes separate.
