#!/usr/bin/env python3
"""Publish a gated GitHub review or deferral once on the review host."""

from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from gate import marker

EVENTS = {"APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED"}
FIELDS = "url body author { login }"
REVIEW_FIELDS = FIELDS + " state commit { oid }"
ADD_COMMENT = f"""
mutation($input: AddCommentInput!) {{
  addComment(input: $input) {{ commentEdge {{ node {{ {FIELDS} }} }} }}
}}
"""
ADD_REVIEW = f"""
mutation($input: AddPullRequestReviewInput!) {{
  addPullRequestReview(input: $input) {{ pullRequestReview {{ {REVIEW_FIELDS} }} }}
}}
"""


class PublicationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Target:
    repo: str
    number: int
    head: str
    login: str
    event: str

    @property
    def review(self):
        return self.event in EVENTS

    @property
    def url(self):
        return f"https://github.com/{self.repo}/pull/{self.number}"

    @property
    def endpoint(self):
        resource = f"pulls/{self.number}/reviews" if self.review else f"issues/{self.number}/comments"
        return f"repos/{self.repo}/{resource}"

    def key(self, body):
        # Rewording a retry cannot reserve a second copy of the same verdict or deferral.
        reason = "" if self.review else marker(body).get("reason", "")
        return digest(json.dumps([self.repo.lower(), self.number, self.head, self.login.lower(), self.event, reason]))


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict
    body: dict

    def primary_core_limit(self):
        message = str(self.body.get("message", "")).lower()
        return (
            self.status in (403, 429)
            and self.headers.get("x-ratelimit-resource") == "core"
            and self.headers.get("x-ratelimit-remaining") == "0"
            and self.headers.get("x-ratelimit-reset", "").isdigit()
            and "retry-after" not in self.headers
            and message.startswith("api rate limit exceeded")
            and "secondary" not in message
        )

    def rejected(self):
        return self.status in (400, 401, 403, 404, 405, 410, 422, 429)

    def failure(self, transport):
        retry = self.headers.get("retry-after")
        wait = f"; Retry-After={retry}" if retry and retry.isdigit() else ""
        return PublicationError(f"GitHub {transport} rejected publication (HTTP {self.status}){wait}")


def digest(text):
    return sha256(text.replace("\r\n", "\n").encode()).hexdigest()


def request(endpoint, payload):
    # Only the caller decides whether a failed request can be replayed.
    command = ["gh", "api", "--hostname", "github.com", "--include", "--method", "POST", endpoint, "--input", "-"]
    try:
        result = subprocess.run(command, input=json.dumps(payload), capture_output=True, text=True,
                                check=False, timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        raise PublicationError("GitHub request outcome unavailable") from None
    header, separator, body = result.stdout.partition("\n\n")
    match = re.match(r"HTTP/[\d.]+ (\d{3})\b", header)
    # A missing/malformed response is ambiguous even if gh returned an error.
    if not separator or not match:
        raise PublicationError("GitHub response status unavailable")
    status = int(match[1])
    headers = dict(re.findall(r"(?im)^([\w-]+):[ \t]*([^\r\n]+)", header.lower()))
    try:
        decoded = json.loads(body)
    except ValueError:
        decoded = None
    if not isinstance(decoded, dict) or (result.returncode and 200 <= status < 300 and not decoded.get("errors")):
        raise PublicationError("GitHub response body unavailable")
    return Response(status, headers, decoded)


def graph(query, **variables):
    return request("graphql", {"query": query, "variables": variables})


def graph_data(response):
    if response.status != 200 or response.body.get("errors") or not isinstance(response.body.get("data"), dict):
        raise response.failure("GraphQL")
    return response.body["data"]


def rest_receipt(item):
    return {key: item[key] for key in ("id", "html_url", "body", "user", "state", "commit_id") if key in item}


def graph_receipt(item, review):
    url = item["url"]
    anchor = "pullrequestreview" if review else "issuecomment"
    match = re.search(rf"#{anchor}-([0-9]+)$", url)
    result = {"id": int(match[1]) if match else None, "html_url": url, "body": item["body"], "user": item["author"]}
    if review:
        result.update(state=item["state"], commit_id=(item["commit"] or {}).get("oid"))
    return result


def matches(target, receipt, body_hash):
    user = receipt.get("user") or {}
    body = receipt.get("body")
    anchor = "pullrequestreview" if target.review else "issuecomment"
    return (
        isinstance(body, str)
        and digest(body) == body_hash
        and str(user.get("login", "")).lower() == target.login.lower()
        and type(receipt.get("id")) is int
        and receipt["id"] > 0
        and str(receipt.get("html_url", "")).lower() == f"{target.url}#{anchor}-{receipt['id']}".lower()
        and (not target.review or (
            receipt.get("commit_id") == target.head and receipt.get("state") == EVENTS[target.event]
        ))
    )


def lookup(target, body_hash, *, for_write, require_draft=False):
    connection = "reviews" if target.review else "comments"
    fields = REVIEW_FIELDS if target.review else FIELDS
    query = f"""
    query($owner: String!, $name: String!, $number: Int!, $cursor: String) {{
      viewer {{ login }}
      repository(owner: $owner, name: $name) {{
        pullRequest(number: $number) {{
          id url headRefOid state isDraft
          {connection}(first: 100, after: $cursor) {{
            pageInfo {{ hasNextPage endCursor }}
            nodes {{ {fields} }}
          }}
        }}
      }}
    }}
    """
    owner, name = target.repo.split("/")
    cursor = None
    cursors = set()
    while True:
        response = graph(query, owner=owner, name=name, number=target.number, cursor=cursor)
        data = graph_data(response)
        pull = data["repository"]["pullRequest"]
        if data["viewer"]["login"].lower() != target.login.lower() or pull["url"].lower() != target.url.lower():
            raise PublicationError("GitHub target or posting identity changed")
        page = pull[connection]
        for item in page["nodes"]:
            if item:
                receipt = graph_receipt(item, target.review)
                if matches(target, receipt, body_hash):
                    return receipt, None
        info = page["pageInfo"]
        if for_write and (pull["headRefOid"] != target.head or pull["state"] != "OPEN"):
            raise PublicationError("PR head or state changed before GraphQL publication")
        if for_write and require_draft and pull.get("isDraft") is not True:
            raise PublicationError("PR is no longer verified as draft")
        if not for_write and info["hasNextPage"] is False:
            return None, None
        remaining = response.headers.get("x-ratelimit-remaining", "")
        if for_write and (not remaining.isdigit() or int(remaining) == 0):
            raise PublicationError("No verified GraphQL quota for publication")
        if info["hasNextPage"] is False:
            return None, pull["id"]
        cursor = info["endCursor"]
        if not cursor or cursor in cursors:
            raise PublicationError("Incomplete GitHub publication history")
        cursors.add(cursor)


def review_input(payload):
    if set(payload) - {"event", "body", "commit_id", "comments"}:
        raise PublicationError("Review payload has fields without an equivalent GraphQL input")
    threads = []
    for item in payload.get("comments", []):
        if set(item) - {"path", "body", "line", "side", "start_line", "start_side"}:
            raise PublicationError("Unsupported GraphQL inline review anchor")
        if not {"path", "body", "line", "side"} <= set(item) or item["side"] not in ("LEFT", "RIGHT"):
            raise PublicationError("Unsupported GraphQL inline review anchor")
        thread = {key: item[key] for key in ("path", "body", "line", "side")}
        if "start_line" in item or "start_side" in item:
            if "start_line" not in item or item.get("start_side") not in ("LEFT", "RIGHT"):
                raise PublicationError("Incomplete inline review range")
            thread.update(startLine=item["start_line"], startSide=item["start_side"])
        threads.append(thread)
    return {"event": payload["event"], "body": payload["body"], "commitOID": payload["commit_id"], "threads": threads}


def save_receipt(db, key, receipt):
    with db:
        db.execute("UPDATE publication SET receipt=? WHERE intent=? AND receipt IS NULL",
                   (json.dumps(receipt), key))
    return receipt


def release(db, key):
    with db:
        db.execute("DELETE FROM publication WHERE intent=? AND receipt IS NULL", (key,))


def check_draft(target):
    query = """
    query($owner: String!, $name: String!, $number: Int!) {
      viewer { login }
      repository(owner: $owner, name: $name) {
        pullRequest(number: $number) { url headRefOid state isDraft }
      }
    }
    """
    owner, name = target.repo.split("/")
    data = graph_data(graph(query, owner=owner, name=name, number=target.number))
    pull = data["repository"]["pullRequest"]
    if (data["viewer"]["login"].lower() != target.login.lower()
            or not pull or pull["url"].lower() != target.url.lower()
            or pull["headRefOid"] != target.head or pull["state"] != "OPEN"
            or pull.get("isDraft") is not True):
        raise PublicationError("PR is no longer verified as draft on the pinned head")


def publish(db, target, payload):
    body_hash = digest(payload["body"])
    key = target.key(payload["body"])
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS publication(
            intent TEXT PRIMARY KEY, body_hash TEXT NOT NULL, receipt TEXT
        )""")
        claim = db.execute("INSERT OR IGNORE INTO publication VALUES (?,?,NULL)", (key, body_hash)).rowcount
        original_hash, saved = db.execute("SELECT body_hash, receipt FROM publication WHERE intent=?", (key,)).fetchone()
    if not claim:
        receipt, _ = lookup(target, original_hash, for_write=False)
        if receipt is None:
            if saved:
                raise PublicationError(f"Previous publication no longer matches: {json.loads(saved)['html_url']}")
            raise PublicationError("Previous write is still unconfirmed; no new write sent")
        save_receipt(db, key, receipt)
        if original_hash != body_hash:
            raise PublicationError(f"This publication already has different text: {receipt['html_url']}")
        return receipt

    draft = not target.review and marker(payload["body"]).get("reason") == "draft"
    if draft:
        try:
            check_draft(target)
        except (PublicationError, KeyError, TypeError, AttributeError):
            release(db, key)
            raise
    response = request(target.endpoint, payload)
    if response.status == 201:
        receipt = rest_receipt(response.body)
    elif response.primary_core_limit():
        # The REST POST was definitively rejected. Reads here leave no unknown write.
        try:
            inputs = review_input(payload) if target.review else {"body": payload["body"]}
            existing, node = lookup(target, body_hash, for_write=True, require_draft=draft)
        except (PublicationError, KeyError, TypeError, AttributeError):
            release(db, key)
            raise
        if existing is not None:
            return save_receipt(db, key, existing)
        if target.review:
            response = graph(ADD_REVIEW, input={**inputs, "pullRequestId": node})
            item = graph_data(response)["addPullRequestReview"]["pullRequestReview"]
        else:
            response = graph(ADD_COMMENT, input={**inputs, "subjectId": node})
            item = graph_data(response)["addComment"]["commentEdge"]["node"]
        receipt = graph_receipt(item, target.review)
    else:
        if response.rejected():
            release(db, key)
        raise response.failure("REST")
    if not matches(target, receipt, body_hash):
        raise PublicationError("GitHub did not return conclusive evidence of publication; do not resend")
    return save_receipt(db, key, receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--me", required=True)
    parser.add_argument("--ledger")
    parser.add_argument("--checkout")
    parser.add_argument("--prior-dir")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--payload", type=Path)
    mode.add_argument("--defer-body", type=Path)
    args = parser.parse_args()
    if (not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo) or args.pr < 1
            or not re.fullmatch(r"[0-9a-f]{40}", args.head)
            or not re.fullmatch(r"[A-Za-z0-9_\[\]-]+", args.me)):
        parser.error("invalid GitHub publication identity")
    command = [sys.executable, str(Path(__file__).with_name("gate.py")),
               "--dir", str(args.dir), "--head", args.head, "--me", args.me]
    for name in ("ledger", "checkout", "prior_dir"):
        if value := getattr(args, name):
            command.extend(("--" + name.replace("_", "-"), value))
    try:
        original = (args.payload or args.defer_body).read_bytes()
        with TemporaryDirectory(prefix="bulma-publication-") as folder:
            path = Path(folder) / "input"
            path.write_bytes(original)
            command.extend(("--payload" if args.payload else "--defer-body", str(path)))
            result = subprocess.run(command, stdout=sys.stderr, check=False)
            if result.returncode:
                return result.returncode
            text = path.read_text(encoding="utf-8")
        payload = json.loads(text) if args.payload else {"body": text}
        target = Target(args.repo, args.pr, args.head, args.me, payload.get("event", "DEFER"))
        os.umask(0o077)
        home = Path(os.environ.get("BULMA_HOME") or Path.home() / ".bulma")
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(home / "github-publications.sqlite3", timeout=30)) as db:
            receipt = publish(db, target, payload)
        print(json.dumps(receipt))
    except (PublicationError, OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Publication stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
