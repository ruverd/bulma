# Node: blast

**Verb:** bundled `blast-radius`. Read-only.

Find the one fact the change is safe because of. Prove it by running code, not a writeup. Mark unproven facts as unproven.

Prove the safety fact or mark it unproven. Prefer the safer local change (DECIDE). Last-resort ASK only if the unproven fact is very important and you still cannot pick.

Skip only when [ROUTING.md](../ROUTING.md) says skip: `light_change` and `risk` is not `elevated`. Then **quality** (thermo).

Request dependent symbols through [bulma-host](../../bulma-host/SKILL.md)
`code_context` and its impact-analysis guidance. Use the impact list to choose
checks; an empty graph result does not prove safety.
