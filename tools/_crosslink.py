#!/usr/bin/env python3
"""SPINE crosslink — generate semantic links between nodes.

Rules: a link is created inside the same constellation OR on overlap of
>=2 anchors. Per-node link limit is controlled by --max (default 1).

Links are written into the YAML frontmatter `semantic_links:` list so that
_wander.py and any v2.1-compliant reader can see them.

Usage:
  python tools/_crosslink.py --folder nodes           # dry run
  python tools/_crosslink.py --folder nodes --apply    # apply
"""

import argparse
import os
import re
import sys
from collections import defaultdict

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io

MIN_ANCHOR_OVERLAP = 2
FAN_OUT_CAP = 20     # max nodes per anchor before it stops crosslinking
CONST_WEIGHT = 1000  # same-constellation pairs rank above any anchor overlap


def read_node(path):
    d = _node_io.read_node(path)
    if d is None:
        return None
    return {
        'path': path,
        'id': d['id'],
        'constellation': d['constellation'],
        'anchors': d['search_anchors'],
        'existing_links': set(d['semantic_links']),
    }


def load_all(folders):
    nodes = {}
    for folder in folders:
        if not os.path.exists(folder):
            continue
        for path in _node_io.iter_md_files(folder):
            data = read_node(path)
            if data and data['id']:
                nodes[data['id']] = data
    return nodes


def find_pairs(nodes):
    """Return [(a, b, reason)] sorted by link strength (const > anchor overlap).

    Anchor Fan-Out Cap: anchors shared by > FAN_OUT_CAP nodes stop producing
    links (they are hubs, e.g. ``api``, and would explode the graph).
    """
    fanout = defaultdict(set)
    for nid, nd in nodes.items():
        for a in nd['anchors']:
            fanout[a].add(nid)
    usable = {a for a, ns in fanout.items() if len(ns) <= FAN_OUT_CAP}

    raw = []  # (strength, a, b, reason)
    seen = set()

    const_groups = defaultdict(list)
    for nid, nd in nodes.items():
        if nd['constellation']:
            const_groups[nd['constellation']].append(nid)
    for const, members in const_groups.items():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                key = tuple(sorted([members[i], members[j]]))
                if key in seen:
                    continue
                seen.add(key)
                raw.append((CONST_WEIGHT, members[i], members[j], f'const:{const}'))

    ids = list(nodes.keys())
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            key = tuple(sorted([ids[i], ids[j]]))
            if key in seen:
                continue
            overlap = (set(nodes[ids[i]]['anchors']) &
                       set(nodes[ids[j]]['anchors'])) & usable
            if len(overlap) >= MIN_ANCHOR_OVERLAP:
                seen.add(key)
                raw.append((len(overlap), ids[i], ids[j],
                            f'anchors:{",".join(sorted(overlap)[:3])}'))

    raw.sort(key=lambda p: (-p[0], p[1], p[2]))
    return [(a, b, reason) for _s, a, b, reason in raw]


def apply_link(nid, target, reason, nodes, max_links):
    nd = nodes.get(nid)
    if not nd:
        return False
    if target in nd['existing_links']:
        return False
    if len(nd['existing_links']) >= max_links:
        return False
    if _node_io.add_semantic_link(nd['path'], target, reason):
        # Keep the in-memory set in sync with the file, otherwise a node hit
        # by several pairs in one run would never see its own new links and
        # the max_links cap inside apply_link would be silently bypassed.
        nd['existing_links'].add(target)
        return True
    return False


def main():
    p = argparse.ArgumentParser(description='Generate semantic links between SPINE nodes.')
    p.add_argument('--folder', action='append', default=None,
                   help='folder with nodes (repeatable)')
    p.add_argument('--apply', action='store_true', help='write links to files')
    p.add_argument('--max', type=int, default=3, help='max links per node')
    args = p.parse_args()

    if args.folder:
        folders = args.folder
    else:
        folders = [os.path.join(_node_io.require_spine_root(), 'nodes')]

    nodes = load_all(folders)
    pairs = find_pairs(nodes)

    node_link_count = defaultdict(int)
    for nid in nodes:
        node_link_count[nid] = len(nodes[nid]['existing_links'])

    filtered = []
    for a, b, reason in pairs:
        if node_link_count[a] < args.max and node_link_count[b] < args.max:
            filtered.append((a, b, reason))
            node_link_count[a] += 1
            node_link_count[b] += 1

    print(f'CROSSLINK | nodes: {len(nodes)} | candidates: {len(pairs)} | filtered: {len(filtered)}')
    print(f'rules: max {args.max} links/node, min {MIN_ANCHOR_OVERLAP} anchor overlap\n')

    if args.apply:
        applied = 0
        for a, b, reason in filtered:
            r1 = apply_link(a, b, reason, nodes, args.max)
            r2 = apply_link(b, a, reason, nodes, args.max)
            if r1 or r2:
                applied += 1
                print(f'  {a} <-> {b}  [{reason}]')
        print(f'\napplied: {applied} links')
    else:
        print('DRY RUN (use --apply). Samples:')
        for a, b, reason in filtered[:20]:
            print(f'  {a} <-> {b}  [{reason}]')
        if len(filtered) > 20:
            print(f'  ... and {len(filtered) - 20} more')


if __name__ == '__main__':
    main()
