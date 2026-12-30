# Node: code_review

**Verb:** review
Run **bulma-code-review** with the caller's explicit flags. That engine
writes the spec-first `AC.md`, binds findings to the patch, and spawns
the high-risk critic when `classify-risk.py` prints `high`. Do not spawn
a second critic here.
Required CI pending at intake returns to **wait_ci** before any diff inspection.
The engine's [preflight](../../bulma-code-review/references/PREFLIGHT.md) runs
before review and publication. Read human and AI QA concerns before posting.
AI QA `BLOCKED` (could not run) never blocks review. A status whose text
starts with `FAIL` does not by itself block APPROVE. An open change request
is reviewed, then DEFERRED `review_pending` when the diff is clean. A
dismissed change request is closed. Verdicts are APPROVE, REQUEST_CHANGES or
DEFER (CI, draft, conflict, active change request or blocking concern); never a COMMENT review.
Access and tooling errors are job-report notes, not Deferred comments.
The observation collection below is telemetry, not a replacement for that gate.
Apply the engine's [evidence rules](../../bulma-code-review/references/EVIDENCE.md)
within that same pass: preserve the checkout, verify the failure-case assertion
and its CI result, and check paired deployment compatibility when applicable.
Do not run a second review or publish a separate checklist.
The engine's `gate.py` decides whether an APPROVE posts; this node never
posts a review around it. A gate block, a DEFER, or a dismissal is an
engine outcome to report, not something to retry. Do not dismiss our approval
because a pass was blocked.
Draft / conflict / CI-red DEFER is expected — keep going to diagnose.
A CI-read failure: the engine reviews, then DEFERS `ci_unknown` unless it found a defect.
Manual `--draft` admits inspection subject to CI. A PR still in draft at
publication gets the existing draft DEFER.

After the engine publishes, fetch the PR's reviews, inline comments, and issue
comments (`gh api repos/<repo>/pulls/<n>/reviews|comments`,
`issues/<n>/comments`, `--paginate`). Record each human comment with
`../bulma-bus/scripts/observe.py --source reviewer --claim-true unknown` (path
from this skill's directory), passing `--ours-open` from the marker this run
just wrote.
[INSIGHTS.md](../../bulma-bus/INSIGHTS.md) has the rules. Ids already in the
file print `duplicate`, so a re-review adds only new comments. A failed write is
a chat note, never a reason to change the review.

## Learn from external concerns

Before the engine pass, read matching project `## Prevention` entries for
`review`, as required by its Phase 1. Compare current external concerns with
prior review evidence at the affected head. After the verdict, assess confirmed
gaps through [FEEDBACK.md](../../bulma-bus/FEEDBACK.md). A request for changes
alone is not confirmation; leave unverified concerns pending. Include bot
findings in assessments, while preserving human-only observation rules above.
For a confirmed external defect that recurred, apply the shared
[bad-example lookup](../../bulma-bus/FEEDBACK.md#find-existing-bad-examples)
unless the engine already assessed that cause on this SHA. Include verified
correction suggestions in the private report rather than posting again.
Reuse LSTM source keys and existing tasks. Never launch LSTM, a developer or QA
for this assessment. It cannot change or bypass the engine publication gate.

Only a proven Blocker/Major authorizes REQUEST_CHANGES. Report Medium/Low
findings with APPROVE when the code review is complete and its publication
gates pass. Record missing manual acceptance, QA or human sign-off as merge or
rollout guidance at the required stage. Apply engine verdict §6 before
classifying a question as blocking review context.
