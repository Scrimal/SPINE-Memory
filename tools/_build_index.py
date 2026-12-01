#!/usr/bin/env python3
"""SPINE index builder — compile reverse_index.json and refresh anchor_dump.json.

Reads nodes/*.md (recursively, via the canonical ``_node_io.iter_md_files``)
and:
  1. builds forward semantic links  {node_id: [target_ids]} (YAML semantic_links)
  2. builds embed links             {node_id: [target_ids]} (body ## EMBED_LINKS)
  3. inverts both → reverse_index.json:
       forward / reverse / embed_forward / embed_reverse
  4. refreshes anchors/anchor_dump.json (canon), dropping stale node ids

Usage:
  python tools/_build_index.py [--prune-anchors]
"""

import argparse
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

    Returns (nid, semantic_links, embed_links, anchors, code_refs), where nid
    is None for files without valid frontmatter (callers skip them).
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
# Copy of the same block in memory-janitor (do not import). Each file entry is
# a dict {"mtime_ns", "size", "hash", "meta"}; readers tolerate the legacy
# [mtime_ns, size, "sha256[:12]"] list format via an isinstance guard, so a
# cache written by an older janitor/core never raises on attribute access.
# ---------------------------------------------------------------------------

CACHE_VERSION = 1


def _fingerprint(fpath):
    st = os.stat(fpath)
    with open(fpath, "rb") as f:
        data = f.read()
    return {
        "mtime_ns": st.st_mtime_ns,
        "size": st.st_size,
        "hash": hashlib.sha256(data).hexdigest()[:12],
        "meta": {},
    }


def _load_cache(path):
    if not os.path.exists(path):
        return {"cache_version": CACHE_VERSION, "files": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {"cache_version": CACHE_VERSION, "files": {}}
    if not isinstance(d, dict) or d.get("cache_version") != CACHE_VERSION:
        return {"cache_version": CACHE_VERSION, "files": {}}
    files = d.get("files")
    if not isinstance(files, dict):
        files = {}
    # Tolerate legacy list entries (older core/janitor) — drop them so the
    # next build sees a cache miss and rewrites in the dict format.
    files = {k: v for k, v in files.items() if isinstance(v, dict)}
    return {"cache_version": CACHE_VERSION, "files": files}


def _atomic_write_json(path, obj):
    """Write JSON atomically: unique tmp + os.replace, sorted keys, LF newlines."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = "%s.%s.%s.tmp" % (path, os.getpid(), os.urandom(4).hex())
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)


def main():
    p = argparse.ArgumentParser(description='Rebuild reverse_index.json + anchor canon.')
    p.add_argument('--prune-anchors', action='store_true',
                   help='also drop anchors with no remaining nodes')
    args = p.parse_args()

    cache_path = os.path.join(_node_io.find_spine_root(), "cache.json")
    cache = _load_cache(cache_path)
    files = {}
    if os.path.isdir(NODES_DIR):
        for path in _node_io.iter_md_files(NODES_DIR):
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
    seen_ids = {}
    if os.path.isdir(NODES_DIR):
        for path in _node_io.iter_md_files(NODES_DIR):
            rel = os.path.relpath(path, NODES_DIR).replace("\\", "/")
            nid, sem, embed, anchors, code_refs = read_node(path)
            if nid is None:
                continue
            if nid in seen_ids:
                print('WARN: duplicate id "%s": %s vs %s'
                      % (nid, seen_ids[nid], rel), file=sys.stderr)
                continue
            seen_ids[nid] = rel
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

    _atomic_write_json(REVERSE_INDEX, {
        'forward': forward,
        'reverse': reverse,
        'embed_forward': embed_forward,
        'embed_reverse': embed_reverse,
        'code_index': code_index,
    })

    # Anchor canon: drop node ids that no longer exist, then add fresh ones.
    # Empty keys are kept unless --prune-anchors asks for a clean sweep.
    live_ids = set(forward.keys())
    canon = {}
    if os.path.exists(ANCHOR_DUMP):
        try:
            with open(ANCHOR_DUMP, 'r', encoding='utf-8') as f:
                canon = json.load(f)
        except (OSError, ValueError):
            canon = {}
    if not isinstance(canon, dict):
        canon = {}
    for a in list(canon.keys()):
        nids = canon.get(a)
        canon[a] = [nid for nid in nids if nid in live_ids] if isinstance(nids, list) else []
    for a, nids in anchor_nodes.items():
        canon.setdefault(a, []).extend(nids)
    for a in canon:
        canon[a] = sorted(set(canon[a]))
    if args.prune_anchors:
        canon = {a: nids for a, nids in canon.items() if nids}

    _atomic_write_json(ANCHOR_DUMP, canon)

    cache["files"] = files
    _atomic_write_json(cache_path, cache)

    print('reverse_index.json: semantic %d nodes / embed %d nodes' % (
        len(forward), len(embed_forward)))
    print('anchor_dump.json: %d anchors' % len(canon))


if __name__ == '__main__':
    main()
