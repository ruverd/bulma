"""Run graph lease commands alongside the direct QA helper in an isolated bus."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SKILLS = Path(__file__).resolve().parents[2] / "skills"
DIRECT = SKILLS / "bulma-qa/scripts/thread-repro.py"
HELPER = SKILLS / "bulma-bus/scripts/qa_lease.py"
PUBLISH = SKILLS / "bulma-qa/scripts/publish-evidence.sh"
SPEC = importlib.util.spec_from_file_location("thread_repro", DIRECT)
qa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qa)

import qa_lease as lease


class QALease(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        home = self.base / "bulma"
        self.repo = self.base / "repo"
        self.root = home / str(self.repo).lstrip("/").replace("/", "-")
        self.slot = lease.Slot(self.root)
        self.request = self.base / "request.md"
        self.request.write_text("QA_REQUEST fixture\n")
        self.clock = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.enterContext(patch.dict(os.environ, {"BULMA_HOME": str(home)}))
        self.enterContext(patch.object(lease, "now", side_effect=lambda: self.clock))

    def advance(self, minutes):
        self.clock += timedelta(minutes=minutes)

    def cli(self, *args):
        argv = [str(HELPER), "--root", str(self.root), *map(str, args)]
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err):
            code = lease.main()
        return code, out.getvalue(), err.getvalue()

    def admit(self, job):
        code, out, err = self.cli("admit", job, "--request", self.request)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def args(self, claim):
        return claim["job_id"], claim["attempt"]

    def test_long_green_walk_keeps_direct_qa_out_and_hands_off_in_order(self):
        claim = self.admit("qa-pr-1")
        for index, minutes in enumerate((45, 44, 45), start=1):
            self.advance(minutes)
            still = self.base / f"green-{index}.png"
            command = [sys.executable, "-c", "import pathlib,sys; pathlib.Path(sys.argv[1]).touch()", still]
            self.assertEqual(self.cli("run", *self.args(claim), "--", *command)[0], 0)
            self.assertTrue(still.is_file())
            self.assertEqual(self.cli("progress", *self.args(claim))[0], 0)
        self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_claimed_at"), self.clock.isoformat())
        with self.assertRaises(qa.Busy), qa.qa_slot(self.repo, "qa-thread-next"):
            self.fail("Direct QA overlapped the active graph")
        self.assertEqual(self.admit("qa-pr-2"), {"status": "queued", "position": 1})
        self.assertEqual(self.admit("qa-pr-3"), {"status": "queued", "position": 2})
        self.assertEqual(self.admit("qa-pr-2"), {"status": "queued", "position": 1})
        code, out, err = self.cli("release", "--dequeue", *self.args(claim))
        self.assertEqual(code, 0, err)
        second = json.loads(out)
        self.assertEqual(second["job_id"], "qa-pr-2")
        self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_waiting"), "qa-pr-3")
        self.assertEqual(self.cli("check", *self.args(second))[0], 0)

    def test_expired_attempt_cannot_run_publish_write_a_verdict_or_release(self):
        old = self.admit("qa-pr-1")
        self.advance(91)
        # Start the same job again to prove job id alone does not grant ownership.
        new = self.admit("qa-pr-1")
        self.assertEqual(new["reclaimed"], {
            "job_id": old["job_id"], "attempt": old["attempt"], "reason": "expired",
        })
        self.assertNotEqual(old["attempt"], new["attempt"])
        self.assertIn("reason=expired", (self.slot.bus / "log.md").read_text())
        self.assertIn("\treclaim\t", (self.slot.bus / "RUN_LOG.tsv").read_text())
        self.assertEqual(self.admit("qa-pr-2")["position"], 1)
        before = self.slot.jobs.read_bytes()

        fake_gh = self.base / "gh"
        publication = self.base / "published"
        fake_gh.write_text(
            '#!/bin/sh\nprintf "%s\\n" "fixture comment" >> "$QA_FIXTURE_PUBLICATION"\n'
            'printf "%s\\n" "https://github.com/example/project/pull/1#issuecomment-1"\n'
        )
        fake_gh.chmod(0o700)
        effects = {"PATH": f"{self.base}:{os.environ['PATH']}", "QA_FIXTURE_PUBLICATION": str(publication)}
        comment = [PUBLISH, "--repo", "example/project", "--pr", "1", "--sha", "fixture", "--body-file", self.request]
        verdict = self.slot.bus / "QA_RESULT"
        with patch.dict(os.environ, effects):
            for command in (["touch", self.base / "browser"], comment, ["touch", verdict]):
                code, _, err = self.cli("run", *self.args(old), "--", *command)
                self.assertEqual(code, 75)
                self.assertIn("no longer holds the slot", err)
            self.assertFalse(publication.exists())
            self.assertFalse(verdict.exists())
            self.assertFalse((self.base / "browser").exists())
            self.assertEqual(self.cli("check", *self.args(old))[0], 75)
            self.assertEqual(self.cli("progress", *self.args(old))[0], 75)
            code, out, err = self.cli("release", "--dequeue", *self.args(old))
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["status"], "not_owner")
            self.assertEqual(self.slot.jobs.read_bytes(), before)
            self.advance(1)
            self.assertEqual(self.cli("run", "--progress", *self.args(new), "--", *comment)[0], 0)
            self.assertEqual(publication.read_text(), "fixture comment\n")
            self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_claimed_at"), self.clock.isoformat())
            self.assertEqual(self.cli("run", *self.args(new), "--", "touch", verdict)[0], 0)
            self.assertTrue(verdict.exists())

    def test_direct_effect_keeps_an_expired_slot_fenced_but_allows_queueing(self):
        with qa.qa_slot(self.repo, "qa-thread-next") as effect:
            with effect(progress=True):
                self.advance(91)
                self.assertEqual(self.admit("qa-pr-1"), {"status": "queued", "position": 1})
                self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_active"), "qa-thread-next")
            self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_claimed_at"), self.clock.isoformat())
        self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_active"), "")
        with self.assertRaises(qa.Busy), qa.qa_slot(self.repo, "qa-thread-later"):
            self.fail("Direct QA jumped a queued graph request")
        next_claim = self.admit("qa-pr-2")
        self.assertEqual((next_claim["job_id"], next_claim["position"]), ("qa-pr-1", 1))

    def test_legacy_claims_follow_configured_ttl_and_abandonment(self):
        legacy = "qa-pr-1"
        path = self.slot.request_path(legacy)
        path.parent.mkdir(parents=True)
        base = lease.TEMPLATE.read_text().replace('qa_attempt: ""\n', "")
        fields = {"qa_active": legacy, "qa_claimed_at": self.clock.isoformat(), "qa_lease_minutes": "4"}
        snapshot = lease.set_fields(base, fields)
        self.slot.jobs.write_text(snapshot)
        self.advance(4)
        self.assertEqual(self.admit(legacy)["status"], "busy")
        self.assertEqual(self.cli("check", legacy, "")[0], 75)
        self.advance(1)
        claim = self.admit(legacy)
        self.assertEqual(claim["reclaimed"]["reason"], "expired")
        self.assertEqual(lease.field(self.slot.jobs.read_text(), "qa_lease_minutes"), "4")
        self.assertEqual(self.cli("check", *self.args(claim))[0], 0)
        self.slot.jobs.write_text(snapshot + "| qa-pr-1 | qa | foreground | handed_off | | | | |\n")
        self.assertEqual(self.admit("qa-pr-2")["reclaimed"]["reason"], "abandoned")
        self.slot.jobs.write_text(lease.set_fields(base, fields | {"qa_active": "qa-pr-missing"}))
        self.assertEqual(self.admit("qa-pr-3")["reclaimed"]["reason"], "abandoned")

    def test_concurrent_graph_admissions_share_one_slot(self):
        def command(job):
            return [sys.executable, HELPER, "--root", self.root, "admit", job, "--request", self.request]

        with (subprocess.Popen(command("qa-pr-1"), stdout=subprocess.PIPE, text=True) as first,
              subprocess.Popen(command("qa-pr-2"), stdout=subprocess.PIPE, text=True) as second):
            results = [json.loads(proc.communicate(timeout=5)[0]) for proc in (first, second)]
            self.assertEqual([first.returncode, second.returncode], [0, 0])
        self.assertCountEqual([row["status"] for row in results], ["claimed", "queued"])


if __name__ == "__main__":
    unittest.main()
