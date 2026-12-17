"""Exercise the Phase 6 command against committed runtime source and mocks."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/bulma-code-review/scripts/contract-leads.py"


class ContractLeadsTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.review = self.root / "review"
        self.review.mkdir()
        self.git("init", "-q")
        self.write("server/route.ts", 'export function listItems() {\n  register("/api/items");\n  return [];\n}\n')
        self.write("client/inventoryTransport.ts",
                   'export function fetchInventory() {\n  return request("/api/items");\n}\n')
        self.write("ui/catalog.ts",
                   'import { fetchInventory } from "../client/inventoryTransport";\n'
                   'export async function catalog() { return (await fetchInventory()).map(render); }\n')
        self.write("ui/catalog.test.ts",
                   'import { catalog } from "./catalog";\n'
                   'mock("../client/inventoryTransport", () => ({ fetchInventory: () => [] }));\n')
        self.write("tests/unrelated.test.ts", "mock('separate-module', () => []);\n")
        self.commit()
        base = self.git("rev-parse", "HEAD").strip()
        self.write("server/route.ts",
                   'export function listItems() {\n  register("/api/items");\n  return { success: true, data: [] };\n}\n')
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        (self.review / "snapshot.json").write_text(json.dumps({"head": self.head}))
        (self.review / "PATCH.diff").write_text(self.git("diff", base, self.head))
        (self.review / "FILES.txt").write_text("server/route.ts\n")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), "-c", "user.name=fixture",
                                        "-c", "user.email=fixture@example.org", *args], text=True)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")

    def write(self, path, content):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    def run_command(self, *args, path=None):
        env = dict(os.environ)
        if path is not None:
            env["PATH"] = path
        output = subprocess.check_output([sys.executable, str(SCRIPT), "--dir", str(self.review),
                                          "--checkout", str(self.repo), *args], text=True, env=env)
        return json.loads(output)

    def test_finds_wrapped_consumer_and_passing_mock_at_pinned_commit(self):
        # Move HEAD and replace the old assumptions with different working-tree lines.
        self.write("ui/catalog.ts", "export const catalog = [];\n")
        self.commit()
        self.write("ui/catalog.test.ts", "// unrelated working-tree content\n")
        self.write("ui/newFixture.test.ts", 'mock("inventoryTransport", () => []);\n')
        result = self.run_command()
        self.assertEqual(result["head"], self.head)
        self.assertIn(result["graph"], {"checkout-mismatch", "unavailable"})
        self.assertEqual(
            {item["path"]: (item["line"], item["kind"]) for item in result["candidates"]},
            {"client/inventoryTransport.ts": (2, "consumer"), "ui/catalog.ts": (1, "consumer"),
             "ui/catalog.test.ts": (2, "test-or-mock")},
        )
        self.assertEqual(result, self.run_command())
        self.assertEqual(self.git("status", "--porcelain").splitlines(),
                         [" M ui/catalog.test.ts", "?? ui/newFixture.test.ts"])

    def test_batch_seeds_use_its_patch_and_exclude_pass_wide_changes(self):
        batch = self.review / "batches/01"
        batch.mkdir(parents=True)
        for name in ("PATCH.diff", "FILES.txt"):
            (batch / name).write_bytes((self.review / name).read_bytes())
        (self.review / "FILES.txt").write_text("server/route.ts\nclient/inventoryTransport.ts\n")
        (self.review / "PATCH.diff").write_text("")
        result = self.run_command("--batch", str(batch))
        self.assertEqual({item["path"] for item in result["candidates"]},
                         {"ui/catalog.ts", "ui/catalog.test.ts"})

    def test_fallback_finds_payload_only_mock_by_neighbor_module(self):
        (self.repo / "ui/catalog.test.ts").unlink()
        self.write("ui/__mocks__/catalog.json", "[]\n")
        base = self.git("rev-parse", "HEAD^").strip()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        (self.review / "snapshot.json").write_text(json.dumps({"head": self.head}))
        (self.review / "PATCH.diff").write_text(self.git("diff", base, self.head, "--", "server/route.ts"))
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        (bin_dir / "git").symlink_to(shutil.which("git"))
        result = self.run_command(path=str(bin_dir))
        self.assertEqual(result["graph"], "unavailable")
        self.assertIn({"seed": "server/route.ts", "path": "ui/__mocks__/catalog.json", "line": 1,
                       "method": "nearby-test", "kind": "test-or-mock"}, result["candidates"])

    def test_missing_pinned_commit_is_advisory(self):
        (self.review / "snapshot.json").write_text(json.dumps({"head": "a" * 40}))
        result = self.run_command()
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["unavailable"], "pinned commit unavailable")

    def test_graph_hits_are_only_used_with_pinned_checkout_and_blob(self):
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        julius = bin_dir / "julius"
        julius.write_text(
            f"#!{sys.executable}\n"
            "import json, sys\n"
            "if 'callers' in sys.argv:\n"
            "    print(json.dumps({'matches': [{'hits': ["
            "{'path': 'tests/unrelated.test.ts', 'span': 'L1-L1'},"
            "{'path': 'tests/absent.test.ts', 'span': 'L1-L1'}]}]}))\n"
        )
        julius.chmod(0o755)
        path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
        result = self.run_command(path=path)
        self.assertEqual(result["graph"], "searched")
        self.assertIn({"seed": "server/route.ts", "path": "tests/unrelated.test.ts", "line": 1,
                       "method": "julius", "kind": "test-or-mock"}, result["candidates"])
        self.assertNotIn("tests/absent.test.ts", {row["path"] for row in result["candidates"]})
        self.write("server/route.ts", "// dirty\n")
        result = self.run_command(path=path)
        self.assertEqual(result["graph"], "checkout-mismatch")
        self.assertFalse(any(row["method"] == "julius" for row in result["candidates"]))


if __name__ == "__main__":
    unittest.main()
