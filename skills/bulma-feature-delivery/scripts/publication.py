#!/usr/bin/env python3
"""Validate final delivery evidence and push only the checked commit."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS.parents[1] / 'bulma-bus/scripts'))
import runtime

SOURCE_KEYS = ('repo', 'head', 'diff', 'untracked', 'submodules')
SHA = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')
EVIDENCE_ERRORS = (OSError, ValueError, TypeError, KeyError)


class Revalidate(ValueError):
    def __init__(self, node, reason):
        super().__init__(reason)
        self.node = node


def git(repo, *argv, env=None):
    return subprocess.check_output(['git', '-C', str(repo), *argv], env=env, text=True).strip()


def ancestor(repo, base, head):
    result = subprocess.run(['git', '-C', str(repo), 'merge-base', '--is-ancestor', base, head])
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def source(repo):
    state = runtime.identity(repo, [], '')
    return {key: state[key] for key in SOURCE_KEYS}


def worktree_tree(repo):
    index = Path(git(repo, 'rev-parse', '--path-format=absolute', '--git-path', 'index'))
    with TemporaryDirectory() as directory:
        temporary = Path(directory) / 'index'
        env = {**os.environ, 'GIT_INDEX_FILE': str(temporary)}
        if index.is_file():
            shutil.copyfile(index, temporary)
        else:
            git(repo, 'read-tree', 'HEAD', env=env)
        git(repo, 'add', '-A', '--', '.', env=env)
        return git(repo, 'write-tree', env=env)


def candidate(args, tree, base):
    return {'repo': str(args.repo), 'head_ref': args.head, 'base_ref': args.base,
            'base': base, 'tree': tree, 'stack_start': args.stack_start,
            'stack_final': args.stack_final}


def check_history(args, base, head):
    if not ancestor(args.repo, base, head):
        raise Revalidate('review', 'Integrate the current destination before revalidating.')
    if args.stack_start and not ancestor(args.repo, args.stack_start, head):
        raise ValueError('Stack head does not descend from the assigned start.')


def snapshot(args):
    base = args.base_sha
    if not SHA.fullmatch(base):
        raise ValueError('Use the resolved destination commit for --base-sha.')
    state = source(args.repo)
    check_history(args, base, state['head'])
    status = git(args.repo, 'status', '--porcelain=v2', '--ignore-submodules=none')
    if (any(line.startswith(('-', 'U')) for line in state['submodules'].splitlines())
            or re.search(r'^[12u] .. S.(?:M.|.U) ', status, re.M)):
        raise ValueError('Initialize submodules and verify they are clean before capturing evidence.')
    tree = worktree_tree(args.repo)
    if source(args.repo) != state:
        raise Revalidate('review', 'Source changed while capturing the validation inputs.')
    return {'candidate': candidate(args, tree, base), 'source': state, 'started_at': time.time()}


def outside_file(repo, path):
    if not Path(path).is_absolute():
        raise ValueError('Evidence needs an absolute path outside the checkout.')
    return runtime.outside_repo(path, repo)


def builtin_command(args, argv, script, base):
    python = shutil.which(argv[0])
    return (len(argv) >= 6 and python and Path(python).resolve() == Path(sys.executable).resolve()
            and Path(argv[1]).resolve() == SCRIPTS / script
            and argv[2:6] == ['--repo', str(args.repo), '--base', base]
            and not any(option.startswith('--') and any(
                flag.startswith(option.split('=', 1)[0]) for flag in ('--repo', '--base'))
                        for option in argv[6:]))


def check_tester(args, stage):
    if stage['hard_gate'] != 'pass':
        raise ValueError('Tester hard gate has no passing result.')
    commands, receipts = stage['required'], stage['receipts']
    if (not isinstance(commands, dict) or not isinstance(receipts, dict)
            or commands.keys() != receipts.keys() or not {'floor', 'scoped'} <= commands.keys()):
        raise ValueError('Required tester commands and receipts are incomplete.')
    snapshot = stage['snapshot']
    base = snapshot['candidate']['base'] if args.stack_final else args.stack_start
    base = base or snapshot['candidate']['base']
    finished = snapshot['started_at']
    for name, argv in commands.items():
        if not isinstance(argv, list) or not argv or not all(isinstance(arg, str) and arg for arg in argv):
            raise ValueError(f'{name}: missing exact command argv.')
        if name in ('floor', 'scoped'):
            script = 'floor-guard.py' if name == 'floor' else 'tester-checks.py'
            if not builtin_command(args, argv, script, base):
                raise ValueError(f'{name}: command must use the assigned checkout and base.')
        path = outside_file(args.repo, receipts[name])
        record = json.loads(path.read_text())
        identity = record['identity']
        if (not isinstance(identity, dict) or type(record['version']) is not int
                or record['version'] != 1 or record['stable'] is not True
                or type(record['exit_code']) is not int or record['exit_code'] != 0
                or record['fingerprint'] != runtime.digest(identity) or identity['command'] != argv
                or {key: identity[key] for key in SOURCE_KEYS} != snapshot['source']
                or not snapshot['started_at'] <= record['started_at'] <= record['recorded_at']):
            raise ValueError(f'{name}: receipt must be a passing execution on this tester attempt.')
        log = outside_file(args.repo, record['log'])
        if log != path.parent / 'output.log' or hashlib.sha256(log.read_bytes()).hexdigest() != record['log_sha256']:
            raise ValueError(f'{name}: captured output is missing or changed.')
        finished = max(finished, record['recorded_at'])
    return finished


def verify_proof(args, current):
    try:
        proof = json.loads(outside_file(args.repo, args.proof).read_text())
        if not isinstance(proof, dict) or type(proof.get('version')) is not int or proof['version'] != 1:
            raise ValueError('Publication proof has an unsupported format.')
    except EVIDENCE_ERRORS as exc:
        raise Revalidate('review', str(exc)) from exc

    # A new comparison starts at review even when the resulting Git tree is identical.
    starts = {}
    for node in ('review', 'quality', 'tester', 'evidence'):
        try:
            stage = proof[node]
            snapshot = stage['snapshot']
            starts[node] = snapshot['started_at']
            if not math.isfinite(starts[node]) or set(snapshot['source']) != set(SOURCE_KEYS):
                raise ValueError('Invalid validation snapshot.')
            if snapshot['candidate'] != current:
                raise Revalidate('review' if node == 'quality' else node,
                                 f'{node} belongs to a different candidate or destination.')
            if node == 'review' and (stage['spec_verdict'], stage['quality_verdict']) != ('pass', 'pass'):
                raise ValueError('Both review verdicts must pass.')
            if node == 'quality' and stage['result'] != 'ok':
                raise ValueError('Quality gate has no passing result.')
            if node == 'tester':
                if starts['tester'] < starts['review']:
                    raise ValueError('Tester must validate after final review.')
                tester_finished = check_tester(args, stage)
            if node == 'evidence':
                if starts['evidence'] < tester_finished:
                    raise ValueError('Capture final evidence after tester completes.')
                if stage['result'] not in ('ok', 'skipped') or not isinstance(stage['artifacts'], dict):
                    raise ValueError('Final evidence is incomplete.')
                files = [*stage['artifacts'].items(), (stage['fragment'], stage['fragment_sha256'])]
                for path, digest in files:
                    content = outside_file(args.repo, path).read_bytes()
                    if not content or hashlib.sha256(content).hexdigest() != digest:
                        raise ValueError('Final evidence fragment or artifact is missing or changed.')
        except Revalidate:
            raise
        except EVIDENCE_ERRORS as exc:
            raise Revalidate(node, str(exc)) from exc
    if starts['review'] < starts['quality']:
        raise Revalidate('review', 'Review must cover the latest quality pass.')


def remote_tips(args):
    if len(git(args.repo, 'remote', 'get-url', '--push', '--all', 'origin').splitlines()) != 1:
        raise ValueError('Publication requires one resolved origin push destination.')
    # Read the push endpoint even when origin has a different fetch URL.
    url = git(args.repo, 'remote', 'get-url', '--push', 'origin')
    head, base = (f'refs/heads/{name}' for name in (args.head, args.base))
    try:
        rows = git(args.repo, 'ls-remote', '--refs', '--', url, head, base)
    except subprocess.CalledProcessError as exc:
        raise ValueError('Could not verify publication refs at origin.') from exc
    refs = dict(reversed(row.split('\t')) for row in rows.splitlines())
    if base not in refs:
        raise ValueError('Publication destination does not exist at origin.')
    return refs.get(head, ''), refs[base]


def publish(args):
    target = f'refs/heads/{args.head}'
    head = git(args.repo, 'rev-parse', 'HEAD')
    if git(args.repo, 'status', '--porcelain', '--ignore-submodules=none'):
        raise Revalidate('review', 'Commit the complete validated candidate before publishing.')
    tree = git(args.repo, 'rev-parse', f'{head}^{{tree}}')
    _, base = remote_tips(args)
    if args.expected_base and base != args.expected_base:
        raise ValueError('Assigned stack destination drifted. Reconcile before publishing.')
    verify_proof(args, candidate(args, tree, base))
    check_history(args, base, head)

    tip, live_base = remote_tips(args)
    if live_base != base:
        raise Revalidate('review', 'Destination advanced during publication verification.')
    if args.action == 'check' and tip != head:
        raise ValueError('Published head does not match the verified candidate.')
    if args.action == 'push' and tip != head:
        if args.expected_head is not None and tip != args.expected_head:
            raise ValueError('Remote task head drifted. Reconcile before publishing.')
        options = ([f'--force-with-lease={target}:{tip}'] if args.rebased else [])
        git(args.repo, 'push', '--no-follow-tags', *options, 'origin', f'{head}:{target}')
    return {'status': 'current', 'head': head, 'base': base}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('snapshot', 'push', 'check'):
        command = sub.add_parser(action)
        command.add_argument('--repo', type=Path, required=True)
        command.add_argument('--head', required=True)
        command.add_argument('--base', required=True)
        command.add_argument('--stack-start')
        command.add_argument('--stack-final', action='store_true')
        if action == 'snapshot':
            command.add_argument('--base-sha', required=True)
        else:
            command.add_argument('--proof', type=Path, required=True)
            command.add_argument('--expected-base', help='required destination tip from stack reconciliation')
        if action == 'push':
            command.add_argument('--expected-head', help='required for a stack or rebased push; empty for a new ref')
            command.add_argument('--rebased', action='store_true', help='rebase rewrote the task branch')
    args = parser.parse_args()
    try:
        args.repo = Path(git(args.repo, 'rev-parse', '--show-toplevel')).resolve()
        for name in (args.head, args.base):
            git(args.repo, 'check-ref-format', f'refs/heads/{name}')
        if (args.head in ('main', 'master') or args.head == args.base
                or git(args.repo, 'symbolic-ref', '--quiet', 'HEAD') != f'refs/heads/{args.head}'):
            raise ValueError('Use the assigned task branch, separate from the destination.')
        if args.stack_final and not args.stack_start:
            raise ValueError('A stack umbrella needs its assigned start.')
        if args.stack_start and not SHA.fullmatch(args.stack_start):
            raise ValueError('Use the resolved stack start commit.')
        if args.action != 'snapshot' and args.stack_start and not args.expected_base:
            raise ValueError('Publication requires the assigned stack destination tip.')
        if args.action == 'push' and ((args.rebased and args.stack_start)
                                     or ((args.rebased or args.stack_start) and args.expected_head is None)):
            raise ValueError('A rebased push needs its original lease. A stack push needs its assigned source without force.')
        result = snapshot(args) if args.action == 'snapshot' else publish(args)
        print(json.dumps(result))
        return 0
    except Revalidate as exc:
        print(json.dumps({'status': 'revalidate', 'next': exc.node, 'reason': str(exc)}))
        return 1
    except (*EVIDENCE_ERRORS, subprocess.CalledProcessError) as exc:
        print(json.dumps({'status': 'blocked', 'reason': str(exc)}))
        return 2


if __name__ == '__main__':
    sys.exit(main())
