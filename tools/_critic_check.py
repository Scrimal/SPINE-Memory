#!/usr/bin/env python3
"""SPINE critic — deterministic node audit (pure Python, cross-platform).

Replaces ``_critic_check.sh`` so the main validator runs on stdlib Python
(works on a clean Windows box without Git Bash) and can emit machine-readable
JSON for CI / night_daemon.

Checks per node:
  1. IMPULSE     — max 2 non-empty lines
  2. SUMMARY     — max 7 sentences (``_node_io.sentence_counter``, decimal-dot safe)
  3. SOURCE_BASE — >= 70% of the raw chunk by bytes (when the raw file exists)
  4. ANCHORS     — format + canon + fuzzy-duplicates (via ``_check_anchors``)
  5. VECTORS     — every entry carries a ``# comment``
  6. YAML        — no bare ``[[...]]`` anchors in ``search_anchors``

Usage (positional args mirror the legacy shell wrapper):
  python tools/_critic_check.py [nodes_dir] [raw_dir] [anchor_dump] [--json]

Exit: 0 = all PASS, 1 = at least one FAIL.
"""

import argparse
import json
import os
import re
import sys

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io

try:
    from spine_memory import _check_anchors
except ImportError:
    import _check_anchors

IMPULSE_LIMIT = 2
SUMMARY_LIMIT = 5          # methodology says 5; the critic enforces it
SOURCE_MIN_PCT = 70


def _has_secret(text):
    # One canonical list in _node_io (feedback #10), not a local copy.
    return any(rx.search(text) for rx in _node_io.SECRET_PATTERNS) if text else False


def _impulse_lines(impulse):
    return len([l for l in impulse.split('\n') if l.strip()])


def _raw_path(d, raw_dir):
    """Match ``raw/U*.md`` only when ``chronology.roots`` points to it.

    Otherwise CODE_MEMORY nodes like ``ADR_001`` would falsely match
    ``raw/U001.md`` just because their id ends in the same digits.
    """
    chrono = d.get('chronology') or {}
    roots = chrono.get('roots', '') if isinstance(chrono, dict) else ''
    m = re.search(r'\[\[(U\d+)\]\]', str(roots))
    if not m:
        return None
    p = os.path.join(raw_dir, m.group(1) + '.md')
    return p if os.path.exists(p) else None


def _vectors_without_comment(content):
    """Count vectors without a trailing ``# comment`` in the raw YAML block.

    Parsed vectors lose the ``#`` (``_strip_comment`` removes it), so this
    checks the raw ``vectors:`` block like the legacy shell critic did.
    """
    m = re.search(r'^vectors:\s*\n((?:\s+-\s.*\n?)*)', content, re.MULTILINE)
    if not m:
        return 0
    block = m.group(1)
    if '::' not in block:
        return 0
    return sum(1 for line in block.split('\n')
               if re.match(r'^\s*-\s+', line) and '::' in line and '#' not in line)


def check_node(path, raw_dir, canon):
    """Return {'id': ..., 'fails': [str, ...]} for one node file."""
    node_id = os.path.basename(path).replace('.md', '')
    d = _node_io.read_node(path)
    if d is None:
        return {'id': node_id, 'fails': ['YAML(no_frontmatter)'],
                'skipped_retention': True}

    fails = []

    # 1. IMPULSE
    imp = _impulse_lines(d['impulse'])
    if imp > IMPULSE_LIMIT:
        fails.append('IMPULSE(%d)' % imp)

    # 2. SUMMARY — sentence counter, decimal/version dots don't count.
    ssum = _node_io.sentence_counter(d['summary'])
    if ssum > SUMMARY_LIMIT:
        fails.append('SUMMARY(%d)' % ssum)

    # 3. SOURCE_BASE retention (only when the matching raw chunk exists).
    raw_path = _raw_path(d, raw_dir)
    skipped_retention = raw_path is None
    if raw_path:
        raw_size = os.path.getsize(raw_path)
        src_size = len(d['source_base'].encode('utf-8'))
        if raw_size > 0:
            pct = 100.0 * src_size / raw_size
            if pct < SOURCE_MIN_PCT:
                fails.append('SOURCE(%d%%<%d%%)' % (int(pct), SOURCE_MIN_PCT))

    # 4. ANCHORS — format / canon / fuzzy duplicates (new anchors = warn only).
    if not d['search_anchors']:
        fails.append('ANCHORS(0)')
    else:
        fmt = dup = 0
        for a in d['search_anchors']:
            a_clean = str(a).split('#')[0].strip()
            if _check_anchors.check_format(a_clean):
                fmt += 1
                continue
            if a_clean in canon:
                continue
            best, _score = _check_anchors.fuzzy_match(a_clean, canon)
            if best:
                dup += 1
        if fmt or dup:
            fails.append('ANCHORS(fmt:%d dup:%d)' % (fmt, dup))

    # 5. VECTORS — check the raw block (parsed vectors lose the trailing '#')
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
    vbad = _vectors_without_comment(content)
    if vbad:
        fails.append('VECTORS(%d)' % vbad)

    # 7. SECRETS — warning only (scrub before commit, the node itself is fine).
    if _has_secret(content):
        print('WARN  %s : secret pattern found (scrub before commit)' % node_id,
              file=sys.stderr)

    # 6. YAML — bare [[...]] anchors
    for a in d['search_anchors']:
        if re.match(r'^\[\[.*\]\]$', a):
            fails.append('YAML(bare_anchors)')
            break

    return {'id': node_id, 'fails': fails, 'skipped_retention': skipped_retention}


def main():
    p = argparse.ArgumentParser(description='SPINE critic — deterministic node audit')
    p.add_argument('nodes_dir', nargs='?', default='nodes')
    p.add_argument('raw_dir', nargs='?', default='raw')
    p.add_argument('anchor_dump', nargs='?', default=None,
                   help='path to anchor_dump.json (default: <root>/anchors/anchor_dump.json)')
    p.add_argument('--json', action='store_true',
                   help='emit a machine-readable JSON summary')
    args = p.parse_args()

    dump = args.anchor_dump or os.path.join(
        _node_io.find_spine_root(), 'anchors', 'anchor_dump.json')
    canon = _check_anchors.load_anchor_dump(dump) if os.path.exists(dump) else set()

    results = []
    if not os.path.isdir(args.nodes_dir):
        print('ERROR: nodes dir not found: %s' % args.nodes_dir, file=sys.stderr)
        sys.exit(1)
    # Recursive walk — the index builder and quality audit are recursive
    # (methodology §4.3); a flat os.listdir here silently skipped nodes in
    # subfolders, so the critic said PASS over graphs it never inspected.
    for path in _node_io.iter_md_files(args.nodes_dir):
        results.append(check_node(path, args.raw_dir, canon))

    passed = [r for r in results if not r['fails']]
    failed = [r for r in results if r['fails']]

    if args.json:
        json.dump({
            'total': len(results),
            'passed': len(passed),
            'failed': len(failed),
            'skipped_retention': sum(1 for r in results if r.get('skipped_retention')),
            'failures': [{'id': r['id'], 'fails': r['fails']} for r in failed],
        }, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write('\n')
    else:
        for r in results:
            if r['fails']:
                print('FAIL  %s : %s' % (r['id'], ' '.join(r['fails'])))
            elif r.get('skipped_retention'):
                print('PASS  %s  [source retention: skipped (no raw ref)]' % r['id'])
            else:
                print('PASS  %s' % r['id'])
        print()
        print('=== TOTAL: %d PASSED / %d FAILED ===' % (len(passed), len(failed)))

    sys.exit(0 if not failed else 1)


if __name__ == '__main__':
    main()
