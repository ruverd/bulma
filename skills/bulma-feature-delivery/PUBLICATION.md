# Publication evidence

For a push or PR/MR, the Graph Engineer owns the final validation plan, gate
verdicts and retries. Local-only completion follows the existing local gates.
Keep the publication proof JSON beside STATE, outside the checkout. It is the
machine-readable result of the existing gates. Earlier ticket proofs and
playbook baseline artifacts stay in STATE.

## During final validation

Resolve the destination commit from the fetched origin base. Keep it fixed
across quality, review, tester and evidence. Integrate it before validating.
Take a snapshot before each final gate and repeat afterward:

```bash
python3 <fd-skill>/scripts/publication.py snapshot --repo "$WORKTREE" \
  --head "$HEAD_BRANCH" --base "$BASE_BRANCH" --base-sha "$BASE_SHA"
```

Compare the two snapshots' `candidate` and `source`. Keep the opening snapshot
only if both fields match. Start each gate after the previous one completes. Record the gate's actual result with that snapshot.
A product edit during quality needs a new snapshot and a pass over the updated
tree. Do the same for any gate interrupted by a source or base change. Start
the evidence snapshot before checking the selected playbook and capturing
its final artifacts. The
snapshot computes the tree Git would commit, including new files, using a
temporary index. A later commit with that tree and the same base can publish.

For a stack, pass `--stack-start "$START_SHA"` throughout. A child still runs
floor and scoped checks against the assigned start SHA. The umbrella also
passes `--stack-final` and runs those checks against the actual destination
SHA. When the default branch has advanced, check the combined merge candidate
in a disposable checkout, preserve the stack's integrated history, and put
that integrated candidate on the assigned branch for final validation.

Before running final tester commands, record the required argv by check name
using the existing [tester plan](nodes/tester.md). Include `floor` and `scoped`
from the bundled scripts. Capture each through `runtime.py run` with direct
argv. Begin both built-in argv with `python3 <absolute-script> --repo
<absolute-worktree> --base <resolved-check-base-sha>`, using the same Python
installation as the publication helper. Add normal scoped options after
that prefix. Include the scoped helper even when no scoped checks apply. In
that case it records the ordinary empty prevention and not-applicable coverage
results. Apply the same feature rules and coverage scope as any other tester
run.

Final tester receipts must come from the recorded final tester attempt.
If a resumed run has lost its execution environment, start a new tester
attempt for dynamic checks. Keep the existing runtime rules for deterministic
reuse within the tester and for the scoped helper's inputs. Publication reads
the original capture and its log hash. It does not call `runtime.py check`
against the new commit.

Write the proof as one JSON object:

| Key | Fields |
|---|---|
| `version` | `1` |
| `quality` | `snapshot`, `result: ok` from quality |
| `review` | `snapshot`, `spec_verdict: pass`, `quality_verdict: pass` from final review |
| `tester` | `snapshot`, `hard_gate: pass`, `required` (check name → argv array), `receipts` (same names → absolute runtime result paths) |
| `evidence` | `snapshot`, `result: ok or skipped` as permitted by the evidence node, `fragment` (absolute path), `fragment_sha256` (hex digest of the saved PR evidence fragment), `artifacts` (absolute path → SHA-256 for each required final artifact, empty when none apply) |

A `snapshot` is the JSON returned by the command. Save the proof path as
`publication_proof` in STATE. Record skipped and CI-only check decisions in
STATE as usual. The final review and evidence attestations still come from
their respective nodes. The helper verifies their binding to the publication
candidate and checks the required runtime receipts.

## After commit and rebase

Call `publication.py push` on the assigned branch, passing the same
`--repo`, `--head`, `--base` and any stack options, plus `--proof
"$PUBLICATION_PROOF"`. For a stack use both `--expected-head` (empty when
absent) and `--expected-base` from reconciliation. For a non-stack push that
needs to replace previously published history after a rebase, use `--rebased
--expected-head "$ORIGINAL_REMOTE_HEAD"`. The helper pins the verified commit
in the refspec and uses the original task-branch lease. A retry against an
already published identical head is a no-op.

Use `publication.py check` on the same branch and proof immediately before
creating or updating a PR/MR. This read-only command also requires the checked
commit to be the live source ref. It applies to an existing open draft as well
as a new PR. For stacks pass `--expected-base` and the snapshot's stack options.
Git cannot lock the remote base across a client check and a forge request.
The helper re-reads it just before the push, and the forge step checks again.

The helper returns JSON and an exit status:

| Exit | Result | Graph Engineer action |
|---|---|---|
| 0 | `current` | Continue with the verified head and base. |
| 1 | `revalidate` | Invalidate the affected proof, follow `next` and re-run downstream gates. On candidate drift from `review`, refresh affected quality before review. |
| 2 | `blocked` | Reconcile ref drift or recover tooling within the current limits. Escalate if verification remains blocked. |

Missing legacy proof starts at review, with quality refreshed when needed.
A revalidation request consumes the existing attempt allowance for the
validation step, without using a coder fix round. A fresh review or test
failure takes its normal fix edge. Stop when the applicable limits run out.
