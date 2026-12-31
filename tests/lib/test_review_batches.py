import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parents[2] / 'skills/bulma-code-review/scripts/batch-plan.py'
spec = importlib.util.spec_from_file_location('batch_plan', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def section(path):
    return (f'diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n'
            '@@ -1,1 +1,2 @@\n x\n+y\n')


class BatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, paths, diff_source='api', churn=2):
        files = [{'filename': p, 'additions': churn, 'deletions': 0} for p in paths]
        (self.root / 'files.json').write_text(json.dumps([files]))
        (self.root / 'PR_PATCH.diff').write_text(''.join(section(p) for p in paths))
        (self.root / 'snapshot.json').write_text(json.dumps(
            {'head': 'h' * 40, 'base': 'b' * 40, 'diff_source': diff_source}))

    def test_small_and_large_prs_do_not_batch(self):
        self.write([f'src/f{i}.ts' for i in range(30)])
        self.assertFalse(m.plan(self.root, 15, 1500)['batched'])
        self.assertFalse((self.root / 'batches.json').exists())

    def test_explicit_full_coverage_requires_each_hunk(self):
        self.write(['src/a.ts'], churn=1)
        self.assertTrue(m.plan(self.root, 15, 1500, full_coverage=True)['batched'])
        batch = self.root / 'batches/01'
        (batch / 'findings.json').write_text('[]')
        for hunks in (None, [], [1, 1], [True], [2], [1]):
            with self.subTest(hunks=hunks):
                row = {'path': 'src/a.ts', 'checked': 'logic'}
                if hunks is not None:
                    row['hunks'] = hunks
                (batch / 'coverage.json').write_text(json.dumps([row]))
                summary, complete = m.merge(self.root)
                self.assertEqual(complete, hunks == [1] and type(hunks[0]) is int)
                self.assertEqual(summary['uncovered'], [] if complete else ['src/a.ts'])

    def test_full_coverage_rejects_incomplete_patch(self):
        self.write(['src/a.ts'], churn=2)
        with self.assertRaisesRegex(ValueError, 'diff line counts do not match'):
            m.plan(self.root, 15, 1500, full_coverage=True)
        self.assertFalse((self.root / 'batches.json').exists())

    def test_full_coverage_accepts_metadata_for_quoted_rename(self):
        path = 'src/café.ts'
        self.write([path], churn=0)
        (self.root / 'PR_PATCH.diff').write_text(
            'diff --git a/src/old.ts "b/src/caf\\303\\251.ts"\n'
            'similarity index 100%\nrename from src/old.ts\nrename to "src/caf\\303\\251.ts"\n')
        m.plan(self.root, 15, 1500, full_coverage=True)
        batch = self.root / 'batches/01'
        (batch / 'findings.json').write_text('[]')
        (batch / 'coverage.json').write_text(json.dumps(
            [{'path': path, 'checked': 'rename metadata', 'hunks': []}]))
        self.assertTrue(m.merge(self.root)[1])

    def test_api_refusal_batches_even_when_few_files(self):
        self.write(['src/a.ts'], diff_source='local')
        self.assertTrue(m.plan(self.root, 15, 1500)['batched'])

    def test_churn_threshold_batches(self):
        self.write([f'src/f{i}.ts' for i in range(10)], churn=600)
        result = m.plan(self.root, 15, 1500)
        self.assertTrue(result['batched'])
        manifest = json.loads((self.root / 'batches.json').read_text())
        self.assertTrue(all(b['churn'] <= 1500 for b in manifest['batches']))

    def test_very_large_pr_plans_hotspots_first(self):
        self.plan_large()

    def plan_large(self):
        paths = [f'src/ui/c{i}.tsx' for i in range(40)]
        paths += [f'src/auth/guard{i}.ts' for i in range(12)]
        paths += ['package-lock.json', 'src/ui/__snapshots__/c.snap']
        self.write(paths)
        result = m.plan(self.root, 15, 1500)
        self.assertTrue(result['batched'])
        manifest = json.loads((self.root / 'batches.json').read_text())
        batches = manifest['batches']
        self.assertTrue(all(len(b['files']) <= 15 for b in batches[:-1]))
        self.assertTrue(batches[0]['files'][0].startswith('src/auth/'))
        self.assertTrue(batches[-1]['mechanical'])
        planned = [p for b in batches for p in b['files']]
        self.assertEqual(sorted(planned), sorted(paths))
        first = self.root / batches[0]['dir']
        self.assertIn('diff --git a/src/auth/', (first / 'PATCH.diff').read_text())
        self.assertEqual(sum(p.startswith('src/auth/') for p in batches[0]['files']), 12)
        self.assertEqual((first / 'FILES.txt').read_text().split(), batches[0]['files'])
        self.assertEqual((first / 'PATCH.diff').read_text().count('diff --git'), len(batches[0]['files']))
        return manifest

    def test_merge_one_artifact_and_detects_gaps(self):
        manifest = self.plan_large()
        batches = manifest['batches']
        for index, batch in enumerate(batches):
            folder = self.root / batch['dir']
            rows = [{'path': p, 'checked': 'logic'} for p in batch['files']]
            if index == 1:
                rows = rows[:-1]
            (folder / 'coverage.json').write_text(json.dumps(rows))
            found = [{'path': batch['files'][0], 'line': 2, 'severity': 'nit', 'class': 'naming'},
                     {'severity': 'nit', 'title': 'Validation evidence',
                      'criterion': 'Record mutation-red results',
                      'evidence_url': 'https://example.com/ticket/123'}]
            if index == 0:
                found.append({'severity': 'medium', 'title': 'Validation evidence',
                              'kind': 'acceptance', 'axis': 'spec',
                              'criterion': 'Record mutation-red results',
                              'evidence_url': 'https://example.com/ticket/123'})
            if index == 0:
                found.append({'path': batch['files'][0], 'line': 2, 'severity': 'blocker', 'class': 'naming'})
            (folder / 'findings.json').write_text(json.dumps(found))
        summary, complete = m.merge(self.root)
        self.assertFalse(complete)
        self.assertEqual(summary['uncovered'], [batches[1]['files'][-1]])
        merged = json.loads((self.root / 'findings.json').read_text())
        self.assertEqual(merged[0]['severity'], 'blocker')
        self.assertEqual(len(merged), len(batches) + 1)
        self.assertEqual(merged[1]['severity'], 'medium')
        self.assertEqual(merged[1]['criterion'], 'Record mutation-red results')
        self.assertEqual(summary['findings']['medium'], 1)
        folder = self.root / batches[1]['dir']
        (folder / 'coverage.json').write_text(json.dumps([{'path': p} for p in batches[1]['files']]))
        summary, complete = m.merge(self.root)
        self.assertFalse(complete)
        self.assertEqual(summary['uncovered'], batches[1]['files'])
        (folder / 'coverage.json').write_text(json.dumps(
            [{'path': p, 'checked': 'logic'} for p in batches[1]['files']]))
        summary, complete = m.merge(self.root)
        self.assertTrue(complete)
        self.assertEqual(summary['covered_files'], summary['changed_files'])
        (self.root / batches[2]['dir'] / 'findings.json').unlink()
        summary, complete = m.merge(self.root)
        self.assertFalse(complete)
        self.assertEqual(summary['missing_batches'], [batches[2]['id']])

    def test_merge_preserves_independent_findings_at_same_anchor(self):
        self.write(['src/a.ts'], diff_source='local')
        m.plan(self.root, 15, 1500)
        batch = self.root / 'batches/01'
        (batch / 'coverage.json').write_text('[{"path":"src/a.ts","checked":"logic"}]')
        shared = {'path': 'src/a.ts', 'line': 2, 'class': 'retry'}
        findings = [
            dict(shared, title='Retry repeats write', severity='major'),
            dict(shared, title='Retry drops audit', severity='major'),
            dict(shared, title='Retry repeats write', severity='blocker'),
        ]
        (batch / 'findings.json').write_text(json.dumps(findings))
        summary, complete = m.merge(self.root)
        self.assertTrue(complete)
        self.assertEqual(summary['findings']['blocker'], 1)
        self.assertEqual(summary['findings']['major'], 1)
        merged = json.loads((self.root / 'findings.json').read_text())
        self.assertEqual([finding['title'] for finding in merged],
                         ['Retry repeats write', 'Retry drops audit'])

    def test_merge_refuses_stale_manifest(self):
        self.plan_large()
        (self.root / 'snapshot.json').write_text(json.dumps({'head': 'n' * 40, 'base': 'b' * 40}))
        summary, complete = m.merge(self.root)
        self.assertFalse(complete)
        self.assertIn('error', summary)


if __name__ == '__main__':
    unittest.main()
