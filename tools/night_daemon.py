#!/usr/bin/env python3
"""SPINE night daemon — nightly consolidation + self-audit (public/demo).

Two loops:
  «You» — hot nodes (strategic_weight with temporal decay) + answer to
          thoughts/inbox.md (anchor match with stopwords).
  «Me»  — self-audit: broken YAML, empty SOURCE_BASE, isolated nodes,
          dead links, missing inlinks, missing anchors, anchor synonyms.
  Optional --autoheal: rebuild reverse_index.json + anchor canon after audit.

Usage:
  python tools/night_daemon.py --folder nodes
  python tools/night_daemon.py --folder nodes --autoheal
"""

import argparse
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

BASE = os.path.dirname(os.path.abspath(__file__))

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io

STOPWORDS_RU = set(
    'в на как что и для с по от из о при до не но а у за к или это он она они '
    'мы вы ты мне нас тебе чем кто чего где когда почему зачем какой какая '
    'какие сегодня завтра про без под над об'.split()
)
STOPWORDS_EN = set(
    'the a an and or but if then else for with in on at by to from of is are '
    'was were be been being it its this that these those we you he she they '
    'them his her their our your i me my mine not no yes do does did will '
    'would can could should may might have has had what which who whom whose '
    'when where why how'.split()
)
STOPWORDS = STOPWORDS_RU | STOPWORDS_EN
# Old ids (U001, KEDR_001) + lock-free --learn ids (hex suffix may end in a letter).
ID_RE = re.compile(
    r'^(?:[A-Za-z][A-Za-z0-9_]*\d+'
    r'|[A-Za-z]+_\d{8}T\d{6}_[0-9a-f]{4})$'
)


def decay_factor(days):
    if days < 14:
        return 1.0
    if days < 30:
        return 0.9
    if days < 90:
        return 0.7
    return 0.5


def read_node(path):
    """Load a node through the canonical parser; expose daemon-facing fields."""
    d = _node_io.read_node(path)
    if d is None:
        return {
            'id': os.path.basename(path).replace('.md', ''),
            'impulse': '',
            'weight': 0.0,
            'sem_links': [],
            'anchors': [],
            'code_refs': [],
            'repo_ref': {},
            'source_base': '',
            'yaml_ok': False,
            'kind': None,
            'status': None,
            'mtime': os.path.getmtime(path),
        }
    return {
        'id': d['id'],
        'impulse': d['impulse'],
        'weight': d['strategic_weight'] or 0.0,
        'sem_links': d['semantic_links'],
        'anchors': d['search_anchors'],
        'code_refs': d['code_refs'],
        'repo_ref': d['repo_ref'],
        'source_base': d['source_base'],
        'yaml_ok': True,
        'kind': d['kind'],
        'status': d['status'],
        'mtime': d['timestamp'],
    }


def load_all(folders):
    nodes = {}
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        for path in _node_io.iter_md_files(folder):
            data = read_node(path)
            nodes[data['id']] = data
    return nodes


def audit(nodes, repo=None):
    metrics = {
        'total': len(nodes),
        'yaml_broken': [],
        'source_empty': [],
        'isolated': [],
        'no_anchors': [],
        'dead_links': [],
        'stale_code_refs': [],
        'drifted_code_refs': [],
    }
    roots = defaultdict(list)
    incoming = set()
    all_ids = set(nodes.keys())

    for nid, nd in nodes.items():
        if not nd['yaml_ok']:
            metrics['yaml_broken'].append(nid)
        if not nd['source_base']:
            metrics['source_empty'].append(nid)
        if not nd['sem_links']:
            metrics['isolated'].append(nid)
        if len(nd['anchors']) < 3:
            metrics['no_anchors'].append(nid)
        for a in nd['anchors']:
            roots[a.split('_')[0]].append(a)
        for t in nd['sem_links']:
            incoming.add(t)
            if ID_RE.match(t) and t not in all_ids:
                metrics['dead_links'].append('%s -> %s' % (nid, t))
        if repo:
            for ref in nd['code_refs']:
                # maxsplit=1 keeps C++ methods: 'file.cpp::Class::method' -> 'file.cpp'.
                p = ref.split('::', 1)[0].split('@', 1)[0].strip()
                full = os.path.join(repo, p)
                if p and not os.path.exists(full):
                    metrics['stale_code_refs'].append('%s -> %s' % (nid, p))
                elif p and os.path.getmtime(full) > nd['mtime']:
                    # File changed AFTER the node was last written/verified —
                    # the record may describe stale ground truth.
                    metrics['drifted_code_refs'].append('%s -> %s' % (nid, p))

    metrics['no_incoming'] = sorted(
        nid for nid in all_ids if nid not in incoming and ID_RE.match(nid)
    )
    metrics['anchor_synonyms'] = {r: sorted(set(al))
                                  for r, al in roots.items() if len(set(al)) > 1}
    return metrics


def read_inbox(thoughts_dir):
    """Return (text, stat_key) where stat_key=(st_mtime_ns, st_size) or None."""
    inbox = os.path.join(thoughts_dir, 'inbox.md')
    if not os.path.exists(inbox):
        return '', None
    with open(inbox, 'r', encoding='utf-8') as f:
        text = f.read().strip()
    st = os.stat(inbox)
    return text, (st.st_mtime_ns, st.st_size)


def answer_question(question, nodes):
    anchor_index = defaultdict(list)
    for nid, nd in nodes.items():
        for a in nd['anchors']:
            anchor_index[a].append(nid)
    tokens = [t for t in re.findall(r'[a-zа-яё0-9_]+', question.lower())
              if len(t) > 2 and t not in STOPWORDS]
    matched = set()
    for a in anchor_index:
        for t in tokens:
            if t in a or a in t:
                matched.add(a)
    hit_ids = set()
    for a in matched:
        hit_ids.update(anchor_index[a])
    return sorted(hit_ids)


def main():
    root = _node_io.require_spine_root()
    default_nodes = os.path.join(root, 'nodes')
    default_thoughts = os.path.join(root, 'thoughts')

    p = argparse.ArgumentParser()
    p.add_argument('--folder', action='append', default=None,
                   help='folder with nodes (repeatable)')
    p.add_argument('--thoughts-dir', default=default_thoughts)
    p.add_argument('--todo-file', default=None,
                   help='optional file with open tasks (for the "You" loop)')
    p.add_argument('--top', type=int, default=5)
    p.add_argument('--autoheal', action='store_true',
                   help='rebuild reverse_index + anchor canon after audit')
    p.add_argument('--repo', default=None,
                   help='git repo root to resolve code_refs against')
    args = p.parse_args()

    now = time.time()
    folders = args.folder or [default_nodes]
    nodes = load_all(folders)
    met = audit(nodes, args.repo)
    question, inbox_stat = read_inbox(args.thoughts_dir)

    todo = []
    if args.todo_file and os.path.exists(args.todo_file):
        with open(args.todo_file, 'r', encoding='utf-8') as f:
            todo = [l.strip().lstrip('- ').strip()
                    for l in f if l.strip().startswith('-')]

    CODE_KINDS = {'adr', 'postmortem', 'gotcha', 'contract', 'dead_end'}

    def eff_weight(nd):
        # CODE_MEMORY nodes and active nodes stay hot — no temporal decay.
        if nd['status'] == 'active' or nd['kind'] in CODE_KINDS:
            return nd['weight']
        days = (now - nd['mtime']) / 86400.0
        return nd['weight'] * decay_factor(days)

    ranked = sorted(nodes.values(),
                    key=lambda n: (eff_weight(n), len(n['sem_links'])),
                    reverse=True)

    if args.autoheal:
        subprocess.run([sys.executable, os.path.join(BASE, '_build_index.py')],
                       check=False, encoding='utf-8', errors='replace')

    date = datetime.now().strftime('%Y-%m-%d')
    os.makedirs(args.thoughts_dir, exist_ok=True)
    out_path = os.path.join(args.thoughts_dir, date + '.md')

    lines = ['# Ночная консолидация — %s' % date, '']
    lines.append('## 🎯 Тебе')
    lines.append('')
    if todo:
        lines.append('### Чем заняться')
        for t in todo:
            lines.append('- %s' % t)
        lines.append('')
    lines.append('### На что обратить внимание')
    for nd in ranked[:args.top]:
        imp = nd['impulse'].replace('\n', ' ')[:100] or '—'
        lines.append('- **%s** (w=%.2f): %s' % (nd['id'], eff_weight(nd), imp))
    lines.append('')

    if question:
        hits = answer_question(question, nodes)
        lines.append('### Ответ на вопрос')
        lines.append('> %s' % question)
        if hits:
            for nid in hits[:5]:
                nd = nodes[nid]
                imp = nd['impulse'].replace('\n', ' ')[:100] or '—'
                lines.append('- **%s**: %s' % (nid, imp))
        else:
            lines.append('- по якорям точных попаданий нет')
        lines.append('')

    lines.append('## 🔧 Мне (self-audit)')
    lines.append('')
    lines.append('Нод: %d' % met['total'])
    lines.append('- битых YAML: %d' % len(met['yaml_broken']))
    lines.append('- пустых SOURCE_BASE: %d' % len(met['source_empty']))
    lines.append('- изолированных: %d' % len(met['isolated']))
    lines.append('- битых ссылок: %d' % len(met['dead_links']))
    lines.append('- без входящих: %d' % len(met['no_incoming']))
    lines.append('- без якорей (<3): %d' % len(met['no_anchors']))
    lines.append('- групп синонимов: %d' % len(met['anchor_synonyms']))
    lines.append('- протухших code_refs: %d' % len(met['stale_code_refs']))
    lines.append('- дрейф code_refs (файл новее узла): %d' % len(met['drifted_code_refs']))
    lines.append('')
    recs = []
    if met['yaml_broken']:
        recs.append('починить YAML у %d нод' % len(met['yaml_broken']))
    if met['source_empty']:
        recs.append('мигрировать SOURCE_BASE у %d нод' % len(met['source_empty']))
    if met['isolated']:
        recs.append('прогнать _crosslink для %d изолированных' % len(met['isolated']))
    if met['dead_links']:
        recs.append('починить %d битых ссылок' % len(met['dead_links']))
    if met['no_incoming']:
        recs.append('дать входящие связи %d узлам' % len(met['no_incoming']))
    if met['no_anchors']:
        recs.append('дописать якоря %d нодам' % len(met['no_anchors']))
    if met['anchor_synonyms']:
        recs.append('слить %d групп синонимов в канон' % len(met['anchor_synonyms']))
    if met['stale_code_refs']:
        recs.append('обновить %d протухших ссылок на код' % len(met['stale_code_refs']))
    if met['drifted_code_refs']:
        recs.append('перепроверить %d узлов — файл кода менялся после записи'
                    % len(met['drifted_code_refs']))
    lines.append('### Рекомендации')
    lines.extend('- %s' % r for r in recs) if recs else lines.append('- граф здоров')

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    if question:
        inbox = os.path.join(args.thoughts_dir, 'inbox.md')
        try:
            st = os.stat(inbox)
            # Delete only if unchanged since read — a new question written in
            # the meantime must survive for the next daemon run.
            if (st.st_mtime_ns, st.st_size) == inbox_stat:
                os.remove(inbox)
        except OSError:
            pass

    print('nodes: %d | yaml_broken: %d | source_empty: %d | isolated: %d' % (
        met['total'], len(met['yaml_broken']), len(met['source_empty']),
        len(met['isolated'])))
    print('dead_links: %d | no_incoming: %d | synonyms: %d | inbox: %s' % (
        len(met['dead_links']), len(met['no_incoming']),
        len(met['anchor_synonyms']), 'yes' if question else 'no'))
    print('briefing: ' + out_path)


if __name__ == '__main__':
    main()
