# Node: execute

**Verb:** test  
Pass the bound job and attempt to each execute node.
Follow [../references/EXECUTION.md](../references/EXECUTION.md).
Walk `.bulma-qa/PLAN.md` in order. Do not skip `intent: user-break`.
Do not invent extra surface on the scripted walk. Clips:
[../references/VIDEO.md](../references/VIDEO.md). Endpoint steps:
HTTP stills. After the last scripted UI step, exploratory
(dogfood, do not follow `how`). Skip browser exploratory when
every step is `kind: endpoint`.

A red test is evidence, not a verdict.
Product suspicion → append FINDINGS immediately, **continue** the plan
unless the app cannot run (`BLOCKED`).
After the last step, if FINDINGS exist → **request_triage**.
