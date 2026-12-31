# Node: receive

**Verb:** validate  
Load `bulma-memory` (read both files). Chat follows that skill.
Read TRIAGE_REQUEST / args. Missing PR link → stop, ask. Write STATE.

When called by QA, keep the `job_id` and `qa_attempt` from
`TRIAGE_REQUEST` bound to this triage invocation. Follow the
[QA lease commands](../../bulma-bus/JOBS.md#qa-lease) on entry and resume.
Guard repro commands, shared writes and the bus return. If tracker
publication uses a host tool, check the attempt immediately before the
tool call. Renew after inspecting the evidence, reproducing a finding
or recording its classification. On lease loss, stop with the
ownership diagnostic. Standalone triage follows its existing path.
