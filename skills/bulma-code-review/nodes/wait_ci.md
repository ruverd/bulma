# Node: wait_ci

**Verb:** wait
**Capability:** scheduler and private state.

Before review, wait with the pinned PR identity and required check evidence.
If publication encounters pending CI after analysis, retain completed work
using [LOOP.md](../LOOP.md). Reuse it after the wake if its cache still matches
current inputs. Wait silently and recheck every five minutes using the
existing host wake or private queue retry. Send no waiting message.
