#!/usr/bin/env python3
"""Mechanical gate in front of every review POST.

Reads the preflight cache in --dir and the review payload, then exits:
  0  post the payload as written
  1  blocked: DEFER instead (reasons on stdout, one per line)
  3  bot quorum: post the same body as a COMMENT review, not an APPROVE

Run it as `gate.py ... && gh api .../reviews -X POST --input "$PAYLOAD"`.
Missing or unreadable evidence blocks; it never passes.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

MARKER = re.compile(r"<!--\s*bulma-review:(.*?)-->", re.S)
PAIR = re.compile(r"(\w+)=(\S+)")
ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|\s*$", re.M)
REQUIRED_ROWS = ("Model", "Reasoning effort", "Reviewed head", "CI", "Review context", "Human sign-off", "Coverage")
BUILD_TEST = re.compile(
    r"\b(build|builds|test|tests|unit|integration|e2e|jest|vitest|playwright|cypress|pytest)\b", re.I
)
CI_RUN = re.compile(BUILD_TEST.pattern + r"|\bci\b", re.I)
FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale", "error"}
DECISIVE = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
DEEP_REASONS = {"coverage", "uncertainty", "critic_failed"}
# AI QA verdict prefix. FAIL needs human approval; BLOCKED (QA could not run) does not gate.
QA_FAIL = re.compile(r"^FAIL(ED)?\b", re.I)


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


def login(item: dict[str, Any]) -> str:
    return ((item.get("user") or item.get("actor") or {}).get("login") or "").lower()


def is_bot(user: dict[str, Any], bots: set[str]) -> bool:
    name = (user.get("login") or "").lower()
    return user.get("type") == "Bot" or name.endswith("[bot]") or name in bots


def room(reviews: list[dict[str, Any]], timeline: list[dict[str, Any]], me: str) -> list[str]:
    reasons = []
    latest: dict[str, dict[str, Any]] = {}
    for review in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        if review.get("state") in DECISIVE and login(review) != me:
            latest[login(review)] = review
    for who, review in latest.items():
        if review["state"] == "CHANGES_REQUESTED":
            reasons.append(f"open change request from {who}: {review.get('html_url', '')}")
    by_id = {r.get("id"): r for r in reviews}
    for event in timeline:
        if event.get("event") != "review_dismissed":
            continue
        dismissed = event.get("dismissed_review") or {}
        review = by_id.get(dismissed.get("review_id"))
        if dismissed.get("state", "").lower() != "changes_requested" or not review:
            continue
        reviewer = login(review)
        if reviewer in (me, login(event)):
            continue
        cleared = any(
            login(r) == reviewer and r.get("state") == "APPROVED"
            and (r.get("submitted_at") or "") > (event.get("created_at") or "")
            for r in reviews
        )
        if not cleared:
            reasons.append(f"change request from {reviewer} dismissed by {login(event)}, never cleared")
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


def threads(pages: Any, reviews: list[dict[str, Any]], head: str) -> list[str]:
    """Unresolved threads block, except notes from someone who approved this head.

    Their APPROVED review is the decision. A thread with no author still blocks.
    An approval on an older SHA does not cover a thread on the current head.
    """
    cleared = approved_on_head(reviews, head)
    reasons = []
    for page in pages if isinstance(pages, list) else [pages]:
        if page.get("errors") or not page.get("data"):
            raise Missing("threads.json has GraphQL errors or null data")
        nodes = page["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
        for node in nodes:
            if node.get("isResolved"):
                continue
            first = (node.get("comments", {}).get("nodes") or [{}])[0]
            if thread_author(first) in cleared:
                continue
            reasons.append(f"unresolved thread: {first.get('url', node.get('id'))}")
    return reasons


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


def optional_readiness_only(rollup: dict[str, Any], snapshot: dict[str, Any] | None) -> bool:
    """Prove the sole pending context is advisory for this exact pull request."""
    if not snapshot or any(not snapshot.get(k) or snapshot[k] != rollup.get(k)
                           for k in ("repo", "pr", "head", "base_ref")):
        return False
    nodes = rollup.get("contexts")
    if (not isinstance(nodes, list) or type(rollup.get("totalCount")) is not int
            or len(nodes) != rollup["totalCount"]):
        return False
    seen = set()
    advisory = False
    for node in nodes:
        if not isinstance(node, dict) or type(node.get("isRequired")) is not bool:
            return False
        key = node.get("id")
        if not isinstance(key, str) or not key or key in seen:
            return False
        seen.add(key)
        if node.get("__typename") == "CheckRun":
            if not node.get("name") or node.get("status") != "COMPLETED":
                return False
            if node.get("conclusion") == "SUCCESS":
                continue
            if not node["isRequired"] and node.get("conclusion") in ("SKIPPED", "NEUTRAL"):
                continue
            return False
        if node.get("__typename") != "StatusContext" or not node.get("context"):
            return False
        if node.get("state") == "SUCCESS":
            continue
        if (advisory or node["isRequired"] or node.get("state") != "PENDING"
                or node.get("context") != f"AI QA readiness (#{snapshot['pr']})"):
            return False
        advisory = True
    return advisory


def classify_ci(actions: dict[str, Any], rollup: dict[str, Any], snapshot=None) -> str:
    state = rollup_state(rollup)
    if state in {"FAILURE", "ERROR"}:
        return "failure"
    if actions.get("error"):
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

    readiness = (state == "PENDING" and actions.get("head") == rollup.get("head")
                 and len(runs) < 100 and optional_readiness_only(rollup, snapshot))
    for run in runs:
        if not isinstance(run, dict):
            return "unverified"
        label = f"{run.get('workflowName') or ''} {run.get('name') or ''}"
        jobs = run.get("jobs")
        if readiness:
            if run.get("headSha") != actions["head"]:
                bump("unverified")
            if CI_RUN.search(run.get("workflowName") or label):
                kind = job_kind(run.get("status"), run.get("conclusion"))
                if kind != "success":
                    bump("unverified" if kind == "unknown" else kind)
        if run.get("jobs_error"):
            kind = job_kind(run.get("status"), run.get("conclusion"))
            if CI_RUN.search(label) and kind in {"failure", "pending"}:
                bump(kind)
            else:
                bump("unverified")
            continue
        if not isinstance(jobs, list) or any(not isinstance(job, dict) for job in jobs):
            return "unverified"
        build_jobs = [job for job in jobs if BUILD_TEST.search(str(job.get("name") or ""))]
        if not build_jobs and (readiness or not BUILD_TEST.search(label)):
            continue
        if build_jobs:
            for job in build_jobs:
                kind = job_kind(job.get("status"), job.get("conclusion"))
                bump("unverified" if readiness and kind == "unknown" else kind)
        else:
            bump(job_kind(run.get("status"), run.get("conclusion")))
    result = overall or "unknown"
    if result == "failure":
        return "failure"
    if state in {"PENDING", "EXPECTED"}:
        return "success" if readiness and result == "success" else "pending"
    return result if state == "SUCCESS" else "unverified"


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


def ci(root: Path, head: str) -> dict[str, Any]:
    actions = load(root / "actions.json")
    statuses = flat(load(root / "statuses.json"))
    rollup = load(root / "rollup.json")
    snapshot = load(root / "snapshot.json") if (root / "snapshot.json").exists() else {}
    scope = load(root / "ci-scope.json") if (root / "ci-scope.json").exists() else {}
    reasons, status_green, status_block = [], False, False
    if actions.get("head") and actions.get("head") != head:
        reasons.append(f"actions evidence is not for {head}")
        actions = {**actions, "error": "head mismatch"}
    if rollup.get("head") and rollup.get("head") != head and not rollup.get("error"):
        reasons.append(f"status check rollup is not for {head}")
        rollup = {**rollup, "error": "head mismatch"}
    overall = classify_ci(actions, rollup, snapshot)
    advisory = overall == "success" and rollup_state(rollup) == "PENDING"
    for context, status in latest_by(statuses, "context", "created_at").items():
        if advisory and status.get("state") != "success":
            if status.get("state") == "pending" and context == f"AI QA readiness (#{snapshot['pr']})":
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
    result = {"ci_overall": overall, "rollup": rollup.get("state"), "reasons": reasons}
    if advisory and overall == "success":
        result["optional_pending"] = f"AI QA readiness (#{snapshot['pr']})"
    return result


def legacy_checks(checks: list[dict[str, Any]], statuses: list[dict[str, Any]], head: str) -> list[str]:
    reasons, green = [], False
    runs = latest_by([c for c in checks if c.get("head_sha") == head], "name", "id")
    for name, run in runs.items():
        title = ((run.get("output") or {}).get("title") or "").strip()
        if QA_FAIL.match(title):
            reasons.append(f"needs human approval: check {name} says {title}")
        if not BUILD_TEST.search(name):
            continue
        if run.get("status") != "completed":
            reasons.append(f"build/test check pending: {name}")
        elif run.get("conclusion") in FAILED:
            reasons.append(f"build/test check {run['conclusion']}: {name}")
        elif run.get("conclusion") == "success":
            green = True
    for context, status in latest_by(statuses, "context", "created_at").items():
        description = (status.get("description") or "").strip()
        if QA_FAIL.match(description):
            reasons.append(f"needs human approval: status {context} says {description}")
        if BUILD_TEST.search(context):
            if status.get("state") == "success":
                green = True
            else:
                reasons.append(f"build/test status {status.get('state')}: {context}")
    if not green:
        reasons.append(f"no successful build/test check ran on {head}")
    return reasons


def needs_deep(reviews: list[dict[str, Any]], comments: list[dict[str, Any]], me: str) -> bool:
    mine = [(r.get("submitted_at") or "", r.get("state"), r.get("body")) for r in reviews if login(r) == me]
    mine += [(c.get("created_at") or "", "DEFER", c.get("body")) for c in comments
             if login(c) == me and marker(c.get("body") or "")]
    pending = False
    for _, state, body in sorted(mine, key=lambda m: m[0]):
        mark = marker(body or "")
        if state == "CHANGES_REQUESTED" or (state == "DEFER" and mark.get("reason") in DEEP_REASONS):
            pending = True
        elif mark.get("pass") == "deep" and state != "DISMISSED":
            pending = False
    return pending


def template(body: str, head: str) -> list[str]:
    rows = {name.strip(): value for name, value in ROW.findall(body)}
    reasons = [f"template row missing: {name}" for name in REQUIRED_ROWS if name not in rows]
    for name in ("Model", "Reasoning effort"):
        if name in rows and not rows[name].strip():
            reasons.append(f"template row empty: {name}")
    if head not in rows.get("Reviewed head", ""):
        reasons.append("Reviewed head row does not name the live head")
    mark = marker(body)
    if mark.get("sha") != head or mark.get("preflight") != "1":
        reasons.append("marker missing, or its sha/preflight do not match the head")
    return reasons


def approval(args: argparse.Namespace, body: str, data: dict[str, Any]) -> list[str]:
    rows = {name.strip(): value for name, value in ROW.findall(body)}
    mark = marker(body)
    reasons = room(data["reviews"], data["timeline"], args.me)
    reasons += threads(data["threads"], data["reviews"], args.head)
    reasons += legacy_checks(data["checks"], data["statuses"], args.head)
    reasons += ci(Path(args.dir), args.head)["reasons"]
    signoff = load(Path(args.signoff)) if args.signoff else None
    if not isinstance(signoff, list):
        reasons.append("human sign-off evidence missing (--signoff)")
    if not rows.get("Review context", "").lower().startswith("clear"):
        reasons.append("Review context row is not clear")
    if mark.get("blockers") != "0" or mark.get("majors") != "0" or mark.get("open") != "-":
        reasons.append("marker still lists blockers, majors or open findings")
    if mark.get("risk") == "high" and mark.get("critic") != "ran":
        reasons.append(f"risk=high but critic={mark.get('critic', 'missing')}")
    if needs_deep(data["reviews"], data["comments"], args.me) and mark.get("pass") != "deep":
        reasons.append("approval after my own change request or coverage/uncertainty defer needs pass=deep")
    ledger = load(Path(args.ledger)) if args.ledger else None
    if not isinstance(ledger, dict):
        reasons.append("bound findings ledger missing (--ledger)")
    else:
        for bucket in ("kept", "body", "dropped"):
            for finding in ledger.get(bucket) or []:
                if finding.get("severity") not in ("blocker", "major"):
                    continue
                if bucket == "dropped" and finding.get("pre_existing") is True:
                    continue
                reasons.append(f"{finding['severity']} in ledger ({bucket}): {finding.get('title', '?')}")
    return reasons


def bot_quorum(reviews: list[dict[str, Any]], args: argparse.Namespace, bots: set[str]) -> bool:
    others: dict[str, dict[str, Any]] = {}
    for review in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        if review.get("state") in DECISIVE and login(review) != args.me:
            others[login(review)] = review
    approvers = [r for r in others.values() if r["state"] == "APPROVED" and r.get("commit_id") == args.head]
    return bool(approvers) and all(is_bot(r.get("user") or {}, bots) for r in approvers)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", required=True, help="preflight cache ($BULMA_ROOT/.bulma-code-review)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ci-only", action="store_true", help="print the preflight CI decision as JSON")
    mode.add_argument("--payload", help="review payload JSON about to be POSTed")
    parser.add_argument("--me", required=True)
    parser.add_argument("--head", required=True, help="live headRefOid")
    parser.add_argument("--signoff", help="classify-risk.py --human-signoff output")
    parser.add_argument("--ledger", help="bind-findings.py output for this pass")
    parser.add_argument("--bot-login", action="append", default=[], help="reviewer login that is a bot")
    args = parser.parse_args()
    args.me = args.me.lower()
    bots = {b.lower() for b in args.bot_login} | {args.me}
    root = Path(args.dir)
    if args.ci_only:
        try:
            result = ci(root, args.head)
        except (Missing, KeyError, TypeError, AttributeError) as exc:
            result = {"ci_overall": "unverified", "reasons": [f"gate could not read evidence: {exc}"]}
        print(json.dumps(result))
        return 0 if not result["reasons"] else 5 if result["ci_overall"] == "unverified" else 1
    try:
        payload = load(Path(args.payload))
        event, body = payload.get("event", ""), payload.get("body", "")
        reasons = template(body, args.head)
        if payload.get("commit_id") != args.head:
            reasons.append("payload commit_id is not the live head")
        if event == "APPROVE":
            data = {
                "reviews": flat(load(root / "reviews.json")),
                "comments": flat(load(root / "comments.json")),
                "timeline": flat(load(root / "timeline.json")),
                "threads": load(root / "threads.json"),
                "checks": flat(load(root / "checks.json"), "check_runs"),
                "statuses": flat(load(root / "statuses.json")),
            }
            reasons += approval(args, body, data)
    except (Missing, KeyError, TypeError, AttributeError) as exc:
        reasons = [f"gate could not read evidence: {exc}"]
        event = ""
    if reasons:
        print("\n".join(f"BLOCKED {reason}" for reason in reasons))
        return 1
    if event == "APPROVE" and bot_quorum(data["reviews"], args, bots):
        print("BOT_QUORUM only bot approvals on this head; post a COMMENT review instead")
        return 3
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
