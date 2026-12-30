"""Transport and duplicate prevention for Bulma's GitHub publisher."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/bulma-code-review/scripts"))
import publish as pub

HEAD = "a" * 40
COMMENT = pub.Target("acme/widgets", 17, HEAD, "t800", "DEFER")
REVIEW = pub.Target("acme/widgets", 17, HEAD, "t800", "REQUEST_CHANGES")
BODY = f"Deferred\n<!-- bulma-review: reason=ci_red sha={HEAD} -->"
DRAFT_BODY = (
    f"## ⏸️ Deferred: {COMMENT.repo}#{COMMENT.number}\n\n"
    "Code review was skipped because this pull request is a draft.\n\n"
    f"<!-- bulma-review: reason=draft pass=none sha={HEAD} -->"
)
PRIMARY = pub.Response(403, {
    "x-ratelimit-resource": "core", "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1800000000",
}, {"message": "API rate limit exceeded for user ID 123."})
DB_ID = 7_993_615_834


def receipt(target, body=BODY):
    anchor = "pullrequestreview" if target.review else "issuecomment"
    result = {"id": DB_ID, "html_url": f"{target.url}#{anchor}-{DB_ID}", "user": {"login": target.login}, "body": body}
    if target.review:
        result.update(commit_id=target.head, state=pub.EVENTS[target.event])
    return result


def artifact(target, body=BODY):
    saved = receipt(target, body)
    result = {"url": saved["html_url"], "author": saved["user"], "body": saved["body"]}
    if target.review:
        result.update(commit={"oid": saved["commit_id"]}, state=saved["state"])
    return result


def lookup_response(target, *, nodes=None, head=HEAD, remaining="249", cursor=None, draft=False):
    name = "reviews" if target.review else "comments"
    return pub.Response(200, {"x-ratelimit-remaining": remaining}, {"data": {
        "viewer": {"login": target.login},
        "repository": {"pullRequest": {
            "id": "PR_node", "url": target.url, "headRefOid": head, "state": "OPEN", "isDraft": draft,
            name: {"pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": nodes or []},
        }},
    }})


def graph_success(target):
    item = artifact(target)
    data = (
        {"addPullRequestReview": {"pullRequestReview": item}} if target.review
        else {"addComment": {"commentEdge": {"node": item}}}
    )
    return pub.Response(200, {}, {"data": data})


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_normal_rest_needs_no_graphql_write(self):
        with patch.object(pub, "request", return_value=pub.Response(201, {}, receipt(COMMENT))) as send:
            self.assertEqual(pub.publish(self.db, COMMENT, {"body": BODY}), receipt(COMMENT))
        send.assert_called_once_with("repos/acme/widgets/issues/17/comments", {"body": BODY})

    def test_draft_is_a_terminal_issue_comment_when_still_draft(self):
        written = receipt(COMMENT, DRAFT_BODY)
        with patch.object(pub, "request", side_effect=[
            lookup_response(COMMENT, draft=True), pub.Response(201, {}, written),
        ]) as send:
            self.assertEqual(pub.publish(self.db, COMMENT, {"body": DRAFT_BODY}), written)
        self.assertEqual([call.args[0] for call in send.call_args_list], ["graphql", COMMENT.endpoint])

    def test_draft_ready_transition_prevents_stale_publication(self):
        for steps in ([lookup_response(COMMENT)], [
            lookup_response(COMMENT, draft=True), PRIMARY, lookup_response(COMMENT),
        ]):
            with self.subTest(requests=len(steps)):
                with patch.object(pub, "request", side_effect=steps) as send:
                    with self.assertRaisesRegex(pub.PublicationError, "no longer verified as draft"):
                        pub.publish(self.db, COMMENT, {"body": DRAFT_BODY})
                self.assertEqual(send.call_count, len(steps))
                self.assertNotIn("mutation", send.call_args.args[1]["query"])
                self.assertEqual(self.db.execute("SELECT count(*) FROM publication").fetchone()[0], 0)

    def test_fallback_for_comment_and_review_preserves_inputs(self):
        for target in (COMMENT, REVIEW):
            with self.subTest(event=target.event):
                payload = {"body": BODY}
                comments = [{"path": "src/x.py", "body": "Fix range", "line": 12, "side": "RIGHT",
                             "start_line": 11, "start_side": "RIGHT"}]
                if target.review:
                    payload.update(event=target.event, commit_id=HEAD, comments=comments)
                with patch.object(pub, "request", side_effect=[
                    PRIMARY, lookup_response(target), graph_success(target),
                ]) as send:
                    self.assertEqual(pub.publish(self.db, target, payload), receipt(target))
                calls = send.call_args_list
                self.assertEqual([call.args[0] for call in calls], [target.endpoint, "graphql", "graphql"])
                inputs = calls[-1].args[1]["variables"]["input"]
                if target.review:
                    self.assertEqual(inputs, {
                        "pullRequestId": "PR_node", "event": target.event, "body": BODY, "commitOID": HEAD,
                        "threads": [{"path": "src/x.py", "body": "Fix range", "line": 12, "side": "RIGHT",
                                     "startLine": 11, "startSide": "RIGHT"}],
                    })
                else:
                    self.assertEqual(inputs, {"subjectId": "PR_node", "body": BODY})

    def test_secondary_other_403_and_unverified_quota_never_trigger_mutation(self):
        for response in (
            pub.Response(403, PRIMARY.headers, {"message": "You have exceeded a secondary rate limit."}),
            pub.Response(403, {**PRIMARY.headers, "retry-after": "61"}, PRIMARY.body),
            pub.Response(403, {}, PRIMARY.body),
            pub.Response(403, PRIMARY.headers, {"message": "Resource not accessible by integration"}),
            pub.Response(422, {}, {"message": "Validation failed"}),
        ):
            with self.subTest(headers=response.headers, body=response.body):
                with patch.object(pub, "request", return_value=response) as send:
                    with self.assertRaises(pub.PublicationError):
                        pub.publish(self.db, COMMENT, {"body": BODY})
                send.assert_called_once()
                self.assertEqual(self.db.execute("SELECT count(*) FROM publication").fetchone()[0], 0)

    def test_graphql_exhausted_or_changed_head_only_reads(self):
        for options in ({"remaining": "0"}, {"remaining": ""}, {"head": "b" * 40}):
            with self.subTest(options=options):
                with patch.object(pub, "request", side_effect=[PRIMARY, lookup_response(COMMENT, **options)]) as send:
                    with self.assertRaises(pub.PublicationError):
                        pub.publish(self.db, COMMENT, {"body": BODY})
                self.assertEqual(send.call_count, 2)
                self.assertNotIn("mutation", send.call_args.args[1]["query"])
                self.assertEqual(self.db.execute("SELECT count(*) FROM publication").fetchone()[0], 0)

    def test_legacy_artifact_on_later_page_prevents_graphql_write(self):
        with patch.object(pub, "request", side_effect=[
            PRIMARY, lookup_response(COMMENT, cursor="next"),
            lookup_response(COMMENT, nodes=[artifact(COMMENT)]),
        ]) as send:
            self.assertEqual(pub.publish(self.db, COMMENT, {"body": BODY}), receipt(COMMENT))
        self.assertEqual(send.call_count, 3)
        self.assertEqual(send.call_args.args[1]["variables"]["cursor"], "next")
        self.assertNotIn("mutation", send.call_args.args[1]["query"])

    def test_timeout_before_response_never_switches_transport_or_resubmits(self):
        with patch.object(pub, "request", side_effect=pub.PublicationError("timed out")) as send:
            with self.assertRaises(pub.PublicationError):
                pub.publish(self.db, COMMENT, {"body": BODY})
        send.assert_called_once()
        with patch.object(pub, "request", return_value=lookup_response(COMMENT)) as send:
            with self.assertRaisesRegex(pub.PublicationError, "still unconfirmed"):
                pub.publish(self.db, COMMENT, {"body": f"Reworded\n{BODY}"})
        send.assert_called_once()
        self.assertNotIn("mutation", send.call_args.args[1]["query"])

    def test_graphql_timeout_recovers_exact_artifact_without_another_post(self):
        payload = {"body": BODY, "event": REVIEW.event, "commit_id": HEAD}
        with patch.object(pub, "request", side_effect=[
            PRIMARY, lookup_response(REVIEW), pub.PublicationError("timed out"),
        ]) as send:
            with self.assertRaises(pub.PublicationError):
                pub.publish(self.db, REVIEW, payload)
        self.assertEqual(send.call_count, 3)
        unrelated = {**artifact(REVIEW), "commit": {"oid": "b" * 40}}
        with patch.object(pub, "request", return_value=lookup_response(
            REVIEW, nodes=[unrelated, artifact(REVIEW)],
        )) as send:
            self.assertEqual(pub.publish(self.db, REVIEW, payload), receipt(REVIEW))
        send.assert_called_once()
        self.assertNotIn("mutation", send.call_args.args[1]["query"])

    def test_concurrent_reworded_review_does_not_get_a_new_reservation(self):
        payload = {"body": BODY, "event": REVIEW.event, "commit_id": HEAD}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "publications.sqlite3"
            with pub.closing(sqlite3.connect(path)) as first, pub.closing(sqlite3.connect(path)) as second:
                def send(endpoint, data):
                    if endpoint == "graphql":
                        self.assertNotIn("mutation", data["query"])
                        return lookup_response(REVIEW)
                    with self.assertRaisesRegex(pub.PublicationError, "still unconfirmed"):
                        pub.publish(second, REVIEW, {**payload, "body": f"Updated\n{BODY}"})
                    return pub.Response(201, {}, receipt(REVIEW))

                with patch.object(pub, "request", side_effect=send) as transport:
                    self.assertEqual(pub.publish(first, REVIEW, payload), receipt(REVIEW))
                self.assertEqual([call.args[0] for call in transport.call_args_list], [REVIEW.endpoint, "graphql"])

    def test_nonzero_cli_status_preserves_github_headers_for_quota_classification(self):
        result = subprocess.CompletedProcess([], 1,
            "HTTP/2.0 403 Forbidden\nX-RateLimit-Resource: core\nX-RateLimit-Remaining: 0\n"
            "X-RateLimit-Reset: 1800000000\n\n" + json.dumps(PRIMARY.body), "gh: HTTP 403")
        with patch.object(pub.subprocess, "run", return_value=result):
            self.assertTrue(pub.request(COMMENT.endpoint, {"body": BODY}).primary_core_limit())

    def test_unsupported_comment_anchor_rejects_fallback_without_dropping_the_comment(self):
        payload = {"body": BODY, "event": REVIEW.event, "commit_id": HEAD,
                   "comments": [{"path": "x", "body": "Keep this", "position": 3}]}
        with patch.object(pub, "request", return_value=PRIMARY) as send:
            with self.assertRaisesRegex(pub.PublicationError, "inline review anchor"):
                pub.publish(self.db, REVIEW, payload)
        send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
