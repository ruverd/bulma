import importlib.util
import json
import runpy
from pathlib import Path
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

    def response(self, *args):
        if args[0:2] == ('api', 'graphql'):
            return b'[{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[]}}}}}]'
        if 'application/vnd.github.diff' in args:
            return b'diff'
        if '/files?' in args[1]:
            return b'[[{"filename":"new","previous_filename":"old"}]]'
        return b'[[]]'

    def test_collect_and_race(self):
        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', side_effect=self.response):
            result = m.collect('o/r', 1, self.root)
        self.assertEqual(result, self.snapshot)
        self.assertEqual((self.root / 'PR_FILES.txt').read_text(), 'new\nold\n')
        changed = dict(self.pr, head={'sha': 'c' * 40})
        with patch.object(m, 'pr', side_effect=[self.pr, changed]), patch.object(m, 'gh', side_effect=self.response):
            with self.assertRaises(ValueError):
                m.collect('o/r', 1, self.root)
        self.assertFalse((self.root / 'snapshot.json').exists())

    def test_graphql_error_invalidates_old_snapshot(self):
        with patch.object(m, 'pr', return_value=self.pr), patch.object(m, 'gh', return_value=b'[{"errors":["denied"]}]'):
            with self.assertRaises(ValueError):
                m.collect('o/r', 1, self.root)
        self.assertFalse((self.root / 'snapshot.json').exists())


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.head = '111ad48a85894f5266e0470a92677a0b99ccbadb'
        self.pin = dict(repo='example/platform', pr=819, head=self.head, base_ref='launchpad/p0-dev-7697')
        self.qa = dict(__typename='StatusContext', id='qa', context='AI QA readiness (#819)',
                       state='PENDING', isRequired=False)
        self.check = dict(__typename='CheckRun', id='ci', name='CI gate',
                          status='COMPLETED', conclusion='SUCCESS', isRequired=True)
        self.job = dict(name='turbo test', status='completed', conclusion='success')
        self.run = dict(headSha=self.head, workflowName='CI', status='completed',
                        conclusion='success', jobs=[self.job])
        self.actions = dict(head=self.head, runs=[self.run], error=None)
        self.gate = runpy.run_path(str(SCRIPT.with_name('gate.py')))
        self.first = self.page([self.check], True)
        self.last = self.page([self.qa], False)

    def page(self, nodes, more):
        contexts = dict(nodes=nodes, totalCount=2, pageInfo=dict(hasNextPage=more, endCursor=nodes[-1]['id']))
        commit = dict(oid=self.head, statusCheckRollup=dict(state='PENDING', contexts=contexts))
        pr = dict(number=819, headRefOid=self.head, baseRefName=self.pin['base_ref'],
                  commits=dict(nodes=[dict(commit=commit)]))
        return dict(data=dict(repository=dict(pullRequest=pr)))

    def collect(self, pages=None):
        with patch.object(m, 'gh', return_value=json.dumps(
                pages if pages is not None else [self.first, self.last]).encode()) as gh:
            rollup = m.collect_rollup(self.pin['repo'], 819, self.head)
        args = gh.call_args.args
        self.assertIn('--paginate', args)
        self.assertIn('isRequired(pullRequestNumber:$number)', ' '.join(args))
        return rollup

    def classify(self, rollup=None):
        return self.gate['classify_ci'](self.actions, rollup or self.collect(), self.pin)

    def test_optional_readiness(self):
        rollup = self.collect()
        self.assertEqual(rollup['state'], 'PENDING')
        self.assertEqual(self.classify(rollup), 'success')
        self.assertEqual(self.gate['classify_ci'](self.actions, rollup), 'pending')
        for key in ('repo', 'pr', 'head', 'base_ref'):
            with self.subTest(key=key), patch.dict(self.pin, {key: 'other'}):
                self.assertNotEqual(self.classify(rollup), 'success')

    def test_no_other_pending_or_unproven_status(self):
        for change in [dict(isRequired=True), dict(isRequired=None), dict(isRequired=0),
                       dict(context='AI QA readiness (#820)'), dict(context='deploy'),
                       dict(state='EXPECTED'), dict(state='ERROR'), dict(state='FAILURE'),
                       dict(state='UNKNOWN'), dict(__typename='CheckRun')]:
            with self.subTest(change=change), patch.dict(self.qa, change):
                self.assertNotEqual(self.classify(), 'success')
        for change in [dict(status='QUEUED'), dict(conclusion='FAILURE'), dict(conclusion='SKIPPED'),
                       dict(conclusion='NEUTRAL'), dict(isRequired=None), dict(id='qa'),
                       dict(__typename='Other')]:
            with self.subTest(change=change), patch.dict(self.check, change):
                self.assertNotEqual(self.classify(), 'success')

    def test_incomplete_rollup(self):
        for pages in [[self.first], [self.last], [self.first, dict(self.last, errors=['403'])],
                      [self.first, {}], [self.first, self.first]]:
            self.assertNotEqual(self.classify(self.collect(pages)), 'success')
        pr = self.last['data']['repository']['pullRequest']
        with patch.dict(pr, headRefOid='other'):
            self.assertNotEqual(self.classify(), 'success')
        for state in ['FAILURE', 'ERROR', 'EXPECTED', 'UNKNOWN', None]:
            self.assertNotEqual(self.classify(dict(self.collect(), state=state)), 'success')

    def test_requires_proven_execution(self):
        for change in [dict(headSha='old'), dict(jobs=[]), dict(jobs_error='403'),
                       dict(conclusion='failure'), dict(status='in_progress')]:
            with self.subTest(change=change), patch.dict(self.run, change):
                self.assertNotEqual(self.classify(), 'success')
        with patch.dict(self.actions, runs=[self.run] * 100):
            self.assertNotEqual(self.classify(), 'success')
        for conclusion in ['failure', 'skipped', 'neutral', None]:
            with patch.dict(self.job, conclusion=conclusion):
                self.assertNotEqual(self.classify(), 'success')


if __name__ == '__main__':
    unittest.main()
