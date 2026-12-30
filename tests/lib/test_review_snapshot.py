import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parents[2] / 'skills/bulma-code-review/scripts/snapshot.py'
spec = importlib.util.spec_from_file_location('snapshot', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.context = self.root / 'CONTEXT.json'
        self.context.write_text('{"ac": ["works"], "rules": "hash"}')
        self.pr = {'head': {'sha': 'a' * 40}, 'base': {'sha': 'b' * 40, 'ref': 'main'},
                   'title': 'feature', 'body': 'AC'}
        self.snapshot = {'repo': 'o/r', 'pr': 1, **m.revision(self.pr)}
        (self.root / 'snapshot.json').write_text(json.dumps(self.snapshot))
        for name in m.ARTIFACTS:
            (self.root / name).write_text('[]')
        (self.root / 'analysis.json').write_text('{"pass": "deep", "critic": "ran"}')
        self.behavior = self.root / 'behavior-checks.json'
        self.behavior.write_text(json.dumps({
            'head': self.snapshot['head'], 'no_behavior_change': 'Only contributor guide wording changed.'
        }))

    def test_cache_invalidation(self):
        m.seal(self.root, self.context)
        self.assertTrue(m.valid(self.root, self.context))
        for key in ('head', 'base', 'body'):
            changed = dict(self.snapshot, **{key: 'changed'})
            (self.root / 'snapshot.json').write_text(json.dumps(changed))
            self.assertFalse(m.valid(self.root, self.context))
        (self.root / 'snapshot.json').write_text(json.dumps(self.snapshot))
        with patch.object(m, 'policy_hash', return_value='new-policy'):
            self.assertFalse(m.valid(self.root, self.context))
        self.context.write_text('changed acceptance')
        self.assertFalse(m.valid(self.root, self.context))

    def test_incomplete_and_modified_analysis(self):
        (self.root / 'analysis.json').write_text('{"pass":"deep","critic":"failed"}')
        with self.assertRaises(ValueError):
            m.seal(self.root, self.context)
        (self.root / 'analysis.json').write_text('{"pass":"deep","critic":"ran"}')
        m.seal(self.root, self.context)
        (self.root / 'bound.json').write_text('{"lost": "findings"}')
        self.assertFalse(m.valid(self.root, self.context))

    def test_low_risk_retention_requires_behavior_checks(self):
        receipt = self.behavior.read_text()
        (self.root / 'snapshot.json').write_text(json.dumps(dict(self.snapshot, risk='low')))
        for review_pass in ('deep', 'light'):
            with self.subTest(review_pass=review_pass):
                (self.root / 'analysis.json').write_text(json.dumps({
                    'pass': review_pass, 'risk': 'low', 'critic': 'skip'
                }))
                self.behavior.unlink()
                with self.assertRaises(FileNotFoundError):
                    m.seal(self.root, self.context)
                self.behavior.write_text(receipt)
                m.seal(self.root, self.context)
                self.assertTrue(m.valid(self.root, self.context))
                self.behavior.write_text('{}')
                self.assertFalse(m.valid(self.root, self.context))

    def response(self, *args):
        text = ' '.join(str(arg) for arg in args)
        if args[:2] == ('run', 'list'):
            return json.dumps([{
                'databaseId': 7, 'name': 'CI', 'status': 'completed',
                'conclusion': 'success', 'workflowName': 'CI',
                'headSha': 'a' * 40, 'attempt': 2, 'event': 'pull_request',
                'url': 'https://github.com/o/r/actions/runs/7',
            }]).encode()
        if args[:2] == ('run', 'view'):
            return b'{"jobs":[{"name":"build-and-test","status":"completed","conclusion":"success"}]}'
        if args[0:2] == ('api', 'graphql') and 'statusCheckRollup' in text:
            return json.dumps(self.rollup_pages()).encode()
        if args[0:2] == ('api', 'graphql'):
            return b'[{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[]}}}}}]'
        if 'application/vnd.github.diff' in args:
            return b'diff'
        if len(args) > 1 and '/files?' in args[1]:
            return b'[[{"filename":"new","previous_filename":"old"}]]'
        return b'[[]]'

    def rollup_pages(self):
        oid = self.snapshot['head']
        pages = []
        for index, context in enumerate(('build', 'test')):
            contexts = {
                'totalCount': 2, 'pageInfo': {'hasNextPage': index == 0},
                'nodes': [{'__typename': 'StatusContext', 'id': context, 'context': context,
                           'state': 'SUCCESS', 'isRequired': index == 0}],
            }
            pull = {'number': 1, 'headRefOid': oid, 'baseRefName': 'main',
                    'commits': {'nodes': [{'commit': {'oid': oid, 'statusCheckRollup': {
                        'state': 'SUCCESS', 'contexts': contexts,
                    }}}]}}
            pages.append({'data': {'repository': {'pullRequest': pull}}})
        return pages

    def test_rollup_rejects_base_change_between_pages(self):
        pages = self.rollup_pages()
        pages[1]['data']['repository']['pullRequest']['baseRefName'] = 'staging'
        with patch.object(m, 'try_json', return_value=(pages, None)):
            rollup = m.collect_rollup('o/r', 1, self.snapshot['head'])
        self.assertEqual(rollup['error'], 'rollup changed during pagination')
        self.assertNotIn('contexts', rollup)

    def test_required_pending_waits_before_diff_then_resumes_with_optional_pending(self):
        pages = self.rollup_pages()
        rollups = [page['data']['repository']['pullRequest']['commits']['nodes'][0]
                   ['commit']['statusCheckRollup'] for page in pages]
        required, optional = [rollup['contexts']['nodes'][0] for rollup in rollups]
        for rollup in rollups:
            rollup['state'] = 'PENDING'
        required['state'] = optional['state'] = 'PENDING'

        with (patch.object(m, 'pr', return_value=self.pr),
              patch.object(m, 'gh', side_effect=self.response) as github,
              patch.object(self, 'rollup_pages', return_value=pages)):
            for force in (False, True):
                github.reset_mock()
                result = m.collect('o/r', 1, self.root, force=force)
                self.assertEqual(result['ci_overall'], 'pending')
                self.assertEqual(result['reasons'], ['required check pending: build'])
                self.assertNotIn('diff_source', result)
                self.assertFalse((self.root / 'snapshot.json').exists())
                self.assertEqual(github.call_count, 1)
                self.assertEqual(github.call_args.args[:2], ('api', 'graphql'))

            gate_script = SCRIPT.with_name('gate.py')
            command = [sys.executable, str(gate_script), '--dir', str(self.root),
                       '--head', self.snapshot['head'], '--me', 'reviewer']
            wait = subprocess.run([*command, '--ci-only'], capture_output=True, check=False)
            self.assertEqual(wait.returncode, 1)
            self.assertEqual(json.loads(wait.stdout)['ci_overall'], 'pending')

            required['state'] = 'SUCCESS'
            github.reset_mock()
            intake_only = m.collect('o/r', 1, self.root, admission_only=True)
            self.assertTrue(intake_only['admitted'])
            self.assertNotIn('diff_source', intake_only)
            self.assertFalse((self.root / 'snapshot.json').exists())
            self.assertEqual(github.call_count, 1)
            github.reset_mock()
            resumed = m.collect('o/r', 1, self.root)
            self.assertEqual(resumed['diff_source'], 'api')
            self.assertTrue((self.root / 'snapshot.json').exists())
            self.assertFalse((self.root / 'pre-review-ci.json').exists())
            self.assertEqual(sum('application/vnd.github.diff' in ' '.join(call.args)
                                 for call in github.call_args_list), 1)
            intake = subprocess.run([*command, '--ci-only'], capture_output=True, check=False)
            publication = subprocess.run([*command, '--publication-ci'], capture_output=True, check=False)
            self.assertEqual(json.loads(intake.stdout)['ci_overall'], 'unverified')
            self.assertEqual(json.loads(publication.stdout)['ci_overall'], 'pending')

    def test_required_cancellation_collects_deferral_evidence_without_diff(self):
        pages = self.rollup_pages()
        for page in pages:
            rollup = page['data']['repository']['pullRequest']['commits']['nodes'][0]['commit']['statusCheckRollup']
            rollup['state'] = 'FAILURE'
        check = pages[0]['data']['repository']['pullRequest']['commits']['nodes'][0]['commit'][
            'statusCheckRollup']['contexts']['nodes'][0]
        check.update(__typename='CheckRun', name='compile', status='COMPLETED', conclusion='CANCELLED')

        with (patch.object(m, 'pr', return_value=self.pr),
              patch.object(m, 'gh', side_effect=self.response) as github,
              patch.object(self, 'rollup_pages', return_value=pages)):
            result = m.collect('o/r', 1, self.root)
            self.assertEqual(result['ci_overall'], 'failure')
            self.assertEqual(result['reasons'], ['required check cancelled: compile'])
            self.assertTrue((self.root / 'pre-review-ci.json').exists())
            self.assertFalse((self.root / 'snapshot.json').exists())
            self.assertEqual(github.call_count, 1)
            self.assertEqual(m.collect('o/r', 1, self.root, force=True)['diff_source'], 'api')

    def test_draft_opt_in_only_opens_draft_admission(self):
        self.pr['draft'] = True
        pages = self.rollup_pages()
        rollup = pages[0]['data']['repository']['pullRequest']['commits']['nodes'][0]['commit']['statusCheckRollup']
        required = rollup['contexts']['nodes'][0]
        with (patch.object(m, 'pr', return_value=self.pr),
              patch.object(m, 'gh', side_effect=self.response) as github,
              patch.object(self, 'rollup_pages', return_value=pages)):
            default = m.collect('o/r', 1, self.root, force=True)
            self.assertEqual(default['defer_reason'], 'draft')
            github.assert_not_called()

            required['state'] = 'PENDING'
            opted_in = m.collect('o/r', 1, self.root, draft=True)
            self.assertEqual(opted_in['ci_overall'], 'pending')
            self.assertFalse((self.root / 'snapshot.json').exists())

            required['state'] = 'FAILURE'
            self.assertEqual(m.collect('o/r', 1, self.root, draft=True)['ci_overall'], 'failure')
            required['state'] = 'SUCCESS'
            self.assertEqual(m.collect('o/r', 1, self.root, draft=True)['diff_source'], 'api')
            self.assertTrue(json.loads((self.root / 'snapshot.json').read_text())['draft'])

            self.pr['mergeable_state'] = 'dirty'
            github.reset_mock()
            conflict = m.collect('o/r', 1, self.root, draft=True, force=True)
            self.assertEqual(conflict['defer_reason'], 'conflict')
            github.assert_not_called()

    def test_collect_and_race(self):
        calls = []

        def record(*args):
            calls.append(args)
            return self.response(*args)

        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', side_effect=record):
            result = m.collect('o/r', 1, self.root)
        self.assertEqual(result, dict(self.snapshot, diff_source='api', risk='low'))
        self.assertEqual((self.root / 'PR_FILES.txt').read_text(), 'new\nold\n')
        actions = json.loads((self.root / 'actions.json').read_text())
        self.assertIsNone(actions['error'])
        run = actions['runs'][0]
        self.assertEqual(run['jobs'][0]['name'], 'build-and-test')
        self.assertEqual((run['headSha'], run['attempt'], run['url']),
                         (result['head'], 2, 'https://github.com/o/r/actions/runs/7'))
        rollup = json.loads((self.root / 'rollup.json').read_text())
        self.assertEqual((rollup['repo'], rollup['pr'], rollup['head'], rollup['base_ref']),
                         ('o/r', 1, result['head'], 'main'))
        self.assertEqual(rollup['state'], 'SUCCESS')
        self.assertEqual([item['isRequired'] for item in rollup['contexts']], [True, False])
        self.assertFalse(any('check-runs' in str(arg) or 'check-suites' in str(arg) for call in calls for arg in call))
        run_list_call = next(call for call in calls if call[:2] == ('run', 'list'))
        self.assertEqual(run_list_call[run_list_call.index('--commit') + 1], result['head'])
        self.assertEqual(set(run_list_call[run_list_call.index('--json') + 1].split(',')),
                         {'databaseId', 'name', 'status', 'conclusion', 'workflowName',
                          'headSha', 'attempt', 'url', 'event'})
        changed = dict(self.pr, head={'sha': 'c' * 40})
        with patch.object(m, 'pr', side_effect=[self.pr, changed]), patch.object(m, 'gh', side_effect=self.response):
            with self.assertRaises(ValueError):
                m.collect('o/r', 1, self.root)
        self.assertFalse((self.root / 'snapshot.json').exists())

    def test_ci_read_failure_still_snapshots(self):
        def flaky(*args):
            text = ' '.join(str(arg) for arg in args)
            if (args[:2] == ('run', 'list') or '/statuses?' in text
                    or (args[:2] == ('api', 'graphql') and 'statusCheckRollup' in text)):
                raise subprocess.CalledProcessError(1, 'gh', stderr=b'HTTP 403 Forbidden')
            return self.response(*args)

        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', side_effect=flaky):
            result = m.collect('o/r', 1, self.root)
        self.assertEqual(result['head'], 'a' * 40)
        actions = json.loads((self.root / 'actions.json').read_text())
        rollup = json.loads((self.root / 'rollup.json').read_text())
        self.assertEqual(actions['error'], '403')
        self.assertEqual(rollup['error'], '403')
        self.assertEqual(json.loads((self.root / 'statuses.json').read_text()), [[]])
        self.assertTrue((self.root / 'snapshot.json').exists())

    def test_failed_run_reads_log(self):
        def failed(*args):
            if args[:2] == ('run', 'list'):
                return (
                    b'[{"databaseId":9,"name":"CI","status":"completed","conclusion":"failure",'
                    b'"workflowName":"CI"}]'
                )
            if args[:2] == ('run', 'view') and '--log-failed' in args:
                return b'boom\n'
            if args[:2] == ('run', 'view'):
                return b'{"jobs":[{"name":"test","status":"completed","conclusion":"failure"}]}'
            return self.response(*args)

        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', side_effect=failed):
            m.collect('o/r', 1, self.root)
        actions = json.loads((self.root / 'actions.json').read_text())
        self.assertEqual(actions['runs'][0]['log_failed_tail'], 'boom')
        self.assertEqual(actions['runs'][0]['jobs'][0]['conclusion'], 'failure')

    def test_too_large_diff_falls_back_to_local_git(self):
        repo = self.root / 'clone'
        repo.mkdir()
        git = ['git', '-C', str(repo), '-c', 'user.email=t@t', '-c', 'user.name=t']
        subprocess.run([*git, 'init', '-q', '-b', 'main'], check=True)
        (repo / 'a.txt').write_text('one\n')
        subprocess.run([*git, 'add', '.'], check=True)
        subprocess.run([*git, 'commit', '-qm', 'base'], check=True)
        base = subprocess.check_output([*git, 'rev-parse', 'HEAD'], text=True).strip()
        (repo / 'a.txt').write_text('one\ntwo\n')
        subprocess.run([*git, 'commit', '-qam', 'head'], check=True)
        head = subprocess.check_output([*git, 'rev-parse', 'HEAD'], text=True).strip()
        pr = {'head': {'sha': head}, 'base': {'sha': base, 'ref': 'main'}, 'title': 't', 'body': ''}

        def refuse(*args):
            if 'Accept: application/vnd.github.diff' in args:
                raise subprocess.CalledProcessError(
                    1, 'gh', stderr=b'HTTP 406: Sorry, the diff exceeded the maximum number of lines (20000)')
            return self.response(*args).replace(b'a' * 40, head.encode())

        with patch.object(m, 'pr', return_value=pr), patch.object(m, 'gh', side_effect=refuse):
            with self.assertRaises(ValueError):
                m.collect('o/r', 1, self.root)
            self.assertFalse((self.root / 'snapshot.json').exists())
            result = m.collect('o/r', 1, self.root, checkout=repo)
        self.assertEqual(result['diff_source'], 'local')
        self.assertIn('+two', (self.root / 'PR_PATCH.diff').read_text())

        def broken(*args):
            if 'Accept: application/vnd.github.diff' in args:
                raise subprocess.CalledProcessError(1, 'gh', stderr=b'HTTP 500')
            return self.response(*args)

        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', side_effect=broken):
            with self.assertRaises(subprocess.CalledProcessError):
                m.collect('o/r', 1, self.root, checkout=repo)

    def test_graphql_error_invalidates_old_snapshot(self):
        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', return_value=b'[{"errors":["denied"]}]'):
            with self.assertRaises(ValueError):
                m.collect('o/r', 1, self.root)
        self.assertFalse((self.root / 'snapshot.json').exists())


if __name__ == '__main__':
    unittest.main()
