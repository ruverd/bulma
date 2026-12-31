#!/usr/bin/env python3
"""Plan and reconcile LSTM review actions against the proved PR head."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

RELEASE_LABEL = 'release-blocker'
PR_FIELDS = 'state,headRefOid,baseRefOid,headRefName,isDraft,mergeable,reviewDecision,labels,body,updatedAt'
ACTION_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


def blocked_reason(state):
    if state['pr_state'] != 'OPEN':
        return 'PR is not open'
    if state['code_changed'] is not True:
        return 'no feedback-driven code change'
    if state['proof_pass'] is not True:
        return 'final proof did not pass'
    if not state['head'] or state['proof_sha'] != state['head']:
        return 'final proof does not match the live PR head'
    return None


def latest_reviews(reviews):
    if not isinstance(reviews, list):
        raise ValueError('reviews must be a fully paginated, flattened REST list')
    latest = {}
    for review in sorted(reviews, key=lambda r: (r.get('submitted_at') or '', r['id'])):
        login = (review['user'] or {}).get('login')
        if login and review['state'] in ('APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'):
            latest[login] = review
    return latest


def plan(state):
    result = {'dismiss': [], 'request': [], 'reason': blocked_reason(state)}
    if result['reason']:
        return result
    latest = latest_reviews(state['reviews'])
    addressed = {str(i) for i in state['addressed_review_ids']}
    result['dismiss'] = [
        latest[login]['id'] for login in sorted(latest)
        if latest[login]['state'] == 'CHANGES_REQUESTED' and str(latest[login]['id']) in addressed
    ]

    pending = set(state.get('requested_reviewers', []))
    for login in sorted(set(state.get('original_reviewers', []))):
        review = latest.get(login)
        if review and review['state'] == 'APPROVED':
            continue
        if state.get('review_decision') != 'APPROVED' and login not in pending:
            result['request'].append(login)
    result['reason'] = 'planned from final proof and review snapshot'
    return result


def gh(*args):
    return subprocess.run(['gh', *args], capture_output=True, text=True)


def gh_error(response):
    return ValueError(response.stderr.strip() or f'gh exited with status {response.returncode}')


def gh_json(*args):
    response = gh(*args)
    if response.returncode:
        raise gh_error(response)
    return json.loads(response.stdout)


def pages(endpoint):
    return [item for page in gh_json('api', endpoint, '--paginate', '--slurp') for item in page]


def pr_view(repo, pr):
    return gh_json('pr', 'view', str(pr), '--repo', repo, '--json', PR_FIELDS)


def confirm_dismissal(endpoint, review_id, message, already_dismissed):
    if not already_dismissed:
        response = gh_json('api', '-X', 'PUT', f'{endpoint}/dismissals',
                           '-f', 'event=DISMISS', '-f', f'message={message}')
        if response.get('id') != review_id or response.get('state') != 'DISMISSED':
            raise ValueError('PUT did not return the exact review in state DISMISSED')
    confirmed = gh_json('api', endpoint)
    if confirmed.get('id') != review_id or confirmed.get('state') != 'DISMISSED':
        raise ValueError('readback did not confirm the exact review in state DISMISSED')
    return {'id': confirmed['id'], 'state': confirmed['state']}


def dismiss(state, repo, pr, review_id, message):
    try:
        reason = blocked_reason(state)
        if reason:
            raise ValueError(reason)
        if review_id not in plan(state)['dismiss']:
            raise ValueError('review was not in the proved dismissal plan')
        if not message.strip():
            raise ValueError('a dismissal reason with proof is required')

        reviews_endpoint = f'repos/{repo}/pulls/{pr}/reviews'
        reviews = pages(reviews_endpoint)
        live_pr = gh_json('pr', 'view', str(pr), '--repo', repo, '--json', 'state,headRefOid')
        live = dict(state, pr_state=live_pr['state'], head=live_pr['headRefOid'], reviews=reviews)
        reason = blocked_reason(live)
        if reason:
            raise ValueError(reason)

        already = any(review['id'] == review_id and review['state'] == 'DISMISSED' for review in reviews)
        if not already and review_id not in plan(live)['dismiss']:
            raise ValueError('review is no longer the active change request for its reviewer')
        return confirm_dismissal(f'{reviews_endpoint}/{review_id}', review_id, message, already)
    except ACTION_ERRORS as exc:
        raise ValueError(f'review {review_id}: {exc}') from exc


THREADS_QUERY = '''
query($owner: String!, $name: String!, $pr: Int!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $pr) {
      reviewThreads(first: 100, after: $endCursor) {
        nodes { id isResolved comments(first: 1) { nodes { databaseId } } }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
'''


def has_release_label(view):
    return any(label['name'] == RELEASE_LABEL for label in view['labels'])


def snapshot(repo, pr):
    owner, name = repo.split('/')
    view = pr_view(repo, pr)
    reviews = pages(f'repos/{repo}/pulls/{pr}/reviews')
    inline = pages(f'repos/{repo}/pulls/{pr}/comments')
    comments = pages(f'repos/{repo}/issues/{pr}/comments')
    thread_pages = gh_json('api', 'graphql', '--paginate', '--slurp', '-f', f'query={THREADS_QUERY}',
                           '-f', f'owner={owner}', '-f', f'name={name}', '-F', f'pr={pr}')
    threads = [thread for page in thread_pages
               for thread in page['data']['repository']['pullRequest']['reviewThreads']['nodes']]
    event = None
    if has_release_label(view):
        events = pages(f'repos/{repo}/issues/{pr}/events')
        matching = [item for item in events if item['event'] in ('labeled', 'unlabeled')
                    and item['label']['name'] == RELEASE_LABEL]
        if matching:
            last = max(matching, key=lambda item: (item['created_at'], item['id']))
            if last['event'] == 'labeled':
                actor = last['actor'] or {}
                event = {'id': last['id'], 'actor': actor.get('login'), 'actor_type': actor.get('type')}
    if pr_view(repo, pr) != view:
        raise ValueError('PR changed while reading feedback. Refresh the snapshot.')

    # Keep the binding valid across the change-request dismissals we perform.
    review_text = sorted((r['id'], r['body'],
                          'CHANGES_REQUESTED' if r['state'] == 'DISMISSED' else r['state'])
                         for r in reviews)
    inline_text = sorted((c['id'], c['body'], c['pull_request_review_id'],
                          c.get('in_reply_to_id')) for c in inline)
    comment_text = sorted((c['id'], c['body']) for c in comments)
    thread_state = sorted((t['id'], t['isResolved']) for t in threads)
    feedback = [review_text, inline_text, comment_text, thread_state]
    binding = [repo.lower(), pr, view['headRefOid'], view['baseRefOid'], view['body'], feedback]
    return {'view': view, 'reviews': reviews, 'inline': inline, 'comments': comments,
            'threads': threads, 'release_label_event': event,
            'feedback_digest': hashlib.sha256(json.dumps(binding).encode()).hexdigest()}


def live_snapshot(state, repo, pr):
    live = snapshot(repo, pr)
    view = live['view']
    reason = blocked_reason(dict(state, pr_state=view['state'], head=view['headRefOid']))
    if reason:
        raise ValueError(reason)
    if state.get('feedback_digest') != live['feedback_digest']:
        raise ValueError('PR feedback or base changed since coverage was recorded')
    return live


def readiness_holds(state, live, active, pending):
    evidence = state.get('readiness') or {}
    view = live['view']
    holds = []
    if pending:
        holds.append('review actions still pending')
    if active or view['reviewDecision'] == 'CHANGES_REQUESTED':
        holds.append('changes still requested')
    if any(not t['isResolved'] for t in live['threads']):
        holds.append('review conversations still open')
    if evidence.get('remaining_feedback') != []:
        holds.append('actionable feedback remains or coverage is missing')
    if evidence.get('signoff_pending') is not False:
        holds.append('human sign-off pending or unverified')
    if evidence.get('release_blockers') != []:
        holds.append('release blockers remain or coverage is missing')
    if evidence.get('gates_pass') is not True:
        holds.append('applicable repository gates have not been proved')
    if view['mergeable'] != 'MERGEABLE':
        holds.append('PR mergeability is not confirmed')
    if has_release_label(view):
        event = live['release_label_event']
        if (not event or event['actor_type'] != 'Bot' or not event['actor']
                or evidence.get('release_label_actor') != event['actor']
                or evidence.get('release_label_event_id') != event['id']):
            holds.append('the current release-blocker label is not covered by verified Charlie fixes')
    return holds


def required_checks(repo, pr, branch):
    response = gh('pr', 'checks', str(pr), '--repo', repo, '--required', '--json', 'name,bucket')
    if response.returncode == 1 and response.stderr.strip() == f"no required checks reported on the '{branch}' branch":
        return []
    if not response.stdout.strip() or response.returncode not in (0, 1, 8):
        raise gh_error(response)
    checks = json.loads(response.stdout)
    if not isinstance(checks, list):
        raise gh_error(response)
    holds = [f"{check['name']} ({check['bucket']})" for check in checks if check['bucket'] != 'pass']
    if response.returncode and not holds:
        raise gh_error(response)
    return holds


def mutate_and_confirm(state, repo, pr, base, operation, args, confirmed):
    response = gh(*args)
    try:
        view = pr_view(repo, pr)
        reason = blocked_reason(dict(state, pr_state=view['state'], head=view['headRefOid']))
        if reason:
            raise ValueError(reason)
        if base != view['baseRefOid']:
            raise ValueError('PR base changed during mutation')
        if not confirmed(view):
            raise gh_error(response) if response.returncode else ValueError('readback did not confirm the change')
    except ACTION_ERRORS as exc:
        raise ValueError(f'{operation}: {exc}') from exc


def active_changes(live):
    return sorted(r['id'] for r in latest_reviews(live['reviews']).values()
                  if r['state'] == 'CHANGES_REQUESTED')


def unresolved_review_ids(live):
    reviews_by_comment = {c['id']: c['pull_request_review_id'] for c in live['inline']}
    return {reviews_by_comment[c['databaseId']]
            for t in live['threads'] if not t['isResolved']
            for c in t['comments']['nodes'] if c['databaseId'] in reviews_by_comment}


def complete(state, repo, pr, message):
    result = {'dismissed': [], 'active_changes_requested': None, 'ready': None,
              'release_label': None, 'holds': [], 'pending': []}
    try:
        reason = blocked_reason(state)
        if reason:
            raise ValueError(reason)
        if not message.strip():
            raise ValueError('a dismissal reason with proof is required')
        protected = {str(i) for i in state['protected_review_ids']}
        proved = {str(i) for i in state['addressed_review_ids']} - protected
        live = live_snapshot(state, repo, pr)
        review_ids = sorted(r['id'] for r in live['reviews'] if str(r['id']) in proved)
        for ident in review_ids:
            already = any(r['id'] == ident and r['state'] == 'DISMISSED' for r in live['reviews'])
            if not already and (ident not in active_changes(live) or ident in unresolved_review_ids(live)):
                continue
            endpoint = f'repos/{repo}/pulls/{pr}/reviews/{ident}'
            try:
                confirm_dismissal(endpoint, ident, message, already)
                result['dismissed'].append(ident)
            except ACTION_ERRORS as exc:
                result['pending'].append(f'review {ident}: {exc}')
            live = live_snapshot(state, repo, pr)

        def refresh():
            current = live_snapshot(state, repo, pr)
            active = active_changes(current)
            result['active_changes_requested'] = active
            result['holds'] = readiness_holds(state, current, active, result['pending'])
            return current

        live = refresh()
        if result['holds']:
            return result
        checks = required_checks(repo, pr, live['view']['headRefName'])
        if checks:
            result['holds'] = [f'required checks not passing: {", ".join(checks)}']
            return result
        live = refresh()
        if result['holds']:
            return result
        if live['view']['isDraft']:
            mutate_and_confirm(state, repo, pr, live['view']['baseRefOid'], 'mark ready',
                               ('pr', 'ready', str(pr), '--repo', repo),
                               lambda view: view['isDraft'] is False)
            result['ready'] = 'confirmed'
            live = refresh()
            if result['holds']:
                return result
            if has_release_label(live['view']):
                checks = required_checks(repo, pr, live['view']['headRefName'])
                if checks:
                    result['holds'] = [f'required checks not passing: {", ".join(checks)}']
                    return result
                live = refresh()
                if result['holds']:
                    return result
        else:
            result['ready'] = 'already ready'
        if not has_release_label(live['view']):
            result['release_label'] = 'absent'
        elif live['view']['isDraft']:
            result['holds'] = ['PR returned to draft before label cleanup']
        else:
            mutate_and_confirm(state, repo, pr, live['view']['baseRefOid'], f'remove {RELEASE_LABEL}',
                               ('api', '-X', 'DELETE', f'repos/{repo}/issues/{pr}/labels/{RELEASE_LABEL}'),
                               lambda view: not has_release_label(view))
            result['release_label'] = 'removed'
    except ACTION_ERRORS as exc:
        result['pending'].append(str(exc))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('state', type=Path, nargs='?')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dismiss', type=int, metavar='REVIEW_ID')
    mode.add_argument('--snapshot', action='store_true')
    mode.add_argument('--complete', action='store_true')
    parser.add_argument('--repo')
    parser.add_argument('--pr', type=int)
    parser.add_argument('--message')
    args = parser.parse_args()
    if (args.snapshot or args.complete or args.dismiss is not None) and not (args.repo and args.pr):
        parser.error('GitHub actions require --repo and --pr')
    if not args.snapshot and not args.state:
        parser.error('a state file is required')
    if (args.complete or args.dismiss is not None) and not args.message:
        parser.error('dismissal requires --message')
    try:
        if args.snapshot:
            result = snapshot(args.repo, args.pr)
        else:
            state = json.loads(args.state.read_text())
            if args.complete:
                result = complete(state, args.repo, args.pr, args.message)
            elif args.dismiss is not None:
                result = dismiss(state, args.repo, args.pr, args.dismiss, args.message)
            else:
                result = plan(state)
        print(json.dumps(result, indent=2))
        if args.complete and result['pending']:
            parser.exit(2)
    except ACTION_ERRORS as exc:
        parser.exit(2, str(exc) + '\n')


if __name__ == '__main__':
    main()
