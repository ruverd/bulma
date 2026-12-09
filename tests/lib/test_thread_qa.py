"""Tests for the approved-case QA executor. No connector or browser credentials."""

from datetime import datetime, timedelta, timezone
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / "skills/bulma-qa/scripts/thread-repro.py"
SPEC = importlib.util.spec_from_file_location("thread_repro", SOURCE)
qa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qa)

import qa_lease as lease


class ThreadQA(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.case = {
            "url": "http://127.0.0.1:8123/checkout", "kind": "local",
            "environment": "Synthetic app", "steps": ["Open Checkout", "Click Buy"],
            "clicks": ["#buy"], "evidence_selector": "#result",
            "bug_text": "Checkout failed", "success_text": "Checkout succeeded",
            "synthetic_evidence": True, "isolated_data": True,
        }

    def browser(self, observed, ocr=None, url=None):
        def run(*argv):
            if argv[0] == "tesseract":
                return ocr if ocr is not None else observed
            if argv[-2:] == ("get", "url"):
                return url or self.case["url"]
            if argv[-3:-1] == ("get", "text"):
                return observed
            if argv[-3] == "screenshot":
                Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            return ""
        return run

    def test_proves_exact_fixture_condition(self):
        for phrase, expected in (
            ("Checkout failed", "reproduced"),
            ("Checkout succeeded", "not_reproduced"),
        ):
            result = qa.qa_repro(self.case, self.root, self.browser(phrase))
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["steps"], self.case["steps"])
            self.assertTrue((self.root / "proof.png").is_file())

    def test_blocks_sensitive_or_inconclusive_proof(self):
        for browser in (self.browser("Checkout failed", "Checkout failed password=fixture-value"),
                        self.browser("Unrelated screen")):
            with self.assertRaises(qa.Blocked):
                qa.qa_repro(self.case, self.root, browser)
            self.assertFalse((self.root / "proof.png").exists())

    def test_refuses_untrusted_origin_and_unisolated_data(self):
        for case in (dict(self.case, url="https://outside.test/checkout"),
                     dict(self.case, isolated_data=False)):
            with self.assertRaises(qa.Blocked):
                qa.qa_repro(case, self.root, lambda *args: self.fail(args))

    def dynamic_case(self):
        return {key: value for key, value in self.case.items()
                if key not in {"steps", "clicks", "bug_text", "success_text", "evidence_selector"}} | {
            "surfaces": {
                "checkout": {"label": "Checkout", "path": "/checkout", "evidence_selector": "#result",
                             "controls": {"details": {"label": "Expand details", "selector": "#details"}}},
            },
        }

    def test_dynamic_case_resolves_two_reports_without_fixed_assertions(self):
        config = self.dynamic_case()
        config["auth_state"] = "private-test-session.json"
        catalog = qa.catalog_description({"fixture": config})
        self.assertEqual(catalog[0]["surfaces"][0]["controls"], [{"id": "details", "label": "Expand details"}])
        self.assertNotIn("auth_state", str(catalog))
        self.assertNotIn("#result", str(catalog))
        config.pop("auth_state")
        for symptom, expected, actions in (
            ("Checkout unavailable", "Checkout ready", []),
            ("Details missing", "Details expanded", ["details"]),
        ):
            case = qa.resolve_repro(config, {
                "surface": "checkout", "actions": actions, "bug_text": symptom, "success_text": expected,
            })
            self.assertEqual(case["clicks"], ["#details"] if actions else [])
            result = qa.qa_repro(case, self.root, self.browser(symptom))
            self.assertEqual(result["status"], "reproduced")
            self.assertEqual(result["observation"], symptom)

    def test_dynamic_case_rejects_raw_controls_and_navigation(self):
        config = self.dynamic_case()
        plan = dict(surface="checkout", actions=[], bug_text="Checkout failed", success_text="Checkout ready")
        for change in (dict(actions=["#arbitrary"]), dict(url="https://example.test/"),
                       dict(actions=["details"] * 9), dict(bug_text="See Checkout ready"),
                       dict(bug_text="password=fixture-private-value")):
            with self.assertRaises(qa.Blocked):
                qa.resolve_repro(config, plan | change)
        case = qa.resolve_repro(config, plan)
        with self.assertRaisesRegex(qa.Blocked, "left the approved QA surface"):
            qa.qa_repro(case, self.root, self.browser("Checkout failed", url=self.case["url"] + "/outside"))
        self.assertFalse((self.root / "proof.png").exists())

    def test_shares_existing_bus_slot_and_releases_it(self):
        repo = self.root / "repo"
        environment = {"BULMA_HOME": str(self.root / "bulma")}
        bus = Path(environment["BULMA_HOME"]) / str(repo).lstrip("/").replace("/", "-") / ".bulma-bus"
        bus.mkdir(parents=True)
        (bus / "jobs" / "qa-pr-1").mkdir(parents=True)
        jobs = bus / "JOBS.md"
        initial = lease.TEMPLATE.read_text()
        jobs.write_text(lease.set_fields(initial, {"qa_active": "qa-pr-1",
                                               "qa_claimed_at": datetime.now(timezone.utc).isoformat()}))
        with patch.dict(os.environ, environment):
            with self.assertRaises(qa.Busy):
                with qa.qa_slot(repo, "qa-thread-1"):
                    self.fail("Overlapped existing QA")
            jobs.write_text(initial)
            with qa.qa_slot(repo, "qa-thread-1"):
                self.assertEqual(lease.field(jobs.read_text(), "qa_active"), "qa-thread-1")
            self.assertEqual(lease.field(jobs.read_text(), "qa_active"), "")


    def test_stale_executor_stops_before_opening_or_closing_a_browser(self):
        repo = (self.root / "repo").resolve()
        repo.mkdir()
        home = self.root / "bulma"
        slot = lease.Slot(home / str(repo).lstrip("/").replace("/", "-"))
        args = SimpleNamespace(target="fixture", event="stale", pr="", out=self.root / "out")
        clock = datetime(2026, 1, 1, tzinfo=timezone.utc)
        resolve = qa.resolve_repro

        def takeover(*args):
            nonlocal clock
            clock += timedelta(minutes=91)
            self.assertEqual(slot.admit("qa-pr-2", "Next graph request")["status"], "claimed")
            return resolve(*args)

        def command(argv, **_kwargs):
            self.assertEqual(argv[0], "git", "Superseded QA called the browser")
            return str(repo)

        with (patch.dict(os.environ, {"BULMA_HOME": str(home)}),
              patch.object(lease, "now", side_effect=lambda: clock),
              patch.object(qa, "resolve_repro", side_effect=takeover),
              patch.object(qa.subprocess, "check_output", side_effect=command),
              patch.object(qa.subprocess, "run")):
            with self.assertRaises(lease.LeaseLost):
                qa.run_job(args, {"fixture": self.case | {"checkout": str(repo)}})
        self.assertFalse(args.out.exists())

    def test_stale_executor_cannot_publish_or_delete_the_next_owners_evidence(self):
        repo = (self.root / "repo").resolve()
        repo.mkdir()
        home = self.root / "bulma"
        slot = lease.Slot(home / str(repo).lstrip("/").replace("/", "-"))
        out = self.root / "out"
        pr = "https://github.com/example/checkout/pull/1"
        args = SimpleNamespace(target="fixture", event="retry_1", pr=pr, out=out)
        config = self.case | {"checkout": str(repo), "pr": pr, "head": "a" * 40}
        clock = datetime(2026, 1, 1, tzinfo=timezone.utc)
        preview_reads = 0
        new_claim = None

        def command(argv, **_kwargs):
            nonlocal clock, preview_reads, new_claim
            if argv[0] == "git":
                return str(repo)
            if argv[0] == "gh":
                preview_reads += 1
                if preview_reads == 2:
                    clock += timedelta(minutes=91)
                    new_claim = slot.admit("qa-pr-2", "Next graph request")
                    out.mkdir()
                    (out / "proof.png").write_bytes(b"new owner")
                return config["head"]
            return self.browser(self.case["success_text"])(*argv)

        with (patch.dict(os.environ, {"BULMA_HOME": str(home)}),
              patch.object(lease, "now", side_effect=lambda: clock),
              patch.object(qa.subprocess, "check_output", side_effect=command),
              patch.object(qa.subprocess, "run")):
            with self.assertRaisesRegex(lease.LeaseLost, "no longer holds the slot"):
                qa.run_job(args, {"fixture": config})

        self.assertEqual(new_claim["reclaimed"]["reason"], "expired")
        self.assertEqual(lease.field(slot.jobs.read_text(), "qa_attempt"), new_claim["attempt"])
        self.assertEqual((out / "proof.png").read_bytes(), b"new owner")
        self.assertFalse((out / "result.json").exists())
        self.assertFalse((out / "plan.json").exists())


if __name__ == "__main__":
    unittest.main()
