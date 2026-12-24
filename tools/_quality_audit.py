#!/usr/bin/env python3
"""SPINE quality audit — global audit of nodes, anchors and metrics.

Checks: required fields, section limits, SOURCE/RAW retention ratio,
anchor reuse, possible synonyms (shared root).

Usage:
  python tools/_quality_audit.py --nodes nodes --raw raw
  Output: audit_report.txt
"""

import argparse
import os
import re
import sys
from collections import Counter, defaultdict

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io

MIN_SOURCE_RETENTION = 0.70


def count_lines(text):
    if not text:
        return 0
    return len([l for l in text.split('\n') if l.strip()])


def read_node(path, raw_folder):
    d = _node_io.read_node(path)
    if d is None:
        return {'id': os.path.basename(path).replace('.md', ''),
                'num_id': '', 'domain': '', 'hub': '',
                'issues': ['[NO_YAML]'], 'anchors': [], 'vectors': 0,
                'sem_links': 0, 'impulse': 0, 'summary': 0,
                'cleaned': 0, 'source': 0, 'src_pct': None}

    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()

    nid = d['id']
    num_id = re.search(r'(\d+)$', nid)
    num_id = num_id.group(1) if num_id else ''

    result = {
        'id': nid,
        'num_id': num_id,
        'domain': d['domain'] or '',
        'hub': d['hub'] or '',
        'content': content,
        'issues': [],
        'warnings': [],
        'anchors': d['search_anchors'],
        'vectors': len(d['vectors']),
        'sem_links': len(d['semantic_links']),
    }

    # CODE_MEMORY nodes (kind set) don't require hub/vectors.
    is_code_node = bool(d['kind'])

    if not result['domain']:
        result['issues'].append('[NO_DOMAIN]')
    if not result['hub'] and not is_code_node:
        result['issues'].append('[NO_HUB]')
    if result['vectors'] < 1 and not is_code_node:
        result['issues'].append('[NO_VEC]')
    if result['sem_links'] < 1:
        result['issues'].append('[NO_SEM]')
    if not d['chronology'] and not is_code_node:
        result['issues'].append('[NO_CHRONO]')
    if not content.strip().endswith('---'):
        result['issues'].append('[NO_CLOSE]')

    imp_lines = count_lines(d['impulse'])
    result['impulse'] = imp_lines
    if imp_lines > 2:
        result['issues'].append('IMPULSE:%d' % imp_lines)

    sum_sent = _node_io.sentence_counter(d['summary'])
    sum_lines = count_lines(d['summary'])
    result['summary'] = sum_sent
    # Methodology says <=5. The critic enforces 5; the audit must agree
    # (feedback #2: the 7-token legacy allowance died with the sentence-counter
    # fix that now counts list items).
    if sum_sent > 5:
        result['issues'].append('SUMMARY:%d' % sum_sent)

    cln_lines = count_lines(d['cleaned_data'])
    result['cleaned'] = cln_lines
    # CODE_MEMORY scaffolds start with a one-line 'TODO' CLEANED_DATA; don't
    # flag them for being below the 10-line content threshold.
    if cln_lines < 10 and not is_code_node:
        result['issues'].append('CLEANED:%d' % cln_lines)

    src_lines = count_lines(d['source_base'])
    result['source'] = src_lines

    if sum_lines > 0 and cln_lines > 0 and sum_lines > cln_lines / 2:
        result['issues'].append('S>C_RATIO:%.1f' % (sum_lines / max(cln_lines, 1)))

    if imp_lines > 0 and sum_lines > 0 and imp_lines > sum_lines:
        result['issues'].append('IMP>SUM')

    if not d['impact']:
        result['issues'].append('[NO_IMPACT]')

    after = d['chronology'].get('after', '') if d['chronology'] else ''
    if after and ':' not in after:
        result['issues'].append('[CHRONO_NOTYPED]')

    if len(result['anchors']) < 3:
        result['issues'].append('ANCHORS:%d' % len(result['anchors']))
    if len(result['anchors']) > 5:
        result['issues'].append('ANCHORS:%d' % len(result['anchors']))

    # SOURCE_BASE / raw retention ratio. Only compare against raw/U*.md when
    # chronology.roots actually points at a [[U...]] source; otherwise a
    # CODE_MEMORY node whose id happens to end in digits (ADR_001) would be
    # falsely matched against raw/U001.md.
    roots = d['chronology'].get('roots', '') if d['chronology'] else ''
    has_u_root = bool(re.search(r'\[\[U\d+\]\]', roots))
    if num_id and raw_folder and has_u_root:
        raw_path = os.path.join(raw_folder, 'U' + num_id + '.md')
        if os.path.exists(raw_path):
            raw_size = os.path.getsize(raw_path)
            src_bytes = len(d['source_base'].encode('utf-8'))
            src_pct = src_bytes * 100 / max(raw_size, 1)
            result['src_pct'] = int(src_pct)
            if src_pct < MIN_SOURCE_RETENTION * 100:
                result['issues'].append('SRC_RAW:%d%%' % int(src_pct))
        else:
            result['src_pct'] = None
    else:
        result['src_pct'] = None

    return result


def main():
    parser = argparse.ArgumentParser(description='Global quality audit for SPINE nodes.')
    parser.add_argument('--nodes', default='nodes', help='folder with processed nodes')
    parser.add_argument('--raw', default='raw', help='folder with raw chunks')
    parser.add_argument('--report', default='audit_report.txt', help='output report path')
    args = parser.parse_args()

    if not os.path.exists(args.nodes):
        print('NOT FOUND:', args.nodes, file=sys.stderr)
        sys.exit(1)

    nodes = []
    all_anchors = defaultdict(list)
    seen_ids = {}
    for path in _node_io.iter_md_files(args.nodes):
        data = read_node(path, args.raw)
        nid = data['id']
        if nid in seen_ids:
            print('WARN: duplicate id "%s": %s vs %s'
                  % (nid, seen_ids[nid], path), file=sys.stderr)
        else:
            seen_ids[nid] = path
        nodes.append(data)
        for a in data.get('anchors', []):
            all_anchors[a].append(nid)

    total = len(nodes)
    clean = sum(1 for d in nodes if not d['issues'])

    for d in nodes:
        shared = 0
        for a in d.get('anchors', []):
            if len(all_anchors.get(a, [])) > 1:
                shared += 1
        d['shared_anchors'] = shared

    singletons = sum(1 for a, n in all_anchors.items() if len(n) == 1)
    shared_anchors = sum(1 for a, n in all_anchors.items() if len(n) > 1)
    total_anchors = len(all_anchors)

    roots = defaultdict(list)
    for a in all_anchors:
        roots[a.split('_')[0]].append(a)
    synonyms = {r: al for r, al in roots.items() if len(al) > 1}

    issue_counts = Counter()
    for d in nodes:
        for i in d['issues']:
            base = re.sub(r':\d+\.?\d*', '', i)
            issue_counts[base] += 1

    lines = []
    lines.append('=' * 60)
    lines.append('QUALITY AUDIT')
    lines.append('Nodes folder: ' + args.nodes)
    lines.append('Nodes: %d | Clean: %d | With issues: %d' % (total, clean, total - clean))
    lines.append('=' * 60)

    for d in nodes:
        tag = 'ISS' if d['issues'] else ('WARN' if d.get('warnings') else 'OK')
        extra = ' i:%d s:%d c:%d src:%d s%%:%d a:%d' % (
            d.get('impulse', 0), d.get('summary', 0), d.get('cleaned', 0),
            d.get('source', 0), (d.get('src_pct') or 0), d.get('shared_anchors', 0))
        flags = (', '.join(d['issues'][:5]) if d['issues']
                 else (', '.join(d.get('warnings', [])[:3]) or '-'))
        lines.append('%-4s | %-14s | %-4s | %s%s' % (
            d['id'], d['domain'], tag, flags[:60], extra))

    lines.append('')
    lines.append('=' * 60)
    lines.append('ANCHOR STATS')
    lines.append('=' * 60)
    lines.append('Total anchors:  %d' % total_anchors)
    lines.append('Shared:         %d (%d%%)' % (shared_anchors, shared_anchors * 100 // max(total_anchors, 1)))
    lines.append('Singletons:     %d (%d%%)' % (singletons, singletons * 100 // max(total_anchors, 1)))
    if synonyms:
        lines.append('')
        lines.append('POSSIBLE SYNONYMS (same root):')
        for root, al in sorted(synonyms.items())[:15]:
            lines.append('  %s: %s' % (root, ', '.join(al[:4])))

    lines.append('')
    lines.append('=' * 60)
    lines.append('ISSUE STATS')
    lines.append('=' * 60)
    for issue, count in issue_counts.most_common():
        pct = count * 100 // total
        bar = '*' * min(count // 2, 40)
        lines.append('%-20s %3d (%2d%%) %s' % (issue[:20], count, pct, bar))

    src_pcts = []
    avg_srcpct = 0.0
    if nodes:
        avg_imp = sum(d['impulse'] for d in nodes) / len(nodes)
        avg_sum = sum(d['summary'] for d in nodes) / len(nodes)
        avg_cln = sum(d['cleaned'] for d in nodes) / len(nodes)
        avg_src = sum(d['source'] for d in nodes) / len(nodes)
        src_pcts = [d['src_pct'] for d in nodes if d.get('src_pct') is not None]
        avg_srcpct = sum(src_pcts) / len(src_pcts) if src_pcts else 0.0
        skipped = len(nodes) - len(src_pcts)
        lines.append('')
        lines.append('AVERAGES (%d nodes)' % len(nodes))
        lines.append('IMPULSE: %.1f (lim 2) | SUMMARY: %.1f (lim 5) | CLEANED: %.1f' % (avg_imp, avg_sum, avg_cln))
        lines.append('SOURCE: %.1f lines | SRC/RAW: %.0f%% (min %d%%, %d skipped)' % (
            avg_src, avg_srcpct, int(MIN_SOURCE_RETENTION * 100), skipped))

    report = '\n'.join(lines)
    with open(args.report, 'w', encoding='utf-8') as f:
        f.write(report)
    print(report[:3500])
    print('\nFull report: ' + args.report)

    # Any measured violation must fail the command, not print 'success'
    # (feedback #4: an audit that reports a breach and exits 0 proves nothing).
    if (total - clean) > 0:
        sys.exit(1)
    sys.exit(0)


if __name__ == '__main__':
    main()
