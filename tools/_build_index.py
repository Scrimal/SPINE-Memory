#!/usr/bin/env python3
"""SPINE index builder — compile reverse_index.json and refresh anchor_dump.json.

Reads nodes/*.md and:
  1. builds forward semantic links  {node_id: [target_ids]} (YAML semantic_links)
  2. builds embed links             {node_id: [target_ids]} (body ## EMBED_LINKS)
  3. inverts both → reverse_index.json:
       forward / reverse / embed_forward / embed_reverse
  4. refreshes anchors/anchor_dump.json (canon)

Usage:
  python tools/_build_index.py
"""

import hashlib
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io
NODES_DIR = os.path.join(_node_io.find_spine_root(), 'nodes')
ANCHOR_DUMP = os.path.join(_node_io.find_spine_root(), 'anchors', 'anchor_dump.json')
REVERSE_INDEX = os.path.join(_node_io.find_spine_root(), 'reverse_index.json')


def read_node(path):
    """Read a node via the canonical _node_io parser.

    Returns (nid, semantic_links, embed_links, anchors, code_refs).
    """
    d = _node_io.read_node(path)
    if d is None:
        return None, [], [], [], []
    return (d['id'], d['semantic_links'], d['embed_links'],
            d['search_anchors'], d['code_refs'])


def _code_ref_path(ref):
    """Extract the file path from a code_ref like 'src/a.py::fn@commit'.

    maxsplit=1 keeps C++ methods intact: 'file.cpp::Class::method' -> 'file.cpp'.
    """
    return ref.split('::', 1)[0].split('@', 1)[0].strip()


def invert(forward):
    rev = {}
    for src, targets in forward.items():
        for t in targets:
            rev.setdefault(t, []).append(src)
    for k in rev:
        rev[k] = sorted(set(rev[k]))
    return rev


# ---------------------------------------------------------------------------
# cache.json — shared incremental-index contract (cache_version=1).
# Copy of the same block in memory-janitor (do not import):
#   {"cache_version": 1, "files": {relpath: [mtime_ns, size, "sha256[:12]"]}}
# ---------------------------------------------------------------------------

CACHE_VERSION = 1


def _fingerprint(fpath):
    st = os.stat(fpath)
    with open(fpath, "rb") as f:
        data = f.read()
    return [st.st_mtime_ns, st.st_size, hashlib.sha256(data).hexdigest()[:12]]


def _load_cache(path):
    if not os.path.exists(path):
        return {"cache_version": CACHE_VERSION, "files": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {"cache_version": CACHE_VERSION, "files": {}}
    if d.get("cache_version") != CACHE_VERSION:
        return {"cache_version": CACHE_VERSION, "files": {}}
    return d


def _save_cache(cache, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def _iter_md_files(folder, skip=(".git", "archive", "__pycache__")):
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in skip]
        for fn in sorted(files):
            if fn.endswith(".md"):
                yield os.path.join(root, fn)


def main():
    cache_path = os.path.join(_node_io.find_spine_root(), "cache.json")
    cache = _load_cache(cache_path)
    files = {}
    if os.path.isdir(NODES_DIR):
        for path in _iter_md_files(NODES_DIR):
            rel = os.path.relpath(path, NODES_DIR).replace("\\", "/")
            try:
                files[rel] = _fingerprint(path)
            except OSError:
                continue

    # Fast path: inputs unchanged and the index already exists -> no rebuild.
    if cache.get("files") == files and os.path.exists(REVERSE_INDEX):
        print("reverse_index.json: unchanged (%d files, cache hit)" % len(files))
        return

    forward, embed_forward, anchor_nodes, code_index = {}, {}, {}, {}
    if os.path.isdir(NODES_DIR):
        for path in _iter_md_files(NODES_DIR):
            nid, sem, embed, anchors, code_refs = read_node(path)
            forward[nid] = sem
            embed_forward[nid] = embed
            for a in anchors:
                anchor_nodes.setdefault(a, []).append(nid)
            for ref in code_refs:
                p = _code_ref_path(ref)
                if p:
                    code_index.setdefault(p, []).append(nid)

    for p in code_index:
        code_index[p] = sorted(set(code_index[p]))

    reverse = invert(forward)
    embed_reverse = invert(embed_forward)

    with open(REVERSE_INDEX, 'w', encoding='utf-8', newline='\n') as f:
        json.dump({
            'forward': forward,
            'reverse': reverse,
            'embed_forward': embed_forward,
            'embed_reverse': embed_reverse,
            'code_index': code_index,
        }, f, ensure_ascii=False, indent=2)

    canon = {}
    if os.path.exists(ANCHOR_DUMP):
        with open(ANCHOR_DUMP, 'r', encoding='utf-8') as f:
            canon = json.load(f)
    for a, nids in anchor_nodes.items():
        canon.setdefault(a, []).extend(nids)
    for a in canon:
        canon[a] = sorted(set(canon[a]))
    with open(ANCHOR_DUMP, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(canon, f, ensure_ascii=False, indent=2)

    cache["files"] = files
    _save_cache(cache, cache_path)

    print('reverse_index.json: semantic %d nodes / embed %d nodes' % (
        len(forward), len(embed_forward)))
    print('anchor_dump.json: %d anchors' % len(canon))


if __name__ == '__main__':
    main()
