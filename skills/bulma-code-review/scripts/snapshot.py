#!/usr/bin/env python3
"""Collect a pinned PR snapshot and retain completed analysis while CI runs."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import runpy
import subprocess

THREADS = '''query($owner:String!, $name:String!, $number:Int!, $endCursor:String) {
 repository(owner:$owner, name:$name) { pullRequest(number:$number) {
 reviewThreads(first:100, after:$endCursor) {
 pageInfo { hasNextPage endCursor }
 nodes { id isResolved isOutdated comments(first:1) {
 nodes { databaseId url author { login } body } } }
 } } } }'''
ARTIFACTS = ('AC.md', 'bound.json', 'coverage.json', 'analysis.json', 'behavior-checks.json')
FAILED_RUN = {'failure', 'timed_out', 'cancelled', 'startup_failure', 'action_required', 'stale'}
RUN_FIELDS = ('databaseId', 'name', 'status', 'conclusion', 'workflowName',
              'headSha', 'attempt', 'url', 'event')
ROLLUP = '''query($owner:String!, $name:String!, $number:Int!, $endCursor:String) {
 repository(owner:$owner, name:$name) { pullRequest(number:$number) {
 number headRefOid baseRefName
 commits(last:1) { nodes { commit { oid statusCheckRollup {
 state contexts(first:100, after:$endCursor) {
 totalCount pageInfo { hasNextPage endCursor }
 nodes {
   __typename
   ... on StatusContext { id context state targetUrl isRequired(pullRequestNumber:$number) }
   ... on CheckRun { id name status conclusion detailsUrl isRequired(pullRequestNumber:$number)
     checkSuite { app { slug } workflowRun { databaseId event workflow { name } } }
   }
 }
 } } } } }
 } } }'''


FAILED_RUN = {'failure', 'timed_out', 'cancelled', 'startup_failure', 'action_required', 'stale'}
RUN_FIELDS = ('databaseId', 'name', 'status', 'conclusion', 'workflowName',
              'headSha', 'attempt', 'url')
ROLLUP = '''query($owner:String!, $name:String!, $number:Int!, $endCursor:String) {
 repository(owner:$owner, name:$name) { pullRequest(number:$number) {
 number headRefOid baseRefName
 commits(last:1) { nodes { commit { oid statusCheckRollup {
 state contexts(first:100, after:$endCursor) {
 totalCount pageInfo { hasNextPage endCursor }
 nodes {
   __typename
   ... on StatusContext { id context state isRequired(pullRequestNumber:$number) }
   ... on CheckRun { id name status conclusion isRequired(pullRequestNumber:$number) }
 }
 } } } } }
 } } }'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def gh(*args):
    return subprocess.check_output(['gh', *args], stderr=subprocess.PIPE)


def denial(exc):
    err = exc.stderr or b''
    text = err.decode('utf-8', 'replace') if isinstance(err, bytes) else str(err)
    blob = f'{exc.returncode} {text}'
    if '403' in blob or 'forbidden' in blob.lower():
        return '403'
    return f'exit {exc.returncode}'


def try_json(*args):
    try:
        return json.loads(gh(*args)), None
    except subprocess.CalledProcessError as exc:
        return None, denial(exc)
    except ValueError:
        return None, 'unreadable'


def graphql_denied(payload):
    messages = []
    for item in payload.get('errors') or []:
        messages.append(item if isinstance(item, str) else str(item.get('message') or item))
    blob = ' '.join(messages)
    return '403' if '403' in blob or 'forbidden' in blob.lower() else 'unreadable'


def collect_actions(repo, head):
    payload, err = try_json(
        'run', 'list', '-R', repo, '--commit', head, '--limit', '100',
        '--json', ','.join(RUN_FIELDS))
    if err or not isinstance(payload, list):
        return {'head': head, 'runs': [], 'error': err or 'unreadable'}
    runs = []
    for run in payload:
        if not isinstance(run, dict) or not isinstance(run.get('databaseId'), int):
            return {'head': head, 'runs': [], 'error': 'unreadable'}
        item = {key: run.get(key) for key in RUN_FIELDS}
        rid = str(run['databaseId'])
        viewed, jerr = try_json('run', 'view', rid, '-R', repo, '--json', 'jobs')
        jobs = viewed.get('jobs') if isinstance(viewed, dict) else viewed
        if jerr or not isinstance(jobs, list):
            item['jobs'] = None
            item['jobs_error'] = jerr or 'unreadable'
        else:
            item['jobs'] = jobs
        if str(run.get('conclusion') or '').lower() in FAILED_RUN:
            try:
                log = gh('run', 'view', rid, '-R', repo, '--log-failed')
                item['log_failed_tail'] = '\n'.join(log.decode('utf-8', 'replace').splitlines()[-200:])
            except subprocess.CalledProcessError as exc:
                item['log_failed_error'] = denial(exc)
        runs.append(item)
    return {'head': head, 'runs': runs, 'error': None}


def collect_rollup(repo, number, head):
    owner, name = repo.split('/')
    pages, err = try_json(
        'api', 'graphql', '--paginate', '--slurp', '-f', f'owner={owner}', '-f', f'name={name}',
        '-F', f'number={number}', '-f', 'query=' + ROLLUP)
    result = {'repo': repo, 'pr': number, 'head': head, 'state': None, 'error': err or 'unreadable'}
    if err or not isinstance(pages, list) or not pages:
        return result
    nodes = []
    try:
        for index, page in enumerate(pages):
            if page.get('errors'):
                result['error'] = graphql_denied(page)
                return result
            pull = page['data']['repository']['pullRequest']
            commit = pull['commits']['nodes'][0]['commit']
            if pull['number'] != number or pull['headRefOid'] != head or commit['oid'] != head:
                result['error'] = 'PR or head mismatch'
                return result
            rollup = commit['statusCheckRollup']
            contexts = rollup['contexts']
            identity = (pull['baseRefName'], rollup['state'], contexts['totalCount'])
            if index == 0:
                result['base_ref'], result['state'], result['totalCount'] = identity
            elif identity != (result['base_ref'], result['state'], result['totalCount']):
                result['error'] = 'rollup changed during pagination'
                return result
            if (contexts['pageInfo']['hasNextPage'] is not (index + 1 < len(pages))
                    or not isinstance(contexts['nodes'], list)):
                return result
            nodes.extend(contexts['nodes'])
    except (KeyError, IndexError, TypeError, AttributeError):
        return result
    if len(nodes) != result['totalCount']:
        return result
    return {**result, 'contexts': nodes, 'error': None}


def too_large(exc):
    err = exc.stderr or b''
    text = err.decode('utf-8', 'replace') if isinstance(err, bytes) else str(err)
    return '406' in text or 'too_large' in text or 'too large' in text.lower()


def local_patch(checkout, data):
    """Full PR diff from a local clone, for diffs the GitHub API refuses (HTTP 406)."""
    head, base = data['head']['sha'], data['base']['sha']
    git = ['git', '-C', str(checkout)]
    for ref in (head, base):
        if subprocess.run([*git, 'cat-file', '-e', ref + '^{commit}'], capture_output=True).returncode:
            subprocess.check_output([*git, 'fetch', '--quiet', 'origin', ref], stderr=subprocess.PIPE)
    return subprocess.check_output([*git, 'diff', '--no-color', '--no-ext-diff', f'{base}...{head}'])


def pr_patch(repo, number, data, checkout):
    try:
        return gh('api', f'repos/{repo}/pulls/{number}', '-H', 'Accept: application/vnd.github.diff'), 'api'
    except subprocess.CalledProcessError as exc:
        if not too_large(exc):
            raise
    if checkout is None:
        raise ValueError('PR diff too large for the API (HTTP 406); retry with --checkout <local clone>')
    return local_patch(checkout, data), 'local'


def denial(exc):
    err = exc.stderr or b''
    text = err.decode('utf-8', 'replace') if isinstance(err, bytes) else str(err)
    blob = f'{exc.returncode} {text}'
    if '403' in blob or 'forbidden' in blob.lower():
        return '403'
    return f'exit {exc.returncode}'


def try_json(*args):
    try:
        return json.loads(gh(*args)), None
    except subprocess.CalledProcessError as exc:
        return None, denial(exc)
    except ValueError:
        return None, 'unreadable'


def graphql_denied(payload):
    messages = []
    for item in payload.get('errors') or []:
        messages.append(item if isinstance(item, str) else str(item.get('message') or item))
    blob = ' '.join(messages)
    return '403' if '403' in blob or 'forbidden' in blob.lower() else 'unreadable'


def collect_actions(repo, head):
    payload, err = try_json(
        'run', 'list', '-R', repo, '--commit', head, '--limit', '100',
        '--json', ','.join(RUN_FIELDS))
    if err or not isinstance(payload, list):
        return {'head': head, 'runs': [], 'error': err or 'unreadable'}
    runs = []
    for run in payload:
        if not isinstance(run, dict) or not isinstance(run.get('databaseId'), int):
            return {'head': head, 'runs': [], 'error': 'unreadable'}
        item = {key: run.get(key) for key in RUN_FIELDS}
        rid = str(run['databaseId'])
        viewed, jerr = try_json('run', 'view', rid, '-R', repo, '--json', 'jobs')
        jobs = viewed.get('jobs') if isinstance(viewed, dict) else viewed
        if jerr or not isinstance(jobs, list):
            item['jobs'] = None
            item['jobs_error'] = jerr or 'unreadable'
        else:
            item['jobs'] = jobs
        if str(run.get('conclusion') or '').lower() in FAILED_RUN:
            try:
                log = gh('run', 'view', rid, '-R', repo, '--log-failed')
                item['log_failed_tail'] = '\n'.join(log.decode('utf-8', 'replace').splitlines()[-200:])
            except subprocess.CalledProcessError as exc:
                item['log_failed_error'] = denial(exc)
        runs.append(item)
    return {'head': head, 'runs': runs, 'error': None}


def collect_rollup(repo, number, head):
    owner, name = repo.split('/')
    pages, err = try_json(
        'api', 'graphql', '--paginate', '--slurp', '-f', f'owner={owner}', '-f', f'name={name}',
        '-F', f'number={number}', '-f', 'query=' + ROLLUP)
    result = {'repo': repo, 'pr': number, 'head': head, 'state': None, 'error': err or 'unreadable'}
    if err or not isinstance(pages, list) or not pages:
        return result
    nodes = []
    try:
        for index, page in enumerate(pages):
            if page.get('errors'):
                result['error'] = graphql_denied(page)
                return result
            pull = page['data']['repository']['pullRequest']
            commit = pull['commits']['nodes'][0]['commit']
            if pull['number'] != number or pull['headRefOid'] != head or commit['oid'] != head:
                result['error'] = 'PR or head mismatch'
                return result
            rollup = commit['statusCheckRollup']
            contexts = rollup['contexts']
            identity = (pull['baseRefName'], rollup['state'], contexts['totalCount'])
            if index == 0:
                result['base_ref'], result['state'], result['totalCount'] = identity
            elif identity != (result['base_ref'], result['state'], result['totalCount']):
                result['error'] = 'rollup changed during pagination'
                return result
            if (contexts['pageInfo']['hasNextPage'] is not (index + 1 < len(pages))
                    or not isinstance(contexts['nodes'], list)):
                return result
            nodes.extend(contexts['nodes'])
    except (KeyError, IndexError, TypeError, AttributeError):
        return result
    if len(nodes) != result['totalCount']:
        return result
    return {**result, 'contexts': nodes, 'error': None}


def pr(repo, number):
    return json.loads(gh('api', f'repos/{repo}/pulls/{number}'))


def revision(data):
    return {'head': data['head']['sha'], 'base': data['base']['sha'],
            'base_ref': data['base']['ref'], 'title': data['title'], 'body': data.get('body'),
            'draft': data.get('draft') is True}


def collect(repo, number, directory, checkout=None, *, publication=False, admission_only=False,
            force=False, draft=False):
    directory.mkdir(parents=True, exist_ok=True)
    marker = directory / 'snapshot.json'
    ci_marker = directory / 'pre-review-ci.json'
    marker.unlink(missing_ok=True)
    ci_marker.unlink(missing_ok=True)
    before = pr(repo, number)
    head = before['head']['sha']
    snapshot = {'repo': repo, 'pr': number, **revision(before)}
    if not publication:
        if snapshot['draft'] and not draft:
            return {**snapshot, 'defer_reason': 'draft'}
        if before.get('mergeable_state') in ('dirty', 'conflicting'):
            return {**snapshot, 'defer_reason': 'conflict'}
        rollup = collect_rollup(repo, number, head)
        gate = runpy.run_path(str(Path(__file__).with_name('gate.py')))
        required = gate['required_ci'](gate['verified_contexts'](rollup, snapshot, head))
        if required and (required[0] == 'pending' or not force):
            if revision(pr(repo, number)) != revision(before):
                raise ValueError('PR changed during CI preflight; retry collection')
            ci_marker.write_text(json.dumps({'snapshot': snapshot, 'rollup': rollup}))
            overall, reasons = required
            return {**snapshot, 'ci_overall': overall, 'reasons': reasons}
        if admission_only:
            if revision(pr(repo, number)) != revision(before):
                raise ValueError('PR changed during CI preflight; retry collection')
            return {**snapshot, 'admitted': True}
    prefix = f'repos/{repo}'
    routes = {
        'reviews.json': f'{prefix}/pulls/{number}/reviews?per_page=100',
        'comments.json': f'{prefix}/issues/{number}/comments?per_page=100',
        'inline.json': f'{prefix}/pulls/{number}/comments?per_page=100',
        'timeline.json': f'{prefix}/issues/{number}/timeline?per_page=100',
        'files.json': f'{prefix}/pulls/{number}/files?per_page=100',
    }
    commands = {name: ('api', route, '--paginate', '--slurp') for name, route in routes.items()}
    owner, name = repo.split('/')
    commands['threads.json'] = ('api', 'graphql', '--paginate', '--slurp', '-f', f'owner={owner}',
                               '-f', f'name={name}', '-F', f'number={number}', '-f', 'query=' + THREADS)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        values = dict(zip(commands, pool.map(lambda argv: gh(*argv), commands.values())))
    values['PR_PATCH.diff'], diff_source = pr_patch(repo, number, before, checkout)
    statuses, _ = try_json('api', f'{prefix}/commits/{head}/statuses?per_page=100', '--paginate', '--slurp')
    # A token without commit-status read must not abort the snapshot; Actions and rollup carry CI.
    values['statuses.json'] = json.dumps(statuses if isinstance(statuses, list) and statuses else [[]]).encode()
    actions = collect_actions(repo, head)
    if publication:
        rollup = collect_rollup(repo, number, head)
    for name, content in values.items():
        if name.endswith('.json'):
            value = json.loads(content)
            if not isinstance(value, list) or not value:
                raise ValueError('incomplete response: ' + name)
            if name == 'threads.json':
                for page in value:
                    if page.get('errors') or not ((page.get('data') or {}).get('repository') or {}).get('pullRequest'):
                        raise ValueError('unknown review threads')
    actions = collect_actions(repo, head)
    rollup = collect_rollup(repo, number, head)
    after = pr(repo, number)
    if revision(before) != revision(after):
        raise ValueError('PR changed during snapshot; retry collection')
    file_pages = json.loads(values['files.json'])
    files = [item for page in file_pages for item in page]
    if len(files) != after.get('changed_files', len(files)):
        raise ValueError('incomplete full PR file list')
    paths = set()
    for item in files:
        paths.add(item['filename'])
        if item.get('previous_filename'):
            paths.add(item['previous_filename'])
    classify = runpy.run_path(str(Path(__file__).with_name('classify-risk.py')))['classify']
    risk = classify(sorted(paths), values['PR_PATCH.diff'].decode('utf-8', errors='replace'),
                    changed_files=len(files),
                    churn=sum((item.get('additions') or 0) + (item.get('deletions') or 0) for item in files))
    # Commit a complete batch only. The marker is written last.
    for name, content in values.items():
        (directory / name).write_bytes(content)
    (directory / 'actions.json').write_text(json.dumps(actions))
    (directory / 'rollup.json').write_text(json.dumps(rollup))
    (directory / 'PR_FILES.txt').write_text('\n'.join(sorted(paths)) + '\n')
    (directory / 'actions.json').write_text(json.dumps(actions))
    (directory / 'rollup.json').write_text(json.dumps(rollup))
    (directory / 'pr.json').write_text(json.dumps(after))
    snapshot.update(diff_source=diff_source, risk=risk)
    marker.write_text(json.dumps(snapshot))
    return snapshot


def policy_hash():
    root = Path(__file__).resolve().parents[2]
    paths = []
    for name in ('bulma-code-review', 'bulma-host', 'bulma-bus'):
        paths.extend(p for p in (root / name).rglob('*') if p.suffix in ('.md', '.py'))
    return sha(b''.join(str(p.relative_to(root)).encode() + b'\0' + p.read_bytes() for p in sorted(paths)))


def key(directory, context):
    snapshot = json.loads((directory / 'snapshot.json').read_text())
    return {'snapshot': snapshot, 'context': sha(context.read_bytes()), 'policy': policy_hash()}


def seal(directory, context):
    analysis = json.loads((directory / 'analysis.json').read_text())
    if analysis.get('pass') not in ('deep', 'light') or analysis.get('critic') not in ('ran', 'skip'):
        raise ValueError('only completed review and critic analysis can be retained')
    coverage = json.loads((directory / 'coverage.json').read_text())
    if not isinstance(coverage, list):
        raise ValueError('coverage must contain per-file evidence')
    hashes = {name: sha((directory / name).read_bytes()) for name in ARTIFACTS}
    result = {'key': key(directory, context), 'artifacts': hashes}
    (directory / 'analysis-cache.json').write_text(json.dumps(result))
    return {'retained': True}


def valid(directory, context):
    try:
        cache = json.loads((directory / 'analysis-cache.json').read_text())
        return (cache['key'] == key(directory, context)
                and set(cache['artifacts']) == set(ARTIFACTS)
                and all(sha((directory / n).read_bytes()) == h for n, h in cache['artifacts'].items()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('collect', 'seal', 'check'))
    parser.add_argument('--dir', type=Path, required=True)
    parser.add_argument('--repo')
    parser.add_argument('--pr', type=int)
    parser.add_argument('--context', type=Path)
    parser.add_argument('--checkout', type=Path,
                        help='local clone used for the full diff when the API refuses it (HTTP 406)')
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument('--publication', action='store_true', help='refresh a completed review before publication')
    phase.add_argument('--admission-only', action='store_true', help='decide review intake without collecting the patch')
    parser.add_argument('--force', action='store_true', help='collect the diff despite a required CI failure')
    parser.add_argument('--draft', action='store_true', help='admit draft diff inspection subject to normal CI gates')
    args = parser.parse_args()
    try:
        if args.action == 'collect':
            if not args.repo or not args.pr:
                raise ValueError('collect requires --repo and --pr')
            result = collect(args.repo, args.pr, args.dir, args.checkout,
                             publication=args.publication, admission_only=args.admission_only,
                             force=args.force, draft=args.draft)
        elif args.context is None:
            raise ValueError('seal/check requires freshly built --context')
        elif args.action == 'seal':
            result = seal(args.dir, args.context)
        else:
            ok = valid(args.dir, args.context)
            print(json.dumps({'reusable_analysis': ok, 'approval_authorized': False}))
            return 0 if ok else 1
        if args.action == 'collect':
            result = {name: result[name] for name in
                      ('repo', 'pr', 'head', 'base', 'base_ref', 'draft', 'diff_source',
                       'admitted', 'defer_reason', 'ci_overall', 'reasons') if name in result}
        print(json.dumps(result))
        return 0
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode('utf-8', 'replace') if isinstance(exc.stderr, bytes) else str(exc.stderr or '')
        parser.exit(2, f'{exc}\n{err}')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, str(exc) + '\n')


if __name__ == '__main__':
    raise SystemExit(main())
