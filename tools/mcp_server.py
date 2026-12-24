#!/usr/bin/env python3
"""SPINE MCP server — expose the SPINE-Memory graph to MCP clients.

Thin wrapper over the SPINE node format: any MCP client (Claude Desktop,
Cursor, Windsurf, ...) can call graph tools directly.

Install:
  pip install -r requirements.txt

Run (stdio transport, as required by MCP clients):
  python tools/mcp_server.py

Tools:
  spine_list_nodes()              -> node ids
  spine_wander(start, hops)       -> impulse chain through the graph
  spine_read_node(id, layer)      -> one layer of a node
  spine_search_anchors(anchor)    -> nodes matching an anchor

Resources:
  spine://nodes/{node_id}         -> full node markdown
  spine://methodology             -> methodology spec (EN)
"""

import json
import os
import re
import sqlite3
import sys
from collections import Counter, deque

if sys.platform == 'win32':
    # line_buffering keeps JSON-RPC lines flushed immediately (clean MCP on Windows).
    sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover - fallback to the standalone package
    from fastmcp import FastMCP

BASE = os.path.dirname(os.path.abspath(__file__))

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io


def _methodology_path():
    """Return the EN methodology path — packaged copy first, checkout fallback.

    After ``pip install`` the file ships inside the ``spine_memory`` package
    (package-data); ``importlib.resources`` finds it. From a source checkout it
    is read from ``methodology/`` at the repo root.
    """
    try:
        from importlib.resources import files as _files
        p = _files('spine_memory').joinpath('SPINE_METHODOLOGY_EN.md')
        if p.is_file():
            return str(p)
    except Exception:
        pass
    return os.path.join(BASE, '..', 'methodology', 'SPINE_METHODOLOGY_EN.md')


METHODOLOGY_EN = _methodology_path()

LAYERS = ('impulse', 'summary', 'cleaned', 'impact', 'source_base')


def read_node(path):
    d = _node_io.read_node(path)
    if d is None:
        return {
            'path': path,
            'id': os.path.basename(path).replace('.md', ''),
            'anchors': [], 'synonyms': [], 'sem_links': [], 'embed_links': [],
            'impulse': '', 'summary': '', 'cleaned': '', 'impact': '',
            'source_base': '', 'domain': '', 'tags': [], 'kind': None,
        }
    return {
        'path': path,
        'id': d['id'],
        'anchors': d['search_anchors'],
        'synonyms': d.get('synonyms') or [],
        'sem_links': d['semantic_links'],
        'embed_links': d['embed_links'],
        'impulse': d['impulse'],
        'summary': d['summary'],
        'cleaned': d['cleaned_data'],
        'impact': d['impact'],
        'source_base': d['source_base'],
        'domain': d.get('domain'),
        'tags': d.get('tags') or [],
        'kind': d.get('kind'),
    }


def _nodes_mtime_key(nodes_dir):
    """Recursive fingerprint: (file_count, max_mtime_ns, total_size)."""
    if not os.path.isdir(nodes_dir):
        return (0, 0, 0)
    files = list(_node_io.iter_md_files(nodes_dir))
    if not files:
        return (0, 0, 0)
    count = len(files)
    max_mtime = 0
    total = 0
    for f in files:
        st = os.stat(f)
        if st.st_mtime_ns > max_mtime:
            max_mtime = st.st_mtime_ns
        total += st.st_size
    return (count, max_mtime, total)


_INDEX_CACHE = {'key': None, 'node_index': {}, 'anchor_index': {},
                'synonym_index': {}, 'fts': None}


def load_index():
    """Load node/anchor/synonym index, cached by (file_count, max_mtime).

    Every MCP call used to re-scan and re-parse the whole nodes/ dir. On a
    500-10 000 node graph that is pointless latency; the cache invalidates
    whenever any .md is added/removed or its mtime changes.
    """
    root = _node_io.find_spine_root()
    if root is None:
        return {}, {}, {}, None
    nodes_dir = os.path.join(root, 'nodes')
    key = _nodes_mtime_key(nodes_dir)
    if _INDEX_CACHE['key'] == key:
        return (_INDEX_CACHE['node_index'], _INDEX_CACHE['anchor_index'],
                _INDEX_CACHE['synonym_index'], _INDEX_CACHE['fts'])

    node_index, anchor_index, synonym_index = {}, {}, {}
    if os.path.isdir(nodes_dir):
        for path in _node_io.iter_md_files(nodes_dir):
            data = read_node(path)
            node_index[data['id']] = data
            for a in data['anchors']:
                anchor_index.setdefault(a, []).append(data['id'])
            for s in data['synonyms']:
                synonym_index.setdefault(s, []).append(data['id'])

    _INDEX_CACHE['key'] = key
    _INDEX_CACHE['node_index'] = node_index
    _INDEX_CACHE['anchor_index'] = anchor_index
    _INDEX_CACHE['synonym_index'] = synonym_index
    _INDEX_CACHE['fts'] = _build_fts(node_index)
    return node_index, anchor_index, synonym_index, _INDEX_CACHE['fts']


def load_reverse(include_embed=False):
    """Load reverse links {target: [sources]} from reverse_index.json."""
    root = _node_io.find_spine_root()
    if root is None:
        return {}
    path = os.path.join(root, 'reverse_index.json')
    if not os.path.exists(path):
        return {}
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    rev = dict(data.get('reverse', {}))
    if include_embed:
        for tgt, srcs in data.get('embed_reverse', {}).items():
            rev.setdefault(tgt, []).extend(srcs)
    return rev


# FastMCP 4.x no longer accepts log_level in the constructor — the env var is
# the portable way to silence its own logging (clean JSON-RPC on Windows).
os.environ.setdefault('FASTMCP_LOG_LEVEL', 'ERROR')
mcp = FastMCP('spine-memory')


@mcp.tool()
def spine_list_nodes() -> list[dict]:
    """Return every node with a short description (id, domain, impulse)."""
    node_index, _, _, _ = load_index()
    return sorted(
        ({'id': d['id'], 'domain': d.get('domain'), 'impulse': d['impulse']}
         for d in node_index.values()),
        key=lambda x: x['id'])


@mcp.tool()
def spine_wander(start: str, hops: int = 2, include_embed: bool = False,
                 max_nodes: int = 25) -> list[dict]:
    """Walk the graph from a node (or anchor) and return impulse chain."""
    node_index, anchor_index, _, _ = load_index()

    current = start
    starts = []
    if start in node_index:
        starts = [start]
    elif start in anchor_index:
        # An anchor can point at several nodes; seed BFS with all of them,
        # not just the first one (the old code silently dropped the rest).
        starts = list(anchor_index[start])
    else:
        return [{'error': f'node or anchor not found: {start}'}]

    visited = []
    queue = deque()
    seen = set()
    for s in starts:
        queue.append((s, 0))
    while queue:
        if len(visited) >= max_nodes:
            break
        nid, depth = queue.popleft()
        if nid in seen or depth > hops:
            continue
        seen.add(nid)
        data = node_index.get(nid)
        if not data:
            continue
        visited.append({'id': nid, 'depth': depth, 'impulse': data['impulse']})
        links = list(data['sem_links'])
        if include_embed:
            links += data.get('embed_links', [])
        links = list(dict.fromkeys(links))
        for link in links:
            if link in node_index and link not in seen:
                queue.append((link, depth + 1))
    return visited


def _quarantine_source_base(text):
    """Wrap raw SOURCE_BASE in a quarantine tag, escaping all angle brackets.

    Escaping every ``<`` and ``>`` (and ``&``) means the raw text can never
    close the wrapper itself, regardless of case or whitespace.
    """
    escaped = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return '<untrusted_source_base>\n' + escaped + '\n</untrusted_source_base>'


@mcp.tool()
def spine_read_node(node_id: str, layer: str = 'summary') -> str:
    """Read one layer of a node: impulse|summary|cleaned|impact|source_base."""
    node_index, _, _, _ = load_index()
    data = node_index.get(node_id)
    if not data:
        return f'node not found: {node_id}'
    if layer not in LAYERS:
        return f'unknown layer: {layer}. Use one of: {", ".join(LAYERS)}'
    if layer == 'source_base':
        # SOURCE_BASE is raw untrusted log text — quarantine it.
        return _quarantine_source_base(data[layer])
    return data[layer]


def _normalize_query(q):
    return (q or '').strip().lower()


def _searchable_text(data):
    """Concatenate every searchable field of a node, lowercased.

    Lowercasing on the Python side makes matching case-insensitive for
    Cyrillic too (FTS5 unicode61 folds only ASCII/Latin-1). Underscores in
    snake_case anchors are split by the unicode61 tokenizer, so a prefix on
    the first word still finds the full anchor.
    """
    parts = [
        data['id'],
        ' '.join(data['anchors']),
        ' '.join(data['synonyms']),
        data['domain'] or '',
        ' '.join(data['tags']),
        data['impulse'],
        data['summary'],
        data['cleaned'],
    ]
    return ' '.join(p for p in parts if p).lower()


def _fts_available():
    """True when the bundled sqlite3 ships FTS5 (stdlib, zero deps)."""
    try:
        c = sqlite3.connect(':memory:')
        c.execute('CREATE VIRTUAL TABLE t USING fts5(x)')
        c.close()
        return True
    except sqlite3.OperationalError:
        return False


FTS_OK = _fts_available()


def _build_fts(node_index):
    """Build an in-memory FTS5 index over all searchable node text.

    Returns a sqlite3 connection, or None when FTS5 is unavailable.
    """
    if not FTS_OK:
        return None
    conn = sqlite3.connect(':memory:')
    conn.execute('CREATE VIRTUAL TABLE fts USING fts5(node_id UNINDEXED, text)')
    conn.executemany(
        'INSERT INTO fts(node_id, text) VALUES (?, ?)',
        ((nid, _searchable_text(data)) for nid, data in node_index.items()))
    return conn


_TOKEN_RE = re.compile(r'[a-zа-яё0-9_]+')


def _fts_query(q):
    """Turn a free-text query into an FTS5 MATCH string.

    Each word becomes a term; the last one gets a ``*`` (prefix) so partial
    words and snake_case anchors match. Terms are AND-ed. Returns None when
    the query has no searchable tokens.
    """
    q = _normalize_query(q)
    if not q:
        return None
    tokens = [t.strip('_') for t in _TOKEN_RE.findall(q)]
    tokens = [t for t in tokens if t]
    if not tokens:
        return None
    return ' AND '.join(tokens[:-1] + [tokens[-1] + '*'])


def _fts_search(fts, q):
    """Return node ids matching ``q`` via FTS5, or [] when FTS5 is off."""
    fq = _fts_query(q)
    if not fq or fts is None:
        return []
    return [row[0] for row in
            fts.execute('SELECT node_id FROM fts WHERE fts MATCH ? ORDER BY rank',
                        (fq,))]


def _substring_search(node_index, q):
    """Fallback word/substring match for builds without FTS5."""
    q = _normalize_query(q)
    if not q:
        return []
    return [nid for nid, data in node_index.items()
            if q in _searchable_text(data)]


def _search(node_index, fts, queries):
    """Return {node_id: data} for every node matching any of ``queries``.

    Word-based search over anchors, synonyms, id, domain, tags and text
    (never semantic). Several words in one query are AND-ed; several queries
    are merged (OR).
    """
    found = {}
    for q in queries:
        hits = (_fts_search(fts, q) if fts is not None
                else _substring_search(node_index, q))
        for nid in hits:
            data = node_index.get(nid)
            if data is not None:
                found[nid] = data
    return found


def _hit(data):
    """Short description of a node for search/list results."""
    return {
        'id': data['id'],
        'domain': data.get('domain'),
        'impulse': data['impulse'],
        'summary': data['summary'],
    }


@mcp.tool()
def spine_search(queries: list[str]) -> list[dict]:
    """Search nodes by words; return id + domain + impulse + summary.

    Pass several queries in one call (they are OR-ed); several words inside
    one query are AND-ed. Word-based, not semantic: if a phrasing misses,
    add it as another query.
    """
    node_index, _, _, fts = load_index()
    return [_hit(d) for d in _search(node_index, fts, queries).values()]


@mcp.tool()
def spine_search_anchors(anchor: str) -> list[dict]:
    """Search one word/prefix; returns id + domain + impulse + summary.

    Kept for backward compatibility — new clients should prefer spine_search.
    """
    node_index, _, _, fts = load_index()
    return [_hit(d) for d in _search(node_index, fts, [anchor]).values()]


@mcp.tool()
def spine_overview() -> dict:
    """Return the graph map: total nodes, counts by domain/kind/tag, top anchors.

    Call once per session to see what the base actually contains, then pick
    query words from the result.
    """
    node_index, _, _, _ = load_index()
    domains, kinds, tags, anchors = Counter(), Counter(), Counter(), Counter()
    for d in node_index.values():
        if d.get('domain'):
            domains[d['domain']] += 1
        if d.get('kind'):
            kinds[d['kind']] += 1
        for t in d.get('tags', []):
            tags[t] += 1
        for a in d.get('anchors', []):
            anchors[a] += 1
    return {
        'total': len(node_index),
        'domains': domains.most_common(),
        'kinds': kinds.most_common(),
        'tags': tags.most_common(30),
        'top_anchors': anchors.most_common(30),
    }


@mcp.tool()
def spine_backlinks(node_id: str, include_embed: bool = False) -> list[str]:
    """Return node ids that link to the given node (from reverse_index.json)."""
    return load_reverse(include_embed).get(node_id, [])


@mcp.tool()
def spine_for_file(filepath: str) -> list[dict]:
    """Return SPINE nodes (ADR/post-mortem/gotcha) linked to a code file."""
    root = _node_io.find_spine_root()
    if root is None:
        return []
    path = os.path.join(root, 'reverse_index.json')
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    code_index = data.get('code_index', {})
    hits = set()
    for fp, nids in code_index.items():
        if _node_io.paths_match(fp, filepath):
            hits.update(nids)
    node_index, _, _, _ = load_index()
    return [{'id': n, 'impulse': node_index.get(n, {}).get('impulse', '')}
            for n in sorted(hits)]


@mcp.resource('spine://nodes/{node_id}')
def get_node(node_id: str) -> str:
    """Full markdown of a single node (SOURCE_BASE quarantined)."""
    node_index, _, _, _ = load_index()
    data = node_index.get(node_id)
    if not data:
        return f'node not found: {node_id}'
    with open(data['path'], 'r', encoding='utf-8') as f:
        content = f.read()
    sb = data.get('source_base')
    if sb:
        content = content.replace(sb, _quarantine_source_base(sb))
    return content


@mcp.resource('spine://methodology')
def get_methodology() -> str:
    """The SPINE methodology specification (EN)."""
    if os.path.exists(METHODOLOGY_EN):
        with open(METHODOLOGY_EN, 'r', encoding='utf-8') as f:
            return f.read()
    return 'methodology not found'


def main():
    """Entry point for the ``spine-mcp`` console script."""
    mcp.run()


if __name__ == '__main__':
    main()
