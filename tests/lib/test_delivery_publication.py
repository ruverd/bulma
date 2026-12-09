import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from check_graphs import parse_edges

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / 'skills'
FD = SKILLS / 'bulma-feature-delivery/scripts'
RUNTIME = SKILLS / 'bulma-bus/scripts/runtime.py'


class PublicationTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / 'repo'
        self.origin = self.root / 'origin.git'
        self.proof = self.root / 'publication.json'
        self.forge = self.root / 'forge.json'
        self.edges = parse_edges((FD.parent / 'GRAPH.md').read_text())
        subprocess.run(['git', 'init', '--bare', '-q', self.origin], check=True)
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.com')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('remote', 'add', 'origin', self.origin)
        self.write('base.txt', 'base')
        self.commit('base')
        self.base = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'main')
        self.git('switch', '-q', '-c', 'task')
        self.write('candidate.txt', 'candidate')
        self.project = self.root / 'project'
        self.project.mkdir()
        self.fragment = self.root / 'evidence.md'
        self.fragment.write_text('A fixture command passed.\n')

    def git(self, *args):
        return subprocess.run(['git', '-C', self.repo, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, path, text):
        (self.repo / path).write_text(text + '\n')

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-qm', message)

    def cli(self, action, *args, base='main', **kwargs):
        result = subprocess.run(
            [sys.executable, FD / 'publication.py', action, '--repo', self.repo,
             '--head', 'task', '--base', base, *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, kwargs.get('code', 0), result.stderr + result.stdout)
        output = json.loads(result.stdout)
        if result.returncode == 1:
            self.assertIn(output['next'], self.edges['shipper'])
        return output

    def snapshot(self, base='main', sha=None, stack_start=None, final=False):
        options = ['--stack-start', stack_start] if stack_start else []
        if final:
            options.append('--stack-final')
        return self.cli('snapshot', '--base-sha', sha or self.base, *options, base=base)

    def capture(self, argv):
        result = subprocess.run(
            [sys.executable, RUNTIME, 'run', '--repo', self.repo,
             '--directory', self.root / 'receipts', '--', *argv],
            check=True, capture_output=True, text=True)
        return json.loads(result.stdout)['evidence']

    def validate(self, base='main', sha=None, stack_start=None, final=False):
        snapshot = self.snapshot(base, sha, stack_start, final)
        check_base = (None if final else stack_start) or sha or self.base
        scope = ['--repo', str(self.repo), '--base', check_base]
        commands = {
            'floor': [sys.executable, str(FD / 'floor-guard.py'), *scope],
            'scoped': [sys.executable, str(FD / 'tester-checks.py'), *scope,
                       '--project', str(self.project), '--directory', str(self.root / 'scoped'),
                       '--work-kind', 'chore'],
            'test': [sys.executable, '-c',
                     "from pathlib import Path; assert Path('candidate.txt').read_text() == 'candidate\\n'"],
        }
        records = {name: self.capture(argv) for name, argv in commands.items()}
        proof = {
            'version': 1,
            'quality': {'result': 'ok', 'snapshot': snapshot},
            'review': {'spec_verdict': 'pass', 'quality_verdict': 'pass', 'snapshot': snapshot},
            'tester': {'hard_gate': 'pass', 'snapshot': snapshot,
                       'required': commands, 'receipts': records},
            'evidence': {'result': 'ok', 'snapshot': self.snapshot(base, sha, stack_start, final),
                         'fragment': str(self.fragment),
                         'fragment_sha256': hashlib.sha256(self.fragment.read_bytes()).hexdigest(),
                         'artifacts': {}},
        }
        self.save(proof)
        return proof

    def save(self, proof):
        self.proof.write_text(json.dumps(proof))

    def push(self, *args, **kwargs):
        return self.cli('push', '--proof', self.proof, *args, **kwargs)

    def pushed(self):
        return self.git('ls-remote', '--heads', 'origin', 'refs/heads/task')

    def test_current_receipts_allow_commit_and_push_then_check_existing_head(self):
        self.validate()
        self.commit('candidate')
        head = self.git('rev-parse', 'HEAD')
        self.assertEqual(self.push()['head'], head)
        self.assertTrue(self.pushed().startswith(head))
        self.assertEqual(self.push()['head'], head)
        self.assertEqual(self.cli('check', '--proof', self.proof)['head'], head)

    def test_missing_or_invalid_required_receipts_route_to_tester_without_push(self):
        self.assertEqual(self.push(code=1)['next'], 'review')
        proof = self.validate()
        original = proof['tester']['receipts'].pop('test')
        self.save(proof)
        self.commit('candidate')
        self.assertEqual(self.push(code=1)['next'], 'tester')
        self.assertFalse(self.pushed())
        proof['tester']['receipts']['test'] = original
        (Path(original).parent / 'output.log').write_text('edited')
        self.save(proof)
        self.assertEqual(self.push(code=1)['next'], 'tester')
        self.assertFalse(self.pushed())
        self.validate()
        self.assertEqual(self.push()['status'], 'current')

    def test_fresh_tester_attempt_cannot_replay_a_same_tree_dynamic_receipt(self):
        proof = self.validate()
        proof['tester']['snapshot'] = self.snapshot()
        self.save(proof)
        self.commit('candidate')
        self.assertEqual(self.push(code=1)['next'], 'tester')
        self.assertFalse(self.pushed())

    def test_changed_evidence_blocks_forge_write_for_existing_head(self):
        self.validate()
        self.commit('candidate')
        self.push()
        self.forge.write_text(json.dumps({'remote': str(self.origin), 'calls': [], 'pulls': []}))
        env = {**os.environ, 'DELIVERY_FIXTURE': str(self.forge),
               'PATH': f"{ROOT / 'tests/fixtures/delivery'}{os.pathsep}{os.environ['PATH']}"}
        # Use the same guarded command sequence as shipper with the existing GitHub fixture.
        command = [
            'sh', '-c',
            '"$1" "$2" check --repo "$3" --head task --base main --proof "$4" && '
            '"$1" "$5" --repo fixture/product --head task --base main --title Fixture --body-file "$6"',
            'fixture', sys.executable, FD / 'publication.py', self.repo, self.proof,
            FD / 'delivery_pr.py', self.fragment,
        ]
        before = self.fragment.read_text()
        self.fragment.write_text('Changed after validation.\n')
        blocked = subprocess.run(command, env=env, capture_output=True, text=True)
        self.assertEqual(blocked.returncode, 1, blocked.stdout + blocked.stderr)
        self.assertEqual(json.loads(blocked.stdout)['next'], 'evidence')
        self.assertEqual(json.loads(self.forge.read_text())['calls'], [])
        self.fragment.write_text(before)
        allowed = subprocess.run(command, env=env, capture_output=True, text=True)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
        self.assertEqual(len(json.loads(self.forge.read_text())['pulls']), 1)
        resumed = subprocess.run(command, env=env, capture_output=True, text=True)
        self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)
        self.assertEqual(len(json.loads(self.forge.read_text())['calls']), 1)

    def test_rebase_with_identical_tree_still_requires_review_then_new_tests(self):
        self.validate()
        self.commit('candidate')
        tree = self.git('rev-parse', 'HEAD^{tree}')
        self.git('switch', '-q', 'main')
        self.git('commit', '--allow-empty', '-qm', 'new base, same contents')
        base = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'main')
        self.git('switch', '-q', 'task')
        self.git('rebase', '-q', 'main')
        self.assertEqual(self.git('rev-parse', 'HEAD^{tree}'), tree)
        self.assertEqual(self.push(code=1)['next'], 'review')
        self.assertFalse(self.pushed())
        self.validate(sha=base)
        self.assertEqual(self.push()['status'], 'current')

    def test_changed_candidate_after_validation_routes_back_to_review(self):
        self.validate()
        self.write('extra.txt', 'changed before commit')
        self.commit('different candidate')
        self.assertEqual(self.push(code=1)['next'], 'review')
        self.assertFalse(self.pushed())
        self.validate()
        self.assertEqual(self.push()['status'], 'current')

    def test_stack_umbrella_preserves_integrated_history_and_uses_default_floor(self):
        self.commit('integrated stack')
        start = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'task')
        self.git('switch', '-q', 'main')
        self.write('upstream.txt', 'new upstream changes')
        self.commit('advance default')
        new_base = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'main')
        self.git('switch', '-q', 'task')
        self.git('merge', '--no-ff', '-qm', 'Integrate current default', new_base)
        head = self.git('rev-parse', 'HEAD')
        self.assertEqual(self.git('rev-parse', 'HEAD^1'), start)
        self.validate(sha=new_base, stack_start=start, final=True)
        self.assertEqual(self.push('--stack-start', start, '--stack-final', '--expected-head', start,
                                   '--expected-base', new_base)['head'], head)

    def test_stack_uses_slice_floor_and_assigned_destination(self):
        self.git('branch', 'destination', self.base)
        self.git('push', '-q', 'origin', 'destination')
        (self.repo / 'candidate.txt').unlink()
        self.write('prior.txt', 'previous slice')
        self.commit('previous slice')
        start = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'task')
        self.write('candidate.txt', 'candidate')
        self.validate(base='destination', stack_start=start)
        self.commit('candidate')
        self.assertEqual(self.push('--stack-start', start, '--expected-head', self.base,
                                   '--expected-base', self.base, base='destination', code=2)['status'], 'blocked')
        result = self.push('--stack-start', start, '--expected-head', start,
                           '--expected-base', self.base, base='destination')
        self.assertEqual(result['status'], 'current')


if __name__ == '__main__':
    unittest.main()
