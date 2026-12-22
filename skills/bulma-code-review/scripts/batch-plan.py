#!/usr/bin/env python3
"""Split a very large PR into review batches, then merge the batch results.

plan   reads the collected snapshot (files.json, PR_PATCH.diff, snapshot.json)
       and writes batches.json and batches/<NN>/{FILES.txt,PATCH.diff} for
       very large PRs or when --full-coverage is requested. Hotspot files go
       first; files from the same directory stay together.
merge  reads batches/<NN>/{coverage.json,findings.json} and writes the merged
       coverage.json and findings.json for the one review artifact. Exit 1
       when a batch is missing or left a file or required hunk unchecked.
"""
from __future__ import annotations

import argparse
import codecs
import hashlib
import importlib.util
import json
import re
import runpy
import subprocess
from collections import OrderedDict
from pathlib import Path

VERY_LARGE_FILES = 50
VERY_LARGE_CHURN = 5000
MAX_FILES = 15
MAX_CHURN = 1500
SEVERITY = {"blocker": 0, "major": 1, "medium": 2, "minor": 2, "nit": 3}
OID = re.compile(r"[0-9a-f]{40}")
GIT_B = re.compile(r'^diff --git ("a/(?:[^"\\]|\\.)*"|a/.+?) ("b/(?:[^"\\]|\\.)*"|b/.+)$')
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", re.M)
MECHANICAL_SUFFIXES = (".lock", ".snap", ".min.js", ".map", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp")
MECHANICAL_NAMES = frozenset({"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock"})


def _risk():
    path = Path(__file__).with_name("classify-risk.py")
    spec = importlib.util.spec_from_file_location("classify_risk", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def flat_files(directory: Path) -> list[dict]:
    pages = json.loads((directory / "files.json").read_text())
    return [item for page in pages for item in page]


def churn(item: dict) -> int:
    return int(item.get("additions") or 0) + int(item.get("deletions") or 0)


def mechanical(path: str) -> bool:
    lowered = path.lower()
    base = lowered.rsplit("/", 1)[-1]
    return base in MECHANICAL_NAMES or lowered.endswith(MECHANICAL_SUFFIXES) or "__snapshots__/" in lowered


def very_large(files: list[dict], snapshot: dict) -> tuple[bool, str]:
    total = sum(churn(f) for f in files)
    if snapshot.get("diff_source") == "local":
        return True, "api_diff_too_large"
    if len(files) > VERY_LARGE_FILES:
        return True, f"changed_files={len(files)}>{VERY_LARGE_FILES}"
    if total > VERY_LARGE_CHURN:
        return True, f"churn={total}>{VERY_LARGE_CHURN}"
    return False, f"changed_files={len(files)} churn={total}"


def split_patch(patch: str) -> dict[str, str]:
    """Map each changed path (new and old name) to its diff section."""
    sections: dict[str, str] = {}
    current: list[str] = []
    names: tuple[str, ...] = ()

    def flush():
        if names and current:
            text = "".join(current)
            for name in names:
                sections[name] = text

    for line in patch.splitlines(keepends=True):
        match = GIT_B.match(line.rstrip("\n"))
        if match:
            flush()
            current = [line]
            names = tuple(
                codecs.escape_decode(name[1:-1].encode())[0].decode("utf-8", "surrogateescape")[2:]
                if name.startswith('"') else name[2:]
                for name in match.groups()
            )
            continue
        current.append(line)
    flush()
    return sections


def group_key(path: str) -> str:
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else parts[0] if len(parts) > 1 else "."


def plan_batches(files: list[dict], max_files: int, max_churn: int) -> list[list[dict]]:
    risk = _risk()
    review = [f for f in files if not mechanical(f["filename"])]
    rest = [f for f in files if mechanical(f["filename"])]
    groups: "OrderedDict[str, list[dict]]" = OrderedDict()
    for item in review:
        groups.setdefault(group_key(item["filename"]), []).append(item)

    def rank(entry):
        key, items = entry
        high = any(risk.path_is_high(i["filename"]) for i in items)
        return (not high, -sum(churn(i) for i in items), key)

    batches: list[list[dict]] = []
    current: list[dict] = []
    size = 0
    for _, items in sorted(groups.items(), key=rank):
        items.sort(key=lambda i: (not risk.path_is_high(i["filename"]), -churn(i), i["filename"]))
        for item in items:
            if current and (len(current) >= max_files or size + churn(item) > max_churn):
                batches.append(current)
                current, size = [], 0
            current.append(item)
            size += churn(item)
    if current:
        batches.append(current)
    if rest:
        # Lockfiles, snapshots and assets: one batch, patch skim only.
        batches.append(rest)
    return batches


def hunk_counts(files, sections):
    counts = {}
    for item in files:
        path = item["filename"]
        section = sections.get(path)
        if section is None:
            raise ValueError(f"no diff section for {path}; refresh the pinned patch")
        hunks = HUNK.split(section)[1:]
        added = sum(line.startswith("+") for hunk in hunks for line in hunk.split("\n")[1:])
        deleted = sum(line.startswith("-") for hunk in hunks for line in hunk.split("\n")[1:])
        if (added, deleted) != (int(item.get("additions") or 0), int(item.get("deletions") or 0)):
            raise ValueError(f"diff line counts do not match the file list for {path}; refresh the pinned patch")
        counts[path] = len(hunks)
    return counts


def git(checkout, *args):
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(checkout), *args], capture_output=True)
    if result.returncode != 0:
        raise ValueError(f"pinned git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def merge_base(checkout, base, head):
    if not all(isinstance(oid, str) and OID.fullmatch(oid) for oid in (base, head)):
        raise ValueError("review scope requires exact commit IDs")
    bases = git(checkout, "merge-base", "--all", base, head).decode().split()
    if len(bases) != 1:
        raise ValueError("review scope requires a unique merge base")
    return bases[0]


def git_patch(checkout, old, head):
    diff = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
            "--ignore-submodules=none", "--submodule=short", "--src-prefix=a/", "--dst-prefix=b/")
    patch = git(checkout, *diff, "-U3", old, head).decode("utf-8", errors="replace")
    stats = git(checkout, *diff, "--numstat", "-z", old, head).decode("utf-8", errors="surrogateescape")
    files = []
    for stat in stats.rstrip("\0").split("\0") if stats else ():
        added, deleted, path = stat.split("\t", 2)
        files.append({"filename": path, "additions": int(added) if added != "-" else 0,
                      "deletions": int(deleted) if deleted != "-" else 0})
    return patch, files


def check_batches(manifest, counts):
    planned = {}
    for batch in manifest["batches"]:
        batch_counts = batch["hunk_counts"]
        if set(batch["files"]) != batch_counts.keys() or planned.keys() & batch_counts.keys():
            raise ValueError("batch file list does not match the pinned scope")
        planned.update(batch_counts)
    if planned != counts or manifest["changed_files"] != len(counts):
        raise ValueError("batch hunk counts do not match the pinned scope")


def batch_patch(paths, sections):
    return "".join(dict.fromkeys(sections[path] for path in paths if path in sections))


def legacy_baseline(archive, checkout, snapshot, base, prior):
    """Adopt a pre-scope review only when its exact published artifact and full ledger survive."""
    if not archive or prior["pass"] != "deep":
        return False
    try:
        old = json.loads((archive / "snapshot.json").read_text())
        review = json.loads((archive / "verified-review.json").read_text())
        manifest = json.loads((archive / "batches.json").read_text())
        if (old["repo"], old["pr"], old["head"]) != (snapshot["repo"], snapshot["pr"], prior["sha"]):
            return False
        if merge_base(checkout, old["base"], old["head"]) != base:
            return False
        if (review["html_url"], review["commit_id"], review["body"]) != (prior["url"], prior["sha"], prior["body"]):
            return False
        if manifest["reason"] != "full_coverage":
            return False
        patch = (archive / "PR_PATCH.diff").read_text(encoding="utf-8", errors="replace")
        check_batches(manifest, hunk_counts(flat_files(archive), split_patch(patch)))
        return merge(archive, write=False)[1]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def recorded_scope(checkout, base, head, mark):
    if mark.get("diff_base") != base or mark.get("preflight") != "1":
        return False
    if (mark.get("risk"), mark.get("critic")) not in (("low", "skip"), ("low", "ran"), ("high", "ran")):
        return False
    if mark.get("review_scope") == "full":
        return mark.get("pass") == "deep" and mark.get("from") == base
    start = mark.get("from", "")
    return (mark.get("review_scope") == "delta" and mark.get("pass") == "light"
            and start != head and OID.fullmatch(start)
            and merge_base(checkout, start, head) == start)


def complete_marker(mark):
    keys = mark.get("open", "").split("|")
    counts = [mark.get(name, "0") for name in ("blockers", "majors", "mediums")]
    if not all(re.fullmatch(r"[0-9]+", count) for count in counts):
        return False
    total = sum(map(int, counts))
    return keys == ["-"] if total == 0 else len(set(keys)) == len(keys) == total and not {"", "-"} & set(keys)


def scoped_inputs(directory, checkout, prior, archive):
    snapshot = json.loads((directory / "snapshot.json").read_text())
    head = snapshot["head"]
    base = merge_base(checkout, snapshot["base"], head)
    mode, start = "full", base
    source = None
    if prior:
        source = {key: prior[key] for key in ("sha", "url", "open")}
        source["body_sha256"] = hashlib.sha256(prior["body"].encode()).hexdigest()
        old = prior["sha"]
        mark = prior["marker"]
        if (old != head and prior["url"] and not prior["newer_unverified"] and OID.fullmatch(old)
                and mark.get("preflight") == "1" and complete_marker(mark)):
            try:
                continuous = merge_base(checkout, old, head) == old
                continuous = continuous and merge_base(checkout, snapshot["base"], old) == base
                if continuous and (recorded_scope(checkout, base, old, mark)
                                   or legacy_baseline(archive, checkout, snapshot, base, prior)):
                    mode, start = "delta", old
            except ValueError:
                pass
    if mode == "delta":
        patch, files = git_patch(checkout, start, head)
    else:
        patch = (directory / "PR_PATCH.diff").read_text(encoding="utf-8", errors="replace")
        files = flat_files(directory)
    risk = _risk().classify([item["filename"] for item in files], patch, len(files), sum(map(churn, files)))
    if snapshot.get("risk") == "high":
        risk = "high"
    scope = {"review_scope": mode, "diff_base": base, "from": start,
             "pass": "light" if mode == "delta" else "deep", "risk": risk}
    return snapshot, patch, files, {"marker": scope, "prior": source}


def verify_scope(directory, checkout, prior, archive, head, mark):
    if mark.get("reason") == "promote":
        snapshot = json.loads((directory / "snapshot.json").read_text())
        base = merge_base(checkout, snapshot["base"], snapshot["head"])
        old_mark = prior["marker"] if prior else {}
        if (not prior or prior["newer_unverified"] or not prior["body"].startswith("## ⏸️ Deferred:") or prior["sha"] != head
                or head != snapshot["head"] or prior["open"] != "-"
                or old_mark.get("policy") != mark.get("policy")
                or old_mark.get("reason") not in ("ci_red", "ci_unknown", "review_pending")
                or any(old_mark.get(key, "0") != "0" for key in ("blockers", "majors", "mediums"))
                or not recorded_scope(checkout, base, head, old_mark)
                or any(mark.get(key) != old_mark.get(key)
                       for key in ("review_scope", "diff_base", "from", "pass", "risk", "critic"))):
            raise ValueError("promotion requires a clean completed deferral on this same scope and head")
        return {"prior": None}
    snapshot, patch, files, scope = scoped_inputs(directory, checkout, prior, archive)
    manifest = json.loads((directory / "batches.json").read_text())
    if snapshot["head"] != head or manifest.get("scope") != scope:
        raise ValueError("scope plan is stale for the pinned head, base or previous review")
    if any(mark.get(key) != value for key, value in scope["marker"].items()):
        raise ValueError("published marker does not match the verified scope")
    sections = split_patch(patch)
    check_batches(manifest, hunk_counts(files, sections))
    if (directory / "PATCH.diff").read_text() != patch or any(
        (directory / batch["dir"] / "PATCH.diff").read_text() != batch_patch(batch["files"], sections)
        for batch in manifest["batches"]
    ):
        raise ValueError("planned patch does not match the pinned scope")
    if not merge(directory, write=False)[1]:
        raise ValueError("scope has unchecked files or hunks")
    return scope


def plan(directory: Path, max_files: int, max_churn: int, full_coverage: bool = False, *,
         checkout=None, prior=None, archive=None) -> dict:
    snapshot = json.loads((directory / "snapshot.json").read_text())
    out = directory / "batches.json"
    out.unlink(missing_ok=True)
    scope = None
    if checkout is not None:
        snapshot, patch, files, scope = scoped_inputs(directory, checkout, prior, archive)
        full_coverage = True
    else:
        files = flat_files(directory)
    large, reason = very_large(files, snapshot)
    if not large and not full_coverage:
        return {"batched": False, "reason": reason}
    if scope is None:
        patch = (directory / "PR_PATCH.diff").read_text(encoding="utf-8", errors="replace")
    sections = split_patch(patch)
    if full_coverage:
        reason = "full_coverage"
        counts = hunk_counts(files, sections)
    batches = plan_batches(files, max_files, max_churn)
    listing = []
    for index, batch in enumerate(batches, 1):
        folder = directory / "batches" / f"{index:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        for stale in ("coverage.json", "findings.json"):
            (folder / stale).unlink(missing_ok=True)
        paths = [item["filename"] for item in batch]
        (folder / "FILES.txt").write_text("\n".join(paths) + "\n")
        (folder / "PATCH.diff").write_text(batch_patch(paths, sections))
        listing.append({
            "id": f"{index:02d}",
            "dir": str(folder.relative_to(directory)),
            "files": paths,
            "churn": sum(churn(item) for item in batch),
            "mechanical": all(mechanical(p) for p in paths),
            "missing_patch": [p for p in paths if p not in sections],
        })
        if full_coverage:
            listing[-1]["hunk_counts"] = {path: counts[path] for path in paths}
    result = {"head": snapshot["head"], "base": snapshot["base"], "reason": reason,
              "changed_files": len(files), "batches": listing}
    summary = {"batched": True, "reason": reason, "batches": len(listing), "changed_files": len(files)}
    if scope is not None:
        (directory / "PATCH.diff").write_text(patch)
        (directory / "FILES.txt").write_text("".join(item["filename"] + "\n" for item in files))
        (directory / "carry-forward.json").unlink(missing_ok=True)
        result["scope"] = summary["scope"] = scope
        summary["hunks"] = sum(counts.values())
    out.write_text(json.dumps(result, indent=2))
    return summary


def finding_key(finding: dict) -> tuple:
    return (str(finding.get("path") or ""), str(finding.get("line") or ""),
            str(finding.get("title") or finding.get("class") or ""),
            str(finding.get("criterion") or ""), str(finding.get("evidence_url") or ""))


def merge(directory: Path, write=True) -> tuple[dict, bool]:
    manifest = json.loads((directory / "batches.json").read_text())
    snapshot = json.loads((directory / "snapshot.json").read_text())
    if manifest.get("head") != snapshot.get("head") or manifest.get("base") != snapshot.get("base"):
        return {"complete": False, "error": "batches.json is for another head or base; re-plan"}, False
    coverage: list[dict] = []
    findings: dict[tuple, dict] = {}
    missing_batches: list[str] = []
    uncovered: list[str] = []
    for batch in manifest["batches"]:
        folder = directory / batch["dir"]
        try:
            rows = json.loads((folder / "coverage.json").read_text())
            found = json.loads((folder / "findings.json").read_text())
        except (OSError, ValueError):
            missing_batches.append(batch["id"])
            uncovered.extend(batch["files"])
            continue
        if isinstance(found, dict):
            found = found.get("findings")
        if (not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                or not isinstance(found, list) or not all(isinstance(item, dict) for item in found)):
            missing_batches.append(batch["id"])
            uncovered.extend(batch["files"])
            continue
        expected = set(batch["files"])
        reported = {}
        for row in rows:
            path = row.get("path") or row.get("file")
            if path not in expected:
                continue
            if path in reported:
                reported[path] = None
                continue
            checked = row.get("checked")
            hunks = row.get("hunks")
            counts = batch.get("hunk_counts")
            if checked is not True and not (isinstance(checked, str) and checked.strip()):
                reported[path] = None
            elif counts is not None and (
                not isinstance(hunks, list)
                or not all(type(number) is int for number in hunks)
                or sorted(hunks) != list(range(1, counts[path] + 1))
            ):
                reported[path] = None
            else:
                reported[path] = dict(row, batch=batch["id"])
        uncovered.extend(path for path in batch["files"] if not reported.get(path))
        coverage.extend(row for row in reported.values() if row is not None)
        for item in found:
            key = finding_key(item)
            previous = findings.get(key)
            if previous is None or SEVERITY.get(item.get("severity"), 9) < SEVERITY.get(previous.get("severity"), 9):
                findings[key] = dict(item, batch=batch["id"])
    ordered = sorted(findings.values(), key=lambda f: (SEVERITY.get(f.get("severity"), 9), f.get("batch", "")))
    if write:
        (directory / "coverage.json").write_text(json.dumps(coverage, indent=2))
        (directory / "findings.json").write_text(json.dumps(ordered, indent=2))
    complete = not missing_batches and not uncovered
    summary = {
        "complete": complete,
        "batches": len(manifest["batches"]),
        "missing_batches": missing_batches,
        "uncovered": uncovered,
        "covered_files": len({r.get("path") or r.get("file") for r in coverage}),
        "changed_files": manifest["changed_files"],
        "findings": {sev: sum(1 for f in ordered if f.get("severity") == sev) for sev in SEVERITY},
    }
    return summary, complete


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("plan", "merge"))
    parser.add_argument("--dir", type=Path, required=True, help="review_dir with a collected snapshot")
    parser.add_argument("--max-files", type=int, default=MAX_FILES)
    parser.add_argument("--max-churn", type=int, default=MAX_CHURN)
    parser.add_argument("--full-coverage", action="store_true",
                        help="plan any PR size and require per-hunk coverage when merging that plan")
    parser.add_argument("--checkout", type=Path, help="plan full or delta coverage from pinned Git commits")
    parser.add_argument("--me", help="authenticated review author, required with --checkout")
    parser.add_argument("--prior-dir", type=Path, help="archived full-coverage snapshot for a legacy review")
    args = parser.parse_args()
    try:
        if args.action == "plan":
            prior = None
            if args.checkout:
                if not args.me:
                    parser.error("--checkout requires --me")
                history = runpy.run_path(str(Path(__file__).with_name("gate.py")))
                sources = {name: json.loads((args.dir / f"{name}.json").read_text()) for name in ("reviews", "comments")}
                prior = history["prior_code_artifact"](sources, args.me.lower())
            print(json.dumps(plan(args.dir, args.max_files, args.max_churn, args.full_coverage,
                                  checkout=args.checkout, prior=prior, archive=args.prior_dir)))
            return 0
        summary, complete = merge(args.dir)
        print(json.dumps(summary))
        return 0 if complete else 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
