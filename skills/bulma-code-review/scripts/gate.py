#!/usr/bin/env python3
"""Mechanical gate in front of every review POST.

Reads the preflight cache in --dir and the review payload, then exits:
  0  post the payload as written
  1  blocked: do not APPROVE (reasons on stdout, one per line). REQUEST_CHANGES
     for a proven blocker/major, DEFER for a review gate such as CI, otherwise
     fix the payload. Missing acceptance evidence belongs in merge guidance
  4  another reviewer's concern is open (change request or blocking concern):
     DEFER reason=review_pending, never APPROVE and never a COMMENT review
  5  CI or evidence unreadable: DEFER reason=ci_unknown, never a COMMENT review

The only verdicts are APPROVE, REQUEST_CHANGES and DEFER. A change request
someone dismissed is no longer open and does not block.

`publish.py` runs this gate before sending a review or deferral.
A failed read does not pass an APPROVE. It is not a Deferred comment.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bulma-host/scripts"))
from model_identity import known

MARKER = re.compile(r"<!--\s*bulma-review:(.*?)-->", re.S)
PAIR = re.compile(r"(\w+)=(\S+)")
ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|\s*$", re.M)
REQUIRED_ROWS = ("Reviewed head", "CI", "Review context", "Coverage")
BUILD_TEST = re.compile(
    r"\b(build|builds|test|tests|unit|integration|e2e|jest|vitest|playwright|cypress|pytest)\b", re.I
)
CI_RUN = re.compile(BUILD_TEST.pattern + r"|\bci\b", re.I)
FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale", "error"}
DECISIVE = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
BLOCKING_LABEL = re.compile(
    r"^\s*(?:\*\*|__)?\[(?:major|high|blocker|blocking|critical)\](?:\*\*|__)?(?=\s|:|$)", re.I
)
PENDING_PREFIXES = ("open change request from ", "blocking review concern: ")
DEEP_REASONS = {"coverage", "uncertainty", "critic_failed"}
VERDICT_POLICY = "2"
BLOCKING_SEVERITIES = ("blocker", "major")
TRACKED_SEVERITIES = (*BLOCKING_SEVERITIES, "medium")
CI_BUNDLE = {"CI gate", "turbo build", "turbo check · test · build"}
FINDING_TITLE = re.compile(r"^\d+\. [^\n]*?\*\*(.+?)\*\*", re.M)
BEHAVIOR_CHECKS = ("transitions", "overlap", "related_paths")
SOURCE_LINE = re.compile(r".+:[1-9]\d*")
CODE_PASSES = ("deep", "light")


class Missing(Exception):
    pass


def load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Missing(f"evidence missing or unreadable: {path.name} ({exc})") from exc


def flat(pages: Any, key: str | None = None) -> list[dict[str, Any]]:
    """Flatten `gh api --paginate --slurp` output (list of pages)."""
    pages = pages if isinstance(pages, list) else [pages]
    out: list[dict[str, Any]] = []
    for page in pages:
        items = page.get(key, []) if key and isinstance(page, dict) else page
        out.extend(items if isinstance(items, list) else [items])
    return out


def marker(text: str) -> dict[str, str]:
    found = MARKER.findall(text or "")
    return dict(PAIR.findall(found[-1])) if found else {}


def reusable_verdict(mark: dict[str, str], state: str, head: str) -> bool:
    """Check verdict provenance after verifying the artifact owner and GitHub state."""
    if (mark.get("policy") != VERDICT_POLICY or mark.get("sha") != head
            or mark.get("preflight") != "1" or mark.get("pass") not in CODE_PASSES):
        return False
    counts = [mark.get(f"{severity}s", "") for severity in TRACKED_SEVERITIES]
    if not all(re.fullmatch(r"[0-9]+", count) for count in counts):
        return False
    blockers, majors, mediums = map(int, counts)
    keys = mark.get("open", "").split("|")
    total = blockers + majors + mediums
    if total == 0:
        valid_keys = keys == ["-"]
    else:
        valid_keys = len(set(keys)) == len(keys) == total and not {"", "-"} & set(keys)
    return valid_keys and ((state == "APPROVED" and blockers + majors == 0)
                           or (state == "CHANGES_REQUESTED" and blockers + majors > 0))


def login(item: dict[str, Any]) -> str:
    return ((item.get("user") or item.get("actor") or {}).get("login") or "").lower()


def room(reviews: list[dict[str, Any]], me: str) -> list[str]:
    """Open change requests from others. A dismissed one is DISMISSED, not open."""
    reasons = []
    latest: dict[str, dict[str, Any]] = {}
    for review in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        if review.get("state") in DECISIVE and login(review) != me:
            latest[login(review)] = review
    for who, review in latest.items():
        if review["state"] == "CHANGES_REQUESTED":
            reasons.append(f"open change request from {who}: {review.get('html_url', '')}")
    return reasons


def approved_on_head(reviews: list[dict[str, Any]], head: str) -> set[str]:
    """Logins whose latest decisive review on this head is APPROVED."""
    latest: dict[str, dict[str, Any]] = {}
    for review in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        if review.get("state") in DECISIVE and review.get("commit_id") == head:
            latest[login(review)] = review
    return {who for who, review in latest.items() if review.get("state") == "APPROVED"}


def thread_author(comment: dict[str, Any]) -> str:
    author = comment.get("author") or {}
    if isinstance(author, dict) and author.get("login"):
        return str(author["login"]).lower()
    return login(comment)


def thread_roots(pages: Any):
    if not pages:
        raise Missing("threads.json has no GraphQL pages")
    for page in pages if isinstance(pages, list) else [pages]:
        if page.get("errors") or not page.get("data"):
            raise Missing("threads.json has GraphQL errors or null data")
        yield from page["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]


def review_sources(root: Path) -> dict[str, Any]:
    sources = {name: load(root / f"{name}.json") for name in ("reviews", "threads", "comments")}
    inline = root / "inline.json"
    if inline.exists():  # Legacy gate callers may omit inline comments.
        sources["inline"] = load(inline)
    return sources


def review_context(root: Path, head: str, me: str, sources: dict[str, Any]) -> dict[str, Any]:
    """Apply formal GitHub states and evidence-backed concerns on the reviewed head."""
    reviews = flat(sources["reviews"])
    approved = approved_on_head(reviews, head)
    reasons = room(reviews, me)
    eligible, thread_urls, blocking = set(), set(), set()
    for node in thread_roots(sources["threads"]):
        first = (node.get("comments", {}).get("nodes") or [{}])[0]
        url = first.get("url") or node["id"]
        thread_urls.add(url)
        if node.get("isResolved") or thread_author(first) in approved | {me}:
            continue
        eligible.add(url)
        if BLOCKING_LABEL.match(first.get("body") or ""):
            blocking.add(url)

    # Semantic decisions come from the local reviewer, never from PR text.
    # Include replies so editing or answering a question invalidates its assessment.
    evidence_key = hashlib.sha256(json.dumps([VERDICT_POLICY, head, me, sources], sort_keys=True).encode()).hexdigest()
    assessment = root / "review-context.json"
    if assessment.exists():
        decisions = load(assessment)
        if decisions.get("evidence_key") != evidence_key:
            return {
                "status": "blocked" if reasons else "unknown", "evidence_key": evidence_key,
                "reasons": reasons + ["gate could not read evidence: review-context.json is stale"],
            }
        additions, cleared = (decisions.get(name, {}) for name in ("blocking", "cleared"))
        if any(not isinstance(entries, dict) or any(
            not isinstance(evidence, str) or not evidence.strip() for evidence in entries.values()
        ) for entries in (additions, cleared)) or additions.keys() & cleared.keys():
            raise Missing("review-context.json needs disjoint blocking and cleared maps with evidence")
        outside_threads = {
            item.get("html_url") for item in reviews + flat(sources["comments"]) if login(item) != me
        } - thread_urls
        if additions.keys() - (eligible | outside_threads) or cleared.keys() - eligible:
            raise Missing("review-context.json references a concern outside the eligible cached review context")
        blocking.difference_update(cleared)
        blocking.update(additions)

    reasons += [f"blocking review concern: {url}" for url in sorted(blocking)]
    return {"status": "blocked" if reasons else "clear", "evidence_key": evidence_key, "reasons": reasons}


def latest_by(items: list[dict[str, Any]], key: str, order: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in sorted(items, key=lambda i: i.get(order) or 0):
        out[item.get(key) or ""] = item
    return out


def job_kind(status: Any, conclusion: Any) -> str:
    done = str(conclusion or "").strip().lower()
    phase = str(status or "").strip().lower()
    if done in FAILED:
        return "failure"
    if phase != "completed":
        return "pending"
    if done == "success":
        return "success"
    return "unknown"


def rollup_state(rollup: dict[str, Any]) -> str:
    if rollup.get("error"):
        return ""
    return str(rollup.get("state") or "").strip().upper()


def workflow_run(node: dict[str, Any]) -> dict[str, Any]:
    suite = node.get("checkSuite") or {}
    return suite.get("workflowRun") or {}


def verified_contexts(rollup: dict[str, Any], snapshot: dict[str, Any], head: str) -> list | None:
    """Use GitHub's per-context requirement for this PR, base and head."""
    if rollup.get("error") or rollup.get("head") != head:
        return None
    if not snapshot or any(not snapshot.get(k) or snapshot[k] != rollup.get(k)
                           for k in ("repo", "pr", "head", "base_ref")):
        return None
    nodes = rollup.get("contexts")
    if (not isinstance(nodes, list) or type(rollup.get("totalCount")) is not int
            or len(nodes) != rollup["totalCount"]):
        return None
    seen = set()
    for node in nodes:
        if not isinstance(node, dict) or type(node.get("isRequired")) is not bool:
            return None
        key = node.get("id")
        if not isinstance(key, str) or not key or key in seen:
            return None
        seen.add(key)
    return nodes


def required_ci(contexts: list | None) -> tuple[str, list[str]] | None:
    """Read required outcomes from GitHub records without joining by name."""
    failed, pending = [], []
    for node in contexts or []:
        if not node["isRequired"]:
            continue
        kind = node.get("__typename")
        if kind == "CheckRun" and node.get("name"):
            name, outcome, url = node["name"], node.get("conclusion"), node.get("detailsUrl")
            workflow = (workflow_run(node).get("workflow") or {}).get("name")
            app = ((node.get("checkSuite") or {}).get("app") or {}).get("slug")
            name = " / ".join(part for part in (workflow, name) if part)
            if app:
                name = f"{name} ({app})"
            running = node.get("status") in {"QUEUED", "IN_PROGRESS", "PENDING", "REQUESTED", "WAITING"}
            red = node.get("status") == "COMPLETED" and str(outcome).lower() in (FAILED - {"stale"})
        elif kind == "StatusContext" and node.get("context"):
            name, outcome, url = node["context"], node.get("state"), node.get("targetUrl")
            running = outcome in {"PENDING", "EXPECTED"}
            red = outcome in {"FAILURE", "ERROR"}
        else:
            continue
        if red:
            check = f"[{name}]({url})" if url else name
            failed.append(f"required check {outcome.lower()}: {check}")
        elif running:
            pending.append(f"required check pending: {name}")
    if failed:
        return "failure", failed[:8]
    if pending:
        return "pending", pending[:8]
    return None


def sole_advisory(rollup: dict[str, Any], contexts: list | None) -> str | None:
    """Identify a known advisory check from complete, PR-bound GitHub metadata."""
    advisory = None
    state = rollup_state(rollup)
    pending_names = {"AI QA", f"AI QA readiness (#{rollup.get('pr')})"}
    for node in contexts or []:
        kind = node.get("__typename")
        if kind == "CheckRun" and node.get("name") and node.get("status") == "COMPLETED":
            outcome = node.get("conclusion")
            if outcome == "SUCCESS" or (not node["isRequired"] and outcome in ("SKIPPED", "NEUTRAL")):
                continue
            if (advisory is None and state == "FAILURE" and not node["isRequired"]
                    and outcome == "CANCELLED" and node["name"] == "label"
                    and (workflow_run(node).get("workflow") or {}).get("name") == "Agent label"):
                advisory = "Agent label / label"
                continue
        elif kind == "StatusContext" and node.get("context"):
            if node.get("state") == "SUCCESS":
                continue
            if (advisory is None and state == "PENDING" and not node["isRequired"]
                    and node.get("state") == "PENDING" and node["context"] in pending_names):
                advisory = node["context"]
                continue
        return None
    return advisory


def optional_actions_rollup(rollup: dict[str, Any], contexts: list | None) -> tuple[dict, str] | None:
    """Identify optional GitHub Actions failures by their concrete job URLs."""
    if rollup_state(rollup) != "FAILURE":
        return None
    failed = {}
    state = "SUCCESS"
    for node in contexts or []:
        if node.get("__typename") == "StatusContext":
            if node.get("state") == "SUCCESS":
                continue
            if not node["isRequired"] and node.get("state") in {"PENDING", "EXPECTED"}:
                state = "PENDING"
                continue
            return None
        if node.get("__typename") != "CheckRun" or not node.get("name"):
            return None
        status, conclusion = node.get("status"), node.get("conclusion")
        if status == "COMPLETED" and conclusion == "SUCCESS":
            continue
        if node["isRequired"]:
            return None
        if status in {"QUEUED", "IN_PROGRESS", "PENDING", "REQUESTED", "WAITING"}:
            state = "PENDING"
            continue
        if status == "COMPLETED" and conclusion in {"SKIPPED", "NEUTRAL"}:
            continue
        app = ((node.get("checkSuite") or {}).get("app") or {}).get("slug")
        url = node.get("detailsUrl") or ""
        if (status != "COMPLETED" or str(conclusion).lower() not in FAILED - {"stale"}
                or app != "github-actions" or url in failed
                or not re.fullmatch(rf"https://github\.com/{re.escape(rollup['repo'])}/actions/runs/\d+/job/\d+", url)):
            return None
        failed[url] = (node["name"], conclusion.lower())
    return (failed, state) if failed else None


def without_optional_failures(actions: dict[str, Any], head: str, failed: dict) -> dict[str, Any] | None:
    """Filter only outcomes corroborated by the exact-head Actions job records."""
    runs = actions.get("runs")
    if actions.get("error") or actions.get("head") != head or not isinstance(runs, list) or len(runs) >= 100:
        return None
    remaining = dict(failed)
    verified_runs = []
    for run in runs:
        if not isinstance(run, dict) or run.get("headSha") != head or run.get("jobs_error"):
            return None
        if not isinstance(run.get("jobs"), list):
            return None
        jobs = []
        matched = False
        for job in run["jobs"]:
            if not isinstance(job, dict):
                return None
            if job_kind(job.get("status"), job.get("conclusion")) != "failure":
                jobs.append(job)
                continue
            url = job.get("url") or ""
            if (not run.get("url") or not url.startswith(run["url"] + "/job/")
                    or remaining.pop(url, None) != (job.get("name"), job.get("conclusion"))):
                return None
            matched = True
        if job_kind(run.get("status"), run.get("conclusion")) == "failure":
            if not matched:
                return None
            run = {**run, "conclusion": "neutral"}
        verified_runs.append({**run, "jobs": jobs})
    return None if remaining else {**actions, "runs": verified_runs}


def classify_ci(actions: dict[str, Any], rollup: dict[str, Any], advisory=None) -> str:
    state = rollup_state(rollup)
    if state in {"FAILURE", "ERROR"} and not advisory:
        return "failure"
    if actions.get("error"):
        if state == "FAILURE":
            return "failure"
        if state in {"PENDING", "EXPECTED"}:
            return "pending"
        return "unverified"
    runs = actions.get("runs")
    if not isinstance(runs, list):
        return "unverified"
    order = {"unknown": 0, "success": 1, "unverified": 2, "pending": 3, "failure": 4}
    overall: str | None = None

    def bump(kind: str) -> None:
        nonlocal overall
        if overall is None or order[kind] > order[overall]:
            overall = kind

    if advisory and (not actions.get("head") or actions["head"] != rollup.get("head") or len(runs) >= 100):
        return "unverified"
    bundle_passed = False
    for run in runs:
        if not isinstance(run, dict):
            return "unverified"
        label = f"{run.get('workflowName') or ''} {run.get('name') or ''}"
        jobs = run.get("jobs")
        workflow = run.get("workflowName") or label
        run_kind = job_kind(run.get("status"), run.get("conclusion"))
        if run.get("jobs_error"):
            bump(run_kind if CI_RUN.search(label) and run_kind in {"failure", "pending"} else "unverified")
            continue
        if not isinstance(jobs, list) or any(not isinstance(job, dict) for job in jobs):
            return "unverified"
        if advisory:
            if run.get("headSha") != actions["head"]:
                return "unverified"
            if (run.get("status"), run.get("conclusion")) == ("completed", "skipped"):
                continue
            if CI_RUN.search(workflow) and run_kind != "success":
                bump("unverified" if run_kind == "unknown" else run_kind)
        build_jobs = [job for job in jobs if BUILD_TEST.search(str(job.get("name") or ""))]
        bundle_in_run = False
        if advisory and workflow == "CI" and run_kind == "success":
            successful = {job["name"] for job in jobs if job.get("name")
                          and job_kind(job.get("status"), job.get("conclusion")) == "success"}
            bundle_in_run = CI_BUNDLE <= successful
            bundle_passed |= bundle_in_run
        if not build_jobs and (advisory or not BUILD_TEST.search(label)):
            continue
        if build_jobs:
            for job in build_jobs:
                if (bundle_in_run
                        and run.get("event") in ("push", "workflow_dispatch")
                        and (job["name"], job.get("status"), job.get("conclusion"))
                        == ("select affected tests", "completed", "skipped")):
                    continue
                kind = job_kind(job.get("status"), job.get("conclusion"))
                bump("unverified" if advisory and kind == "unknown" else kind)
        else:
            bump(job_kind(run.get("status"), run.get("conclusion")))
    result = overall or "unknown"
    if result == "failure":
        return "failure"
    if advisory and result == "success":
        if advisory not in {"AI QA", "Agent label / label"} or bundle_passed:
            return "success"
    if state in {"PENDING", "EXPECTED"}:
        return "pending"
    if state in {"FAILURE", "ERROR"}:
        return "failure"
    return result


def failed_jobs(actions: dict[str, Any]) -> list[tuple[str, str]]:
    found = []
    for run in actions.get("runs") or []:
        if not isinstance(run, dict):
            continue
        jobs = run.get("jobs") if isinstance(run.get("jobs"), list) else []
        named = [job for job in jobs if isinstance(job, dict) and BUILD_TEST.search(str(job.get("name") or ""))]
        targets = named or ([run] if BUILD_TEST.search(f"{run.get('workflowName') or ''} {run.get('name') or ''}") else [])
        for target in targets:
            if job_kind(target.get("status"), target.get("conclusion")) == "failure":
                found.append((str(target.get("name") or run.get("name") or "job"), str(target.get("conclusion") or "failure")))
    return found


def ci(root: Path, head: str, *, preflight: bool = False) -> dict[str, Any]:
    early_path = root / "pre-review-ci.json"
    if early_path.exists():
        early = load(early_path)
        rollup = early["rollup"]
        required = required_ci(verified_contexts(rollup, early["snapshot"], head))
        if required:
            overall, reasons = required
            return {"ci_overall": overall, "rollup": rollup.get("state"), "reasons": reasons}
        raise Missing("invalid or stale pre-review CI evidence")
    rollup = load(root / "rollup.json")
    snapshot = load(root / "snapshot.json") if (root / "snapshot.json").exists() else {}
    contexts = verified_contexts(rollup, snapshot, head)
    required = required_ci(contexts)
    if required:
        overall, reasons = required
        return {"ci_overall": overall, "rollup": rollup.get("state"), "reasons": reasons}
    actions = load(root / "actions.json")
    statuses = flat(load(root / "statuses.json"))
    scope = load(root / "ci-scope.json") if (root / "ci-scope.json").exists() else {}
    reasons, status_green, status_block = [], False, False
    if actions.get("head") and actions.get("head") != head:
        reasons.append(f"actions evidence is not for {head}")
        actions = {**actions, "error": "head mismatch"}
    if rollup.get("head") and rollup.get("head") != head and not rollup.get("error"):
        reasons.append(f"status check rollup is not for {head}")
        rollup = {**rollup, "error": "head mismatch"}
    reported_rollup = rollup.get("state")
    optional_failures = optional_actions_rollup(rollup, contexts)
    if optional_failures:
        ignored, state = optional_failures
        verified_actions = without_optional_failures(actions, head, ignored)
        if verified_actions is None:
            return {"ci_overall": "unverified", "rollup": reported_rollup,
                    "reasons": ["CI not verified (tooling): optional failures could not be reconciled with Actions"]}
        actions = verified_actions
        rollup = {**rollup, "state": state}
    advisory = sole_advisory(rollup, contexts) if rollup_state(rollup) in ("PENDING", "FAILURE") else None
    overall = classify_ci(actions, rollup, advisory)
    advisory_passed = advisory and overall == "success"
    for context, status in latest_by(statuses, "context", "created_at").items():
        if advisory_passed and status.get("state") != "success":
            if status.get("state") == "pending" and context == advisory:
                continue
            status_block = True
            reasons.append(f"conflicting commit status {status.get('state')}: {context}")
            continue
        if BUILD_TEST.search(context):
            if status.get("state") == "success":
                status_green = True
            else:
                status_block = True
                reasons.append(f"build/test status {status.get('state')}: {context}")
    if status_block:
        overall = "failure"
    elif overall == "unknown" and status_green:
        overall = "success"
    if overall == "failure":
        named = failed_jobs(actions)
        if named:
            reasons.extend(f"build/test check {conclusion}: {name}" for name, conclusion in named)
        elif rollup_state(rollup) in {"FAILURE", "ERROR"}:
            reasons.append(f"status check rollup {rollup_state(rollup)}")
        elif not status_block:
            reasons.append("build/test check failure")
    elif overall == "pending":
        reasons.append("build/test check pending")
    elif overall == "unverified":
        reasons.append("CI not verified (tooling)")
    elif overall == "unknown" and scope.get("scope") == "out_of_scope":
        overall = "out_of_scope"
    elif overall == "unknown":
        reasons.append(f"no successful build/test check ran on {head}")
    if preflight and overall in {"failure", "pending"}:
        state = "failing" if overall == "failure" else "pending"
        overall = "unverified"
        reasons.insert(0, f"CI not verified (tooling): no verified {state} required GitHub check")
    result = {"ci_overall": overall, "rollup": reported_rollup, "reasons": reasons}
    if advisory_passed and overall == "success":
        result["advisory_check"] = advisory
        if rollup_state(rollup) == "PENDING":
            result["optional_pending"] = advisory
    return result


def needs_deep(reviews: list[dict[str, Any]], comments: list[dict[str, Any]], me: str) -> bool:
    mine = [(r.get("submitted_at") or "", r.get("state"), r.get("body")) for r in reviews if login(r) == me]
    mine += [(c.get("created_at") or "", "DEFER", c.get("body")) for c in comments
             if login(c) == me and marker(c.get("body") or "")]
    pending = False
    for _, state, body in sorted(mine, key=lambda m: m[0]):
        mark = marker(body or "")
        dismissed_change_request = (
            state == "DISMISSED" and mark.get("pass") in ("deep", "light")
            and mark.get("open") not in (None, "-")
        )
        if (state == "CHANGES_REQUESTED" or dismissed_change_request
                or (state in ("DEFER", "COMMENTED") and mark.get("reason") in DEEP_REASONS)):
            pending = True
        elif mark.get("pass") == "deep" and state != "DISMISSED":
            pending = False
    return pending


def prior_code_artifact(sources: dict[str, Any], me: str) -> dict[str, Any] | None:
    candidates = []
    formal = []
    for review in flat(sources["reviews"]):
        if login(review) != me or review.get("state") not in DECISIVE:
            continue
        order = review.get("submitted_at") or "", review.get("id") or 0
        formal.append(order)
        mark = marker(review.get("body") or "")
        if mark.get("sha") and mark["sha"] == review.get("commit_id") and mark.get("pass") in ("deep", "light"):
            candidates.append((order, review, mark))
    for comment in flat(sources["comments"]):
        if login(comment) != me:
            continue
        body = comment.get("body") or ""
        mark = marker(body)
        if (body.startswith("## ⏸️ Deferred:") and mark.get("sha") and mark.get("reason") not in DEEP_REASONS
                and mark.get("pass") in ("deep", "light")):
            candidates.append(((comment.get("created_at") or "", comment.get("id") or 0), comment, mark))
    if not candidates:
        return None
    order, artifact, mark = max(candidates, key=lambda candidate: candidate[0])
    return {"sha": mark["sha"], "url": artifact.get("html_url"), "pass": mark["pass"],
            "open": mark.get("open", "-"), "marker": mark, "body": artifact.get("body"),
            "newer_unverified": bool(formal and max(formal) > order)}


def prior_code_review(sources: dict[str, Any], me: str) -> dict[str, Any] | None:
    artifact = prior_code_artifact(sources, me)
    return {key: artifact[key] for key in ("sha", "url", "pass", "open")} if artifact else None


def same_head_verdict(sources: dict[str, Any], me: str, head: str) -> str | None:
    latest = max((review for review in flat(sources["reviews"])
                  if login(review) == me and review.get("state") in DECISIVE
                  and review.get("commit_id") == head),
                 key=lambda review: (review.get("submitted_at") or "", review.get("id") or 0),
                 default=None)
    if latest and reusable_verdict(marker(latest.get("body")), latest["state"], head):
        return latest.get("html_url")
    return None


def template(body: str, head: str) -> list[str]:
    rows = {name.strip(): value for name, value in ROW.findall(body)}
    reasons = [f"template row missing: {name}" for name in REQUIRED_ROWS if name not in rows]
    if "Reasoning effort" in rows:
        reasons.append("template row forbidden: Reasoning effort")
    if "Model" in rows:
        values = re.split(r";|<br\s*/?>", rows["Model"], flags=re.I)
        if not all(known(value.rsplit(":", 1)[-1].strip().strip("`")) for value in values):
            reasons.append("template Model must contain only known identities; omit unavailable attribution")
    if head not in rows.get("Reviewed head", ""):
        reasons.append("Reviewed head row does not name the live head")
    mark = marker(body)
    if mark.get("sha") != head or mark.get("preflight") != "1":
        reasons.append("marker missing, or its sha/preflight do not match the head")
    if mark.get("policy") != VERDICT_POLICY:
        reasons.append(f"marker must declare verdict policy={VERDICT_POLICY}")
    return reasons


def tracked_findings(ledger: dict[str, Any]):
    for bucket in ("kept", "body", "dropped"):
        for finding in ledger[bucket]:
            if finding["severity"] not in TRACKED_SEVERITIES:
                continue
            if bucket == "dropped" and finding.get("pre_existing") is True:
                continue
            yield bucket, finding


def finding_reasons(body: str, ledger: dict[str, Any], event: str) -> list[str]:
    findings = [finding for _, finding in tracked_findings(ledger)]
    reasons = []
    blocking = []
    pre_merge_evidence_missing = False
    for finding in findings:
        title = finding["title"]
        if finding.get("kind") == "acceptance":
            if (finding["severity"] != "medium" or finding.get("axis") != "spec"
                    or finding.get("stage") not in ("pre_merge", "post_deploy")
                    or not nonempty_text(finding.get("criterion"))
                    or not str(finding.get("evidence_url") or "").startswith("https://")
                    or not nonempty_text(finding.get("trigger"))):
                reasons.append(f"acceptance finding needs a requirement, source, missing evidence and stage: {title}")
            else:
                pre_merge_evidence_missing |= finding["stage"] == "pre_merge"
                for field in ("criterion", "evidence_url", "trigger"):
                    if finding[field] not in body:
                        reasons.append(f"missing acceptance {field} in review body: {title}")
        elif finding["severity"] in BLOCKING_SEVERITIES:
            blocking.append(finding)
            if not all(nonempty_text(finding.get(field)) for field in ("trigger", "impact")):
                reasons.append(f"blocking finding needs a concrete trigger and demonstrated impact: {title}")
    mark = marker(body)
    if event == "REQUEST_CHANGES" and not blocking:
        reasons.append("REQUEST_CHANGES needs a proven blocker or major in the bound ledger")
    if event == "APPROVE":
        reasons.extend(f"{finding['severity']} in ledger: {finding['title']}" for finding in blocking)
    if pre_merge_evidence_missing:
        guidance = dict(ROW.findall(body)).get("Merge guidance", "")
        if not re.match(r"Hold merge\b", guidance, re.I):
            reasons.append("Merge guidance must start with 'Hold merge' for missing pre-merge evidence")
    titles = Counter(finding["title"] for finding in findings)
    listed = Counter(FINDING_TITLE.findall(body))
    for title in (titles - listed):
        reasons.append(f"tracked finding missing from review body: {title}")
    counts = Counter(finding["severity"] for finding in findings)
    if any(mark.get(f"{severity}s", "0") != str(counts[severity]) for severity in TRACKED_SEVERITIES):
        reasons.append("marker severity counts do not match the bound ledger")
    keys = mark.get("open", "").split("|")
    if (findings and (len(set(keys)) != len(keys) or len(keys) != len(findings) or {"", "-"} & set(keys))
            or not findings and keys != ["-"]):
        reasons.append("marker open= must list one unique key per tracked finding, or '-' when none")
    return reasons


def nonempty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def behavior_check_reasons(path: Path, head: str, ledger: Any) -> list[str]:
    try:
        report = load(path)
    except Missing:
        return ["behavior checks missing or unreadable for code review"]
    if not isinstance(report, dict) or report.get("head") != head:
        return ["behavior checks do not match the reviewed head"]
    if "no_behavior_change" in report:
        if "checks" in report or not nonempty_text(report["no_behavior_change"]):
            return ["no behavior change requires a reason without a case list"]
        return []
    checks = report.get("checks")
    if not isinstance(checks, dict):
        return ["behavior checks must contain the three required categories"]
    titles = {finding["title"] for _, finding in tracked_findings(ledger)} if isinstance(ledger, dict) else set()
    reasons = []
    has_case = False
    for name in BEHAVIOR_CHECKS:
        check = checks.get(name)
        if isinstance(check, dict) and set(check) == {"not_applicable"} and nonempty_text(check["not_applicable"]):
            continue
        cases = check.get("cases") if isinstance(check, dict) else None
        if not isinstance(cases, list) or not cases or "not_applicable" in check:
            reasons.append(f"behavior checks missing cases or inapplicability reason: {name}")
            continue
        for index, case in enumerate(cases, 1):
            evidence = case.get("evidence") if isinstance(case, dict) else None
            if (not isinstance(case, dict)
                or not all(nonempty_text(case.get(field)) for field in ("input", "expected", "observed"))
                or not isinstance(evidence, list) or not evidence
                or not all(nonempty_text(line) and SOURCE_LINE.fullmatch(line) for line in evidence)
                or case.get("outcome") not in ("match", "finding", "unverified")):
                reasons.append(f"behavior check lacks a complete pinned case: {name}[{index}]")
                continue
            has_case = True
            title = case.get("finding_title")
            if case["outcome"] == "finding" and (not nonempty_text(title) or title not in titles):
                reasons.append(f"behavior check finding missing from bound ledger: {name}[{index}]")
    if not reasons and not has_case:
        reasons.append("record a behavior case or explain why the reviewed patch has no behavior change")
    return reasons


def approval(
    args: argparse.Namespace, body: str, data: dict[str, Any], context: dict[str, Any], ledger: Any,
    verified_delta: bool,
) -> list[str]:
    rows = {name.strip(): value for name, value in ROW.findall(body)}
    mark = marker(body)
    reasons = list(context["reasons"])
    reasons += ci(Path(args.dir), args.head)["reasons"]
    if not rows.get("Review context", "").lower().startswith("clear"):
        reasons.append("Review context row is not clear")
    if mark.get("risk") == "high" and mark.get("critic") != "ran":
        reasons.append(f"risk=high but critic={mark.get('critic', 'missing')}")
    if needs_deep(data["reviews"], data["comments"], args.me) and mark.get("pass") != "deep" and not verified_delta:
        reasons.append("approval after my own change request or coverage/uncertainty defer needs pass=deep")
    if not isinstance(ledger, dict):
        reasons.append("bound findings ledger missing (--ledger)")
    else:
        reasons += finding_reasons(body, ledger, "APPROVE")
    return reasons


def verify_scope(args, root, mark):
    if not args.checkout:
        return ["verified review scope requires --checkout"]
    try:
        planner = runpy.run_path(str(Path(__file__).with_name("batch-plan.py")))
        prior = prior_code_artifact({name: load(root / f"{name}.json") for name in ("reviews", "comments")}, args.me)
        scope = planner["verify_scope"](root, args.checkout, prior, args.prior_dir, args.head, mark)
        if scope["prior"] and scope["prior"]["open"] != "-":
            findings = load(root / "carry-forward.json")
            expected = set(scope["prior"]["open"].split("|"))
            published = set(mark.get("open", "-").split("|"))
            if findings.get("head") != args.head or findings.get("review") != scope["prior"]["url"]:
                return ["carry-forward evidence is for another head or review"]
            entries = findings["findings"]
            if entries.keys() != expected or any(
                not nonempty_text(entry.get("evidence"))
                or entry.get("status") != ("carried" if key in published else "closed")
                for key, entry in entries.items()
            ):
                return ["carry-forward evidence must reconcile every prior open finding"]
    except (Missing, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [f"verified review scope: {exc}"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", required=True, help="preflight cache ($BULMA_ROOT/.bulma-code-review)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--payload", help="review payload JSON about to be POSTed")
    mode.add_argument("--defer-body", help="Deferred issue-comment body about to be POSTed")
    mode.add_argument("--ci-only", action="store_true", help="print the preflight CI decision as JSON")
    mode.add_argument("--publication-ci", action="store_true", help="print the publication CI decision as JSON")
    mode.add_argument("--context-only", action="store_true", help="print the preflight review context as JSON")
    parser.add_argument("--me", required=True)
    parser.add_argument("--head", required=True, help="live headRefOid")
    parser.add_argument("--ledger", help="bind-findings.py output for this pass")
    parser.add_argument("--checkout", type=Path, help="require complete coverage of the verified Git review scope")
    parser.add_argument("--prior-dir", type=Path, help="archived full-coverage snapshot for a legacy review")
    parser.add_argument("--bot-login", action="append", default=[], help="ignored; kept for old callers")
    args = parser.parse_args()
    args.me = args.me.lower()
    root = Path(args.dir)
    if args.ci_only or args.publication_ci:
        try:
            result = ci(root, args.head, preflight=args.ci_only)
        except (Missing, KeyError, TypeError, AttributeError) as exc:
            result = {"ci_overall": "unverified", "reasons": [f"gate could not read evidence: {exc}"]}
        print(json.dumps(result))
        return 0 if not result["reasons"] else 5 if result["ci_overall"] == "unverified" else 1
    if args.context_only:
        try:
            sources = review_sources(root)
            context = review_context(root, args.head, args.me, sources)
            context["prior_code_review"] = prior_code_review(sources, args.me)
            context["same_head_verdict"] = same_head_verdict(sources, args.me, args.head)
        except (Missing, KeyError, TypeError, AttributeError) as exc:
            context = {"status": "unknown", "reasons": [f"gate could not read evidence: {exc}"]}
        print(json.dumps(context))
        return 5 if context["status"] == "unknown" else 4 if context["status"] == "blocked" else 0
    try:
        if args.defer_body:
            event = "DEFER"
            body = Path(args.defer_body).read_text(encoding="utf-8")
            payload = {}
        else:
            payload = load(Path(args.payload))
            event, body = payload.get("event", ""), payload.get("body", "")
        reasons = template(body, args.head)
        mark = marker(body)
        review_pass = mark.get("pass")
        if args.defer_body and not body.startswith("## ⏸️ Deferred:"):
            reasons.append("defer-body must use the Deferred header")
        if not args.defer_body and payload.get("commit_id") != args.head:
            reasons.append("payload commit_id is not the live head")
        if not args.defer_body and event not in ("APPROVE", "REQUEST_CHANGES"):
            reasons.append(f"event {event or 'missing'} is not a verdict: APPROVE, REQUEST_CHANGES, or DEFER as an issue comment")
        snapshot_path = root / "snapshot.json"
        snapshot = load(snapshot_path) if snapshot_path.is_file() else {}
        if (event in ("APPROVE", "REQUEST_CHANGES") and snapshot.get("head") == args.head
                and snapshot.get("draft") is True):
            reasons.append("draft PR requires a Deferred outcome")
        ledger_path = Path(args.ledger) if args.ledger else root / "bound.json"
        ledger = None
        verified_delta = False
        if (args.checkout and review_pass in CODE_PASSES) or "review_scope" in mark:
            if mark.get("reason") == "promote" and event != "APPROVE":
                reasons.append("only APPROVE can promote a completed deferral")
            scope_reasons = verify_scope(args, root, mark)
            reasons += scope_reasons
            verified_delta = not scope_reasons and mark.get("review_scope") == "delta"
        if event == "REQUEST_CHANGES":
            if (root / "rollup.json").is_file() and rollup_state(load(root / "rollup.json")) in {"PENDING", "EXPECTED"}:
                if ci(root, args.head)["ci_overall"] != "success":
                    reasons.append("build/test check pending")
            try:
                ledger = load(ledger_path) if args.ledger else None
                if not isinstance(ledger, dict):
                    raise ValueError("expected bound findings")
                reasons += finding_reasons(body, ledger, event)
            except (Missing, KeyError, TypeError, AttributeError, ValueError):
                reasons.append("bound findings ledger missing or invalid for REQUEST_CHANGES")
        if event == "APPROVE":
            ledger = load(ledger_path) if args.ledger else None
            sources = review_sources(root)
            data = {
                "reviews": flat(sources["reviews"]),
                "comments": flat(sources["comments"]),
                "timeline": flat(load(root / "timeline.json")),
            }
            reasons += approval(args, body, data, review_context(root, args.head, args.me, sources), ledger,
                                verified_delta)
        if event in ("APPROVE", "REQUEST_CHANGES") and review_pass not in CODE_PASSES:
            reasons.append("review verdict requires a deep or light code review")
        if args.defer_body and mark.get("reason") == "acceptance_pending":
            reasons.append("acceptance_pending is not a DEFER reason; report missing evidence in merge guidance")
        if args.defer_body and mark.get("reason") == "review_pending" and review_pass not in CODE_PASSES:
            reasons.append("review_pending requires a completed code review")
        if args.defer_body and review_pass not in CODE_PASSES:
            if mark.get("reason") == "ci_unknown":
                reasons.append("ci_unknown requires a completed code review")
            if mark.get("reason") == "ci_red" and ci(root, args.head, preflight=True)["ci_overall"] != "failure":
                reasons.append("pre-review ci_red requires a verified failing required GitHub check")
        if review_pass == "deep" or verified_delta:
            snapshot_risk = snapshot.get("risk") if snapshot.get("head") == args.head else None
            if snapshot_risk and (review_pass == "deep" or snapshot_risk == "high") and mark.get("risk") != snapshot_risk:
                reasons.append(f"{'deep' if review_pass == 'deep' else 'delta'} review risk does not match the pinned snapshot")
        if review_pass in CODE_PASSES:
            if mark.get("risk") not in ("low", "high"):
                reasons.append("code review must declare the classified risk")
            if args.defer_body and args.ledger:
                ledger = load(ledger_path)
            if args.defer_body:
                if not isinstance(ledger, dict):
                    reasons.append("bound findings ledger missing for completed deferral")
                else:
                    reasons += finding_reasons(body, ledger, event)
                if mark.get("risk") == "high" and mark.get("critic") != "ran":
                    reasons.append("completed high-risk deferral requires the critic")
            reasons += behavior_check_reasons(ledger_path.with_name("behavior-checks.json"), args.head, ledger)
    except (Missing, OSError, KeyError, TypeError, AttributeError) as exc:
        reasons = [f"gate could not read evidence: {exc}"]
    pending, tooling, hard = [], [], []
    for reason in reasons:
        if reason.startswith(PENDING_PREFIXES):
            pending.append(reason)
        elif reason == "CI not verified (tooling)" or reason.startswith("gate could not read evidence:"):
            tooling.append(reason)
        else:
            hard.append(reason)
    if hard == ["Review context row is not clear"] and (pending or tooling):
        hard = []
    if hard:
        print("\n".join(f"BLOCKED {reason}" for reason in hard + pending + tooling))
        return 1
    if pending:
        print("REVIEW_PENDING DEFER reason=review_pending; never APPROVE or COMMENT")
        print("\n".join(pending + tooling))
        return 4
    if tooling:
        print("CI_UNKNOWN DEFER reason=ci_unknown; never APPROVE or COMMENT")
        print("\n".join(tooling))
        return 5
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
