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
import sys
from collections import deque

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
            'source_base': '',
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


_INDEX_CACHE = {'key': None, 'node_index': {}, 'anchor_index': {}, 'synonym_index': {}}


def load_index():
    """Load node/anchor/synonym index, cached by (file_count, max_mtime).

    Every MCP call used to re-scan and re-parse the whole nodes/ dir. On a
    500-10 000 node graph that is pointless latency; the cache invalidates
    whenever any .md is added/removed or its mtime changes.
    """
    root = _node_io.find_spine_root()
    if root is None:
        return {}, {}, {}
    nodes_dir = os.path.join(root, 'nodes')
    key = _nodes_mtime_key(nodes_dir)
    if _INDEX_CACHE['key'] == key:
        return (_INDEX_CACHE['node_index'], _INDEX_CACHE['anchor_index'],
                _INDEX_CACHE['synonym_index'])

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
    return node_index, anchor_index, synonym_index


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
def spine_list_nodes() -> list[str]:
    """Return the ids of all SPINE nodes in the graph."""
    node_index, _, _ = load_index()
    return sorted(node_index.keys())


@mcp.tool()
def spine_wander(start: str, hops: int = 2, include_embed: bool = False,
                 max_nodes: int = 25) -> list[dict]:
    """Walk the graph from a node (or anchor) and return impulse chain."""
    node_index, anchor_index, _ = load_index()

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
    node_index, _, _ = load_index()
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


def _search_indexes(query, anchor_index, synonym_index):
    """Return sorted node ids whose anchors/synonyms prefix-match the query.

    Case-insensitive and whitespace-tolerant: 'волося' finds 'волосяной_ком'.
    """
    q = _normalize_query(query)
    if not q:
        return []
    hits = set()
    for idx in (anchor_index, synonym_index):
        for key, nids in idx.items():
            k = str(key).strip().lower()
            if k == q or k.startswith(q):
                hits.update(nids)
    return sorted(hits)


@mcp.tool()
def spine_search_anchors(anchor: str) -> list[str]:
    """Return node ids matching an anchor or synonym (case-insensitive prefix)."""
    _, anchor_index, synonym_index = load_index()
    return _search_indexes(anchor, anchor_index, synonym_index)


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
    node_index, _, _ = load_index()
    return [{'id': n, 'impulse': node_index.get(n, {}).get('impulse', '')}
            for n in sorted(hits)]


@mcp.resource('spine://nodes/{node_id}')
def get_node(node_id: str) -> str:
    """Full markdown of a single node (SOURCE_BASE quarantined)."""
    node_index, _, _ = load_index()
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
