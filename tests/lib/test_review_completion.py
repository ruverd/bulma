from copy import deepcopy
import json
import subprocess
import unittest
from unittest.mock import patch

from test_review_actions import m, review


class GitHub:
    repo = 'acme/app'
    pr = 7

    def __init__(self, *, label=False):
        self.view = {'state': 'OPEN', 'headRefOid': 'abc', 'baseRefOid': 'base',
                     'isDraft': True, 'mergeable': 'MERGEABLE',
                     'reviewDecision': 'CHANGES_REQUESTED', 'headRefName': 'feature', 'body': ''}
        self.labels = [{'name': 'keep-me'}]
        if label:
            self.labels.append({'name': m.RELEASE_LABEL})
        self.event = {'id': 10, 'event': 'labeled', 'created_at': '2026-12-31T12:00:00Z',
                      'label': {'name': m.RELEASE_LABEL},
                      'actor': {'login': 'release-review[bot]', 'type': 'Bot'}}
        self.reviews = [dict(review(1, 'CHANGES_REQUESTED', 'chris'), body='Fix the first bug'),
                        dict(review(2, 'CHANGES_REQUESTED', 'dana'), body='Fix the second bug')]
        self.inline = []
        self.comments = []
        self.threads = []
        self.checks = [{'name': 'required-ci', 'bucket': 'pass'}]
        self.writes = []
        self.denied = set()
        self.ambiguous = set()

    def proof(self, *proved):
        snap = m.snapshot(self.repo, self.pr)
        return {'pr_state': 'OPEN', 'head': 'abc', 'proof_sha': 'abc', 'proof_pass': True,
                'code_changed': True, 'addressed_review_ids': list(proved), 'protected_review_ids': [],
                'feedback_digest': snap['feedback_digest'],
                'readiness': {'remaining_feedback': [], 'signoff_pending': False,
                              'release_blockers': [], 'gates_pass': True,
                              'release_label_actor': 'release-review[bot]',
                              'release_label_event_id': self.event['id'] if m.has_release_label(snap['view']) else None}}

    def run(self, cmd, **kwargs):
        def reply(data=None, *, error='', code=0):
            return subprocess.CompletedProcess(cmd, code, json.dumps(data) if data is not None else '', error)

        def write(action, apply):
            self.writes.append(action)
            if action in self.denied:
                return reply(error='HTTP 403', code=1)
            data = apply()
            if action in self.ambiguous:
                return reply(error='connection reset', code=1)
            return reply(data)

        args = cmd[1:]
        if args[:2] == ['pr', 'view']:
            return reply(dict(self.view, labels=self.labels))
        if args[:2] == ['pr', 'checks']:
            if self.checks is None:
                return reply(error="no required checks reported on the 'feature' branch", code=1)
            code = 8 if any(check['bucket'] == 'pending' for check in self.checks) else 0
            return reply(self.checks, code=code)
        if args[:2] == ['pr', 'ready']:
            return write('ready', lambda: self.view.update(isDraft=False))
        if args[:2] == ['api', 'graphql']:
            return reply([{'data': {'repository': {'pullRequest': {'reviewThreads': {'nodes': self.threads}}}}}])
        if args[:3] == ['api', '-X', 'DELETE']:
            self.assert_endpoint(args[3], 'issues/7/labels/release-blocker')
            return write('label', lambda: self.labels.remove({'name': m.RELEASE_LABEL}))
        if args[:3] == ['api', '-X', 'PUT']:
            ident = int(args[3].split('/')[-2])
            self.assert_endpoint(args[3], f'pulls/7/reviews/{ident}/dismissals')

            def dismiss():
                row = next(r for r in self.reviews if r['id'] == ident)
                row['state'] = 'DISMISSED'
                if all(r['state'] == 'DISMISSED' for r in self.reviews):
                    self.view['reviewDecision'] = 'REVIEW_REQUIRED'
                return row

            return write(ident, dismiss)
        endpoint = args[1].removeprefix(f'repos/{self.repo}/')
        if endpoint == 'pulls/7/reviews':
            return reply([[r] for r in self.reviews])
        if endpoint.startswith('pulls/7/reviews/'):
            return reply(next(r for r in self.reviews if str(r['id']) == endpoint.split('/')[-1]))
        if endpoint == 'pulls/7/comments':
            return reply([self.inline])
        if endpoint == 'issues/7/comments':
            return reply([self.comments])
        if endpoint == 'issues/7/events':
            return reply([[self.event]])
        raise AssertionError(cmd)

    def assert_endpoint(self, actual, expected):
        if actual != f'repos/{self.repo}/{expected}':
            raise AssertionError(actual)


class ReviewCompletionTest(unittest.TestCase):
    def start(self, *, label=False):
        self.github = GitHub(label=label)
        run = patch.object(m.subprocess, 'run', side_effect=self.github.run)
        run.start()
        self.addCleanup(run.stop)

    def complete(self, state):
        return m.complete(state, self.github.repo, self.github.pr, 'fixed at abc, proof and summary URL')

    def test_dismisses_one_reviewer_even_with_other_unresolved(self):
        self.start(label=True)
        self.github.inline = [{'id': 30, 'body': 'second bug', 'pull_request_review_id': 2}]
        self.github.threads = [{'id': 'thread', 'isResolved': False,
                                'comments': {'nodes': [{'databaseId': 30}]}}]
        state = self.github.proof(1, 2)
        result = self.complete(state)
        self.assertEqual(result['dismissed'], [1])
        self.assertEqual(result['active_changes_requested'], [2])
        self.assertIn('review conversations still open', result['holds'])
        self.assertEqual(self.github.writes, [1])

    def test_both_resolved_confirms_ready_and_exact_label_removal(self):
        self.start(label=True)
        state = self.github.proof(1, 2)
        result = self.complete(state)
        self.assertEqual(self.github.writes, [1, 2, 'ready', 'label'])
        self.assertEqual(result['dismissed'], [1, 2])
        self.assertEqual(result['ready'], 'confirmed')
        self.assertEqual(result['release_label'], 'removed')
        self.assertEqual(self.github.labels, [{'name': 'keep-me'}])
        self.assertEqual(self.github.view['reviewDecision'], 'REVIEW_REQUIRED')
        again = self.complete(state)
        self.assertEqual(again['dismissed'], [1, 2])
        self.assertEqual(again['ready'], 'already ready')
        self.assertEqual(again['release_label'], 'absent')
        self.assertEqual(self.github.writes, [1, 2, 'ready', 'label'])

    def test_absent_release_label_needs_no_mutation(self):
        self.start()
        self.github.checks = None
        result = self.complete(self.github.proof(1, 2))
        self.assertEqual(self.github.writes, [1, 2, 'ready'])
        self.assertEqual(result['release_label'], 'absent')

    def test_stale_head_and_new_or_edited_feedback_hold_all_writes(self):
        self.start()
        state = self.github.proof(1, 2)
        self.github.view['headRefOid'] = 'new'
        self.assertIn('does not match the live PR head', self.complete(state)['pending'][0])
        self.github.view['headRefOid'] = 'abc'
        self.github.comments = [{'id': 40, 'body': 'New release concern'}]
        self.assertIn('feedback or base changed', self.complete(state)['pending'][0])
        self.github.comments = []
        self.github.reviews[0]['body'] = 'Edited feedback'
        self.assertIn('feedback or base changed', self.complete(state)['pending'][0])
        self.assertEqual(self.github.writes, [])

    def test_failed_dismissal_keeps_ready_and_label_held_but_continues(self):
        self.start(label=True)
        self.github.denied = {1}
        state = self.github.proof(1, 2)
        result = self.complete(state)
        self.assertEqual(result['dismissed'], [2])
        self.assertEqual(result['active_changes_requested'], [1])
        self.assertEqual(result['pending'], ['review 1: HTTP 403'])
        self.assertEqual(self.github.writes, [1, 2])
        self.github.denied.clear()
        result = self.complete(state)
        self.assertEqual(result['pending'], [])
        self.assertEqual(self.github.writes, [1, 2, 1, 'ready', 'label'])

    def test_failed_ready_preserves_label_and_failed_label_is_retryable(self):
        self.start(label=True)
        self.github.denied = {'ready'}
        state = self.github.proof(1, 2)
        self.assertEqual(self.complete(state)['pending'], ['mark ready: HTTP 403'])
        self.assertEqual(self.github.writes, [1, 2, 'ready'])
        self.github.denied = {'label'}
        result = self.complete(state)
        self.assertEqual(result['pending'], ['remove release-blocker: HTTP 403'])
        self.assertEqual(result['ready'], 'confirmed')
        self.assertIsNone(result['release_label'])
        self.github.denied.clear()
        self.assertEqual(self.complete(state)['release_label'], 'removed')
        self.assertEqual(self.github.writes, [1, 2, 'ready', 'ready', 'label', 'label'])

    def test_ambiguous_ready_and_label_results_are_confirmed_by_readback(self):
        self.start(label=True)
        self.github.ambiguous = {'ready', 'label'}
        result = self.complete(self.github.proof(1, 2))
        self.assertEqual(result['pending'], [])
        self.assertEqual(result['ready'], 'confirmed')
        self.assertEqual(result['release_label'], 'removed')

    def test_new_label_application_requires_its_own_evidence(self):
        self.start(label=True)
        state = self.github.proof(1, 2)
        self.github.event['id'] += 1
        self.assertIn('current release-blocker label', self.complete(state)['holds'][-1])
        self.github.event['actor']['login'] = 'human'
        state = self.github.proof(1, 2)
        self.assertIn('current release-blocker label', self.complete(state)['holds'][-1])
        self.assertEqual(self.github.writes, [1, 2])

    def test_manual_signoff_is_protected_and_holds_ready(self):
        self.start()
        state = self.github.proof(1, 2)
        state['protected_review_ids'] = [2]
        state['readiness']['signoff_pending'] = True
        result = self.complete(state)
        self.assertEqual(self.github.writes, [1])
        self.assertIn('human sign-off pending or unverified', result['holds'])

    def test_no_gate_proof_actionable_feedback_and_pending_ci_each_hold_ready(self):
        self.start()
        state = self.github.proof(1, 2)
        for changes, reason in [
            ({'gates_pass': False}, 'repository gates'),
            ({'remaining_feedback': [22]}, 'actionable feedback'),
            ({'release_blockers': [23]}, 'release blockers'),
        ]:
            with self.subTest(reason=reason):
                candidate = deepcopy(state)
                candidate['readiness'].update(changes)
                self.assertTrue(any(reason in hold for hold in self.complete(candidate)['holds']))
        self.github.checks[0]['bucket'] = 'pending'
        self.assertEqual(self.complete(state)['holds'], ['required checks not passing: required-ci (pending)'])
        self.assertEqual(self.github.writes, [1, 2])


if __name__ == '__main__':
    unittest.main()
