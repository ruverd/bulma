# 4b. Batched review

Batches give very large PRs a full review within the per-batch reading budget.
A host that requires complete coverage can use batches for any size of full
PR diff or verified delta.

## When

Run after [fetch.md](fetch.md) §4.0 on a **deep** pass:

```bash
python3 scripts/batch-plan.py plan --dir "$REVIEW_DIR"
```

When the caller requires whole-diff coverage, add `--full-coverage` to
the plan command. This checks that the pinned patch and changed-file stats
agree and records the number of text hunks for each file in `batches.json`.
Refresh the pinned diff if the patch is incomplete.

| Output | Action |
|---|---|
| `"batched": false` | stay on the normal deep pass and its caps |
| `"batched": true` | follow this node |

The script marks a PR very large when one of these holds:

- more than 50 changed files
- more than 5000 changed lines (additions + deletions)
- GitHub refused the full diff (HTTP 406), so `snapshot.json` has
  `diff_source=local`

Default light passes never batch. Verified light passes always batch the
selected delta. Use the plan's `FILES.txt` and `PATCH.diff` for review. Keep
`PR_PATCH.diff` and `PR_FILES.txt` for preflight, PR context and finding placement.

## Plan

`batches.json` lists batches of at most 15 files and about 1500 changed lines.
Hotspot files go first (auth, permissions, billing, migrations, public API,
secrets), and files from the same directory stay together. Lockfiles,
snapshots and binary assets go in one final `mechanical` batch that gets a
patch skim only. Each `batches/<NN>/` holds `FILES.txt` and the `PATCH.diff`
cut from the selected patch. `missing_patch` lists files with no text diff
(binaries, pure renames); cover them from the file list.

## Run the batches

Phase 1 (`AC.md`, spec checklist) runs **once** on the main thread before any
batch. Every batch reviews against that same `AC.md`.

Spawn one fresh worker per batch ([bulma-host](../../bulma-host/SKILL.md)
`spawn_worker`), at most 4 at a time. Pass paths, never diff text:

- `REVIEW_DIR`, the batch dir, `HEAD_SHA`, `AC.md`
- the axes in [review.md](review.md) and [EVIDENCE.md](../references/EVIDENCE.md)
- the pinned review checkout, if available, for
  [contract discovery](../references/EVIDENCE.md#contract-discovery) with
  `--batch` set to the active batch dir
- the constraint: **review only the files in this batch's `FILES.txt`; read
  source at `HEAD_SHA`; do not post anything on GitHub; do not spawn workers**

Each batch has the deep caps of [SKILL.md](../SKILL.md) §Caps on its own: 15
full-file Reads, 8 caller queries. A Read outside the batch is allowed only to
follow a caller or contract of a file in the batch, within those caps.
In complete coverage mode, inspect all hunks, including generated-file hunks,
and continue across additional reads if the budget interrupts a caller or
contract trace. Consolidate the affected behavior before verdict.

Each worker writes, in its batch dir:

- `coverage.json` — one row per file in `FILES.txt`: `{"path", "checked"}`
- `findings.json` — the findings from [review.md](review.md), before binding

Under `--full-coverage`, include `"hunks": [1, 2, ...]` in each row. List the
one-based indices of the hunks actually inspected, in that file's patch
section. Use `[]` for a patch section without text hunks after inspecting its
metadata. Set `checked` to the work performed on that file. Merge checks
that the reported indices match the plan. The ledger records reviewer
attestations and does not prove the quality of the analysis.

A host without workers runs the batches one after another on the main thread,
clearing file bodies from context between batches. Same outputs.

## Merge

```bash
python3 scripts/batch-plan.py merge --dir "$REVIEW_DIR"
```

The script writes the merged `coverage.json` and `findings.json` (deduplicated,
blockers first) into `REVIEW_DIR`. On success, the parent reconciles these
findings with the re-verified carry-forward entries. Combine findings that
share a cause and fix, preserving all affected `instances`. Keep independent
failures as separate findings even when they fall under the same class or
file. Complete [Phase 9d](review.md#phase-9d--behavior-checks-across-files)
on the full patch and add its findings to the merged list. Continue at Phase 10
(bind) with `PR_PATCH.diff` and the consolidated findings.

| Exit | Meaning |
|---|---|
| 0 | every batch finished, every file has a checked row and, for a full-coverage plan, every text hunk is accounted for |
| 1 | a batch failed or left coverage gaps. Re-run the affected batches and merge again. If coverage remains incomplete, publish nothing and name the gaps in the private report |
| 2 | manifest missing or for another head; re-plan |

The critic ([critic.md](critic.md)), verdict and publication run once on the
consolidated ledger. Publish every confirmed material finding together. The
nit cap applies to the whole PR.

## Publish

One review artifact for the whole PR, same template
([publish.md](publish.md)). Never one review per batch. The `Pass` row reads
`deep, batched (N batches)` or `light, verified delta from <sha7>`. The
`Coverage` row names the diff scope and counts files and hunks across all
batches. The Coverage details table adds a `Batch` column. Include
`batches=N` in the marker.
