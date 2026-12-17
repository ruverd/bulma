#!/usr/bin/env python3
"""Find advisory contract consumers and test doubles in the pinned Git tree."""
from __future__ import annotations

import argparse
import json
import re
import runpy
import shutil
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath

SCOPE = runpy.run_path(str(Path(__file__).with_name("batch-plan.py")))
EXTENSIONS = "ts tsx js jsx mts cts mjs cjs py go rs rb java kt cs php swift vue svelte graphql gql proto json yaml yml".split()
SOURCE = tuple(f"*.{ext}" for ext in EXTENSIONS)
SUFFIXES = tuple(f".{ext}" for ext in EXTENSIONS)
EXCLUDE = (":(glob,exclude)**/vendor/**", ":(glob,exclude)**/node_modules/**",
           ":(glob,exclude)**/dist/**", ":(glob,exclude)**/package-lock.json")
DECLARATION = re.compile(r"\b(?:function|def|func|class|interface|type|enum|const)\s+([A-Za-z_]\w{2,})\b", re.ASCII)
ROUTE = re.compile(r'''["'`](/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_{}:.-]+)+)["'`]''')
TEST = re.compile(r"(?:^|[/._-])(?:tests?|specs?|mocks?|fixtures?|__tests__|__mocks__)(?:[/._-]|$)", re.I)
GENERIC = {"index", "main", "route", "routes", "handler", "handlers", "api", "client",
           "server", "service", "types", "schema", "test", "mock", "fixture", "utils"}
SEED_LIMIT = 6
MATCH_LIMIT = 8


def git(checkout, *args):
    return subprocess.run(["git", "--no-replace-objects", "--no-optional-locks", "-C", str(checkout), *args],
                          capture_output=True, timeout=10, check=False)


def distinct(items):
    return list(dict.fromkeys(items))


def module(path):
    name = PurePosixPath(path).stem
    return name if re.fullmatch(r"[a-zA-Z][\w-]{2,63}", name, re.ASCII) and name.lower() not in GENERIC else ""


def seeds(patch, paths):
    sections = SCOPE["split_patch"](patch)
    found = []
    for path in sorted(paths):
        if not path.endswith(SUFFIXES) or TEST.search(path):
            continue
        section = sections.get(path, "")
        first_hunk = SCOPE["HUNK"].search(section)
        if not first_hunk:
            continue
        lines = section[first_hunk.start():].splitlines()
        edited = "\n".join(line[1:] for line in lines if line.startswith(("+", "-")))
        routes = distinct(ROUTE.findall(edited) + ROUTE.findall("\n".join(lines)))[:3]
        symbols = distinct(DECLARATION.findall(edited) + DECLARATION.findall(
            "\n".join(line for line in lines if line.startswith(("@@", " ")))))[:4]
        stem = module(path)
        terms = distinct(routes + symbols + ([stem] if stem else []))
        if terms:
            found.append((path, terms, symbols, bool(routes)))
    return sorted(found, key=lambda seed: (not seed[3], not seed[2], seed[0]))


def matches(checkout, head, terms):
    if not terms:
        return []
    patterns = []
    for term in distinct(terms)[:24]:
        escaped = re.sub(r"([.\[\]\\*^$+?{}()|])", r"\\\1", term)
        pattern = escaped + "([/'\"" + chr(96) + "?#]|$)" if term.startswith("/") else (
            f"(^|[^[:alnum:]_-]){escaped}([^[:alnum:]_-]|$)")
        patterns.extend(("-e", pattern))
    return grep(checkout, head, patterns, SOURCE)


def grep(checkout, head, patterns, pathspecs):
    result = git(checkout, "grep", "-z", "-n", "-I", "-m", "1", "--no-textconv",
                 "--no-recurse-submodules", "-E", *patterns, head, "--", *pathspecs, *EXCLUDE)
    if result.returncode not in (0, 1):
        raise ValueError("pinned Git search failed")
    rows = re.findall(rb"([^\0]+)\0(\d+)\0[^\n]*\n", result.stdout)
    return sorted((path.decode(errors="surrogateescape")[len(head) + 1:], int(line))
                  for path, line in rows)


def pinned_lines(checkout, head, path):
    # Bound reads before loading a matched blob. No working-tree files or filters.
    size = git(checkout, "cat-file", "-s", f"{head}:{path}")
    if size.returncode or int(size.stdout) > 256_000:
        return []
    blob = git(checkout, "cat-file", "blob", f"{head}:{path}")
    return blob.stdout.decode(errors="replace").split("\n") if not blob.returncode else []


def graph_hits(checkout, head, selected):
    julius = shutil.which("julius")
    queries = [(path, symbol) for path, _, symbols, _ in selected for symbol in symbols[:1]][:4]
    if not julius:
        return "unavailable", {}
    if not queries:
        return "no-symbols", {}

    def pinned_checkout():
        revision = git(checkout, "rev-parse", "HEAD")
        status = git(checkout, "status", "--porcelain", "--untracked-files=normal")
        return revision.stdout.strip() == head.encode() and not status.returncode and not status.stdout

    hits = {}
    try:
        if not pinned_checkout():
            return "checkout-mismatch", {}
        deadline = time.monotonic() + 10
        with tempfile.TemporaryDirectory(prefix="bulma-contract-graph-") as cache:
            prefix = [julius, "--dir", cache]
            subprocess.run(prefix + ["build", "--no-reuse", "--no-gitignore", "--no-ignore", str(checkout)],
                           capture_output=True, check=True, timeout=10)
            for path, symbol in queries:
                result = subprocess.run(prefix + ["callers", "--no-refresh", "--json", "--in", path,
                                                  "--depth", "2", symbol, str(checkout)],
                                        capture_output=True, check=True,
                                        timeout=max(0.01, deadline - time.monotonic()))
                for group in json.loads(result.stdout)["matches"]:
                    for hit in group["hits"][:MATCH_LIMIT]:
                        span = re.fullmatch(r"L(\d+)(?:-L\d+)?", hit["span"] or "")
                        if span:
                            hits.setdefault(path, []).append((hit["path"], int(span[1])))
        if pinned_checkout():
            return "searched", hits
        return "checkout-mismatch", {}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return "failed", {}


def discover(checkout, head, patch, paths, changed):
    selected = seeds(patch, paths)
    graph, graph_candidates = graph_hits(checkout, head, selected[:SEED_LIMIT]) if selected else ("not-needed", {})
    leads = []
    limited = len(selected) > SEED_LIMIT
    for seed, terms, _, _ in selected[:SEED_LIMIT]:
        candidates = {}

        def collect(hits, method):
            for path, line in hits:
                if path != seed:
                    candidates.setdefault(path, (line, method))

        # Literal lookup complements structural edges, including cross-language
        # routes and test fixtures with no graph edges.
        collect(matches(checkout, head, terms), "pinned-match")
        for path, line in sorted(graph_candidates.get(seed, [])):
            if 0 < line <= len(pinned_lines(checkout, head, path)):
                collect([(path, line)], "julius")
        # Follow a wrapper, then a consumer, by their module names and nearby
        # declarations. Keep tests in the results but out of the expansion.
        expanded = {seed}
        for _ in range(2):
            frontier = [(path, line) for path, (line, _) in candidates.items()
                        if path not in expanded and not TEST.search(path)]
            limited |= len(frontier) > MATCH_LIMIT
            next_terms = []
            for path, line in frontier[:MATCH_LIMIT]:
                expanded.add(path)
                stem = module(path)
                if stem:
                    next_terms.append(stem)
                before = pinned_lines(checkout, head, path)[max(0, line - 41):line]
                declarations = DECLARATION.findall("\n".join(before))
                next_terms.extend(declarations[-1:])
            collect(matches(checkout, head, next_terms), "linked-match")

        # A co-located mock can contain only payload data. Match the names of
        # modules already reached, with no broad search for generic fixture names.
        neighbors = []
        runtime_paths = [path for path in candidates if not TEST.search(path)]
        limited |= len(runtime_paths) > MATCH_LIMIT
        for path in [seed, *runtime_paths[:MATCH_LIMIT]]:
            stem = module(path)
            if stem:
                parent = PurePosixPath(path).parent
                for prefix in ("", "__mocks__/", "__tests__/", "fixtures/"):
                    root = (parent / prefix).as_posix()
                    # Git glob magic keeps '*' within one directory.
                    root = re.sub(r"([*?\[\]\\])", r"\\\1", root)
                    pattern = f"{root}/{stem}.*" if root != "." else f"{stem}.*"
                    neighbors.append(f":(top,glob){pattern}")
        if neighbors:
            collect(((path, line) for path, line in grep(checkout, head, ("-e", "[^[:space:]]"), neighbors)
                     if TEST.search(path)), "nearby-test")

        for is_test, limit in ((False, 3), (True, 2)):
            relevant = [(path, line, method) for path, (line, method) in candidates.items()
                        if path not in changed and bool(TEST.search(path)) == is_test]
            limited |= len(relevant) > limit
            for path, line, method in relevant[:limit]:
                leads.append({"seed": seed, "path": path, "line": line, "method": method,
                              "kind": "test-or-mock" if is_test else "consumer"})
    return {"head": head, "graph": graph, "limited": limited, "candidates": leads}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--dir", type=Path, required=True, help="review snapshot directory")
    parser.add_argument("--batch", type=Path, help="active batch directory, if batched")
    args = parser.parse_args()
    head = None
    try:
        head = json.loads((args.dir / "snapshot.json").read_text())["head"]
        if not SCOPE["OID"].fullmatch(head) or git(args.checkout, "cat-file", "-e", f"{head}^{{commit}}").returncode:
            raise ValueError("pinned commit unavailable")
        active = args.batch or args.dir
        patch = (active / "PATCH.diff").read_text(errors="replace")
        changed = set((args.dir / "FILES.txt").read_text().splitlines())
        paths = set((active / "FILES.txt").read_text().splitlines())
        result = discover(args.checkout.resolve(), head, patch, paths, changed)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        result = {"head": head, "unavailable": str(error), "candidates": []}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
