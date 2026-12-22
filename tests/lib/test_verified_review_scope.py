import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/bulma-code-review/scripts"
AUTHOR = "review-bot"
URL = "https://example.test/pull/1#pullrequestreview-1"
KEY = "a.txt:1:bad-result"


class VerifiedScopeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo, self.evidence = self.root / "repo", self.root / "review"
        self.evidence.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.base = self.commit("a.txt", "base\n")
        self.first = self.commit("a.txt", "old\n")
        self.head = self.commit("b.txt", "fixed\n")
        self.write_snapshot()
        self.write("comments.json", [[{"user": {"login": AUTHOR}, "created_at": "2026-12-11T00:00:00Z",
                                      "body": f"## ⏸️ Deferred:\n<!-- bulma-review: pass=none sha={self.head} -->"}]])
        self.write("threads.json", [{"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}}])
        for name in ("timeline.json", "statuses.json"):
            self.write(name, [[]])
        self.write("rollup.json", {"head": self.head, "state": "SUCCESS", "error": None})
        self.write("actions.json", {"head": self.head, "error": None, "runs": [
            {"status": "completed", "conclusion": "success", "workflowName": "CI",
             "jobs": [{"name": "test", "status": "completed", "conclusion": "success"}]}]})
        self.write("bound.json", {"kept": [], "body": [], "dropped": []})
        self.write("behavior-checks.json", {"head": self.head, "no_behavior_change": "Test fixture."})

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), "-c", "user.name=Test",
                                        "-c", "user.email=test@example.test", *args], text=True)

    def commit(self, path, contents):
        (self.repo / path).write_text(contents)
        self.git("add", path)
        self.git("commit", "-qm", contents.strip())
        return self.git("rev-parse", "HEAD").strip()

    def write(self, name, data):
        (self.evidence / name).write_text(json.dumps(data))

    def write_snapshot(self):
        self.write("snapshot.json", {"base": self.base, "head": self.head,
                                    "risk": "low", "repo": "example/repo", "pr": 1})
        (self.evidence / "PR_PATCH.diff").write_text(self.git("diff", self.base, self.head))
        stats = [line.split("\t") for line in self.git("diff", "--numstat", self.base, self.head).splitlines()]
        self.write("files.json", [[{"filename": path, "additions": int(added), "deletions": int(deleted)}
                                   for added, deleted, path in stats]])

    def review(self, head=None, proof=True, newer=None):
        head = head or self.first
        scope = f" review_scope=full diff_base={self.base} from={self.base}" if proof else ""
        reviews = [{"id": 1, "user": {"login": AUTHOR}, "state": "CHANGES_REQUESTED",
                    "html_url": URL, "commit_id": head, "submitted_at": "2026-12-10T00:00:00Z",
                    "body": f"<!-- bulma-review: v=1 pass=deep sha={head} blockers=1 majors=0 "
                            f"mediums=0 open={KEY} risk=low critic=skip preflight=1{scope} -->"}]
        self.write("reviews.json", [reviews + ([newer] if newer else [])])

    def run_script(self, script, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / script), *args, "--dir", str(self.evidence)],
                              text=True, capture_output=True)

    def plan(self):
        run = self.run_script("batch-plan.py", "plan", "--full-coverage", "--checkout", str(self.repo), "--me", AUTHOR)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def ledger(self, omit_hunk=False):
        manifest = json.loads((self.evidence / "batches.json").read_text())
        for batch in manifest["batches"]:
            self.write(f'{batch["dir"]}/findings.json', [])
            self.write(f'{batch["dir"]}/coverage.json', [
                {"path": path, "checked": "behavior traced", "hunks": [] if omit_hunk else list(range(1, count + 1))}
                for path, count in batch["hunk_counts"].items()])

    def gate(self, scope):
        marker = " ".join(f"{key}={value}" for key, value in scope.items())
        body = (f"| Reviewed head | {self.head} |\n| CI | green |\n| Review context | clear |\n| Coverage | verified |\n"
                f"<!-- bulma-review: v=1 {marker} sha={self.head} blockers=0 majors=0 "
                "mediums=0 open=- critic=skip preflight=1 policy=2 -->")
        self.write("payload.json", {"event": "APPROVE", "commit_id": self.head, "body": body})
        return self.run_script("gate.py", "--head", self.head, "--me", AUTHOR, "--checkout", str(self.repo),
                               "--ledger", str(self.evidence / "bound.json"), "--payload", str(self.evidence / "payload.json"))

    def test_initial_and_unverified_or_same_head_require_full(self):
        self.write("reviews.json", [[]])
        self.assertEqual(self.plan()["changed_files"], 2)
        self.review(proof=False)
        self.assertEqual(self.plan()["scope"]["marker"]["review_scope"], "full")
        self.review(head=self.head)
        self.assertEqual(self.plan()["scope"]["marker"]["review_scope"], "full")
        self.review(newer={"id": 2, "user": {"login": AUTHOR}, "state": "DISMISSED", "commit_id": self.head,
                           "submitted_at": "2026-12-10T01:00:00Z", "body": "Unverified review."})
        self.assertEqual(self.plan()["scope"]["marker"]["review_scope"], "full")

    def test_rewritten_head_or_unavailable_history_require_full(self):
        self.review(head="a" * 40)
        self.assertEqual(self.plan()["scope"]["marker"]["review_scope"], "full")
        self.git("checkout", "-q", "--detach", self.base)
        self.head = self.commit("b.txt", "rewritten\n")
        self.write_snapshot()
        self.review()
        self.assertEqual(self.plan()["scope"]["marker"]["review_scope"], "full")

    def test_changed_merge_base_requires_full(self):
        original_base = self.base
        self.git("checkout", "-q", "--detach", original_base)
        new_base = self.commit("base.txt", "new base\n")
        self.git("checkout", "-q", "--detach", self.head)
        self.git("merge", "-qm", "update base", new_base)
        self.head = self.git("rev-parse", "HEAD").strip()
        self.review()
        self.base = new_base
        self.write_snapshot()
        self.assertEqual(self.plan()["scope"]["marker"]["review_scope"], "full")

    def test_newest_completed_delta_advances_verified_baseline(self):
        latest = self.head
        self.head = self.commit("c.txt", "later\n")
        self.write_snapshot()
        self.review(newer={"id": 2, "user": {"login": AUTHOR}, "state": "APPROVED", "commit_id": latest,
                           "html_url": URL.replace("-1", "-2"), "submitted_at": "2026-12-10T01:00:00Z",
                           "body": f"<!-- bulma-review: v=1 pass=light sha={latest} preflight=1 risk=low critic=skip "
                                   f"open=- review_scope=delta diff_base={self.base} from={self.first} -->"})
        planned = self.plan()
        self.assertEqual(planned["scope"]["marker"]["from"], latest)
        self.assertEqual(planned["changed_files"], 1)

    def test_verified_delta_approves_after_change_request_only_with_complete_evidence(self):
        self.review()
        planned = self.plan()
        marker = planned["scope"]["marker"]
        self.assertEqual(marker["review_scope"], "delta")
        self.assertEqual(marker["from"], self.first)
        self.assertEqual(planned["changed_files"], 1)
        carry = {"head": self.head, "review": URL, "findings": {
            KEY: {"status": "closed", "evidence": "Followed the fixed caller at the pinned head."}}}
        self.ledger(omit_hunk=True)
        incomplete = self.gate(marker)
        self.assertIn("unchecked files or hunks", incomplete.stdout)
        self.ledger()
        self.assertIn("carry-forward", self.gate(marker).stdout)
        self.write("carry-forward.json", carry)
        self.assertEqual(self.gate(marker).stdout.strip(), "PASS")
        self.write("rollup.json", {"head": self.head, "state": "FAILURE", "error": None})
        self.assertEqual(self.gate(marker).returncode, 1)
        self.review(proof=False)
        self.assertIn("scope plan is stale", self.gate(marker).stdout)


if __name__ == "__main__":
    unittest.main()
