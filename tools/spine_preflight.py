#!/usr/bin/env python3
"""SPINE preflight — proactive context radar.

Given a set of changed files (from ``git diff`` or explicit ``--files``), find
all CODE_MEMORY nodes (ADR / post-mortem / gotcha) linked to those files via
``code_refs`` in reverse_index.json. This is the "show me what I might break
before I break it" tool: it returns the impulse of every architectural
decision, past incident or gotcha touching the files you are about to change.

Usage:
  python tools/spine_preflight.py --repo /path/to/repo
  python tools/spine_preflight.py --files src/auth/jwt.py migrations/0042.sql
"""

import argparse
import json
import os
import subprocess
import sys

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    from spine_memory._node_io import read_node, find_spine_root, paths_match, iter_md_files
except ImportError:
    from _node_io import read_node, find_spine_root, paths_match, iter_md_files

BASE = os.path.dirname(os.path.abspath(__file__))


def load_code_index(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return data.get('code_index', {})


def load_node_impulses(nodes_dir, gotcha_only=False, no_gotcha=False):
    idx = {}
    if not os.path.isdir(nodes_dir):
        return idx
    for path in iter_md_files(nodes_dir):
        d = read_node(path)
        if not d:
            continue
        if no_gotcha and d['kind'] in ('gotcha', 'dead_end'):
            continue
        if gotcha_only and (d['kind'] != 'gotcha' or d['status'] != 'active'):
            continue
        idx[d['id']] = d['impulse'] or d['summary'] or ''
    return idx


def match_files(code_index, files):
    """Return {filepath: [node_ids]} for nodes whose code_refs match files."""
    out = {}
    for fp in files:
        hits = set()
        for ref_path, nids in code_index.items():
            if paths_match(fp, ref_path):
                hits.update(nids)
        if hits:
            out[fp] = sorted(hits)
    return out


def filter_gotcha(matched, impulses):
    """Drop matched ids with no impulse (non-gotcha in --gotcha-only mode)."""
    out = {}
    for fp, nids in matched.items():
        keep = [n for n in nids if n in impulses]
        if keep:
            out[fp] = keep
    return out


def main():
    p = argparse.ArgumentParser(description='SPINE preflight: memory for changed files')
    p.add_argument('--repo', default=None, help='git repo to diff')
    p.add_argument('--files', nargs='*', default=None, help='explicit file list')
    p.add_argument('--index', default=None,
                   help='reverse_index.json (default: <repo>/.spine or root)')
    p.add_argument('--nodes', default=None,
                   help='nodes dir (default: <repo>/.spine/nodes or root)')
    p.add_argument('--gotcha-only', action='store_true',
                   help='only report active gotcha nodes (kind: gotcha, status: active)')
    p.add_argument('--no-gotcha', action='store_true',
                   help='exclude gotcha/dead_end nodes (when paired with gotcha_guard)')
    p.add_argument('--quiet', action='store_true',
                   help='one line per hit; stay silent when nothing matches (for write-hooks)')
    args = p.parse_args()

    # Resolve index/nodes: prefer <repo>/.spine when --repo is given.
    if args.repo:
        repo_spine = os.path.join(args.repo, '.spine')
        if os.path.isdir(repo_spine):
            args.index = args.index or os.path.join(repo_spine, 'reverse_index.json')
            args.nodes = args.nodes or os.path.join(repo_spine, 'nodes')
    if not args.index or not args.nodes:
        root = find_spine_root()
        args.index = args.index or (os.path.join(root, 'reverse_index.json') if root else None)
        args.nodes = args.nodes or (os.path.join(root, 'nodes') if root else None)

    files = list(args.files) if args.files else []
    if args.repo:
        r = subprocess.run(['git', '-C', args.repo, 'diff', '--name-only'],
                           capture_output=True, text=True)
        if r.returncode == 0:
            files = [l for l in r.stdout.splitlines() if l.strip()]
        else:
            print('git diff failed:', r.stderr.strip(), file=sys.stderr)

    if not files:
        print('no changed files')
        return

    if not args.index or not os.path.exists(args.index):
        print('index not found:', args.index)
        return

    code_index = load_code_index(args.index)
    matched = match_files(code_index, files)
    impulses = load_node_impulses(args.nodes, gotcha_only=args.gotcha_only,
                                  no_gotcha=args.no_gotcha)

    # In --gotcha-only the impulse map only holds active gotchas; in --no-gotcha
    # it holds everything EXCEPT gotcha/dead_end. Either way, a matched node
    # outside the map would print a bare '—' and break the --quiet write-hook.
    # Drop matched ids that have no impulse so the mode stays truly silent.
    if args.gotcha_only or args.no_gotcha:
        matched = filter_gotcha(matched, impulses)

    if not matched:
        if not args.quiet:
            print('no SPINE memory for changed files')
        return

    for fp, nids in matched.items():
        for nid in nids:
            imp = (impulses.get(nid, '') or '').replace('\n', ' ')[:120]
            if args.quiet:
                print('%s: %s' % (nid, imp or '—'))
            else:
                print('## %s' % fp)
                print('- %s: %s' % (nid, imp or '—'))


if __name__ == '__main__':
    main()
