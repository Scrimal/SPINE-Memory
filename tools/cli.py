#!/usr/bin/env python3
"""SPINE CLI — single entry point for the SPINE-Memory toolchain.

Commands:
  spine init [--preset general|dev] [--dir .] [--force]  scaffold a .spine/ graph
  spine index                                    rebuild reverse_index.json
  spine wander --from ID --hops N                traverse the graph
  spine preflight --files ...                    memory for changed code files
  spine critic [nodes] [raw] [anchor_dump]       deterministic node audit
  spine mcp                                      start the MCP server (in-process)
  spine doctor                                   environment self-check
  spine --version / -V                           print the package version

All non-init/mcp/doctor commands forward to the sibling tool scripts, so they
work both from a source checkout and from a pip-installed package.
"""

import argparse
import importlib.metadata
import json
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io

GENERAL_SKILL = """\
# SPINE Memory Skill (general)

Progressive disclosure: Domain/Constellation -> IMPULSE -> SUMMARY ->
CLEANED_DATA -> SOURCE_BASE. Never load SOURCE_BASE during routing/synthesis.

Node schema (v2.1): YAML frontmatter (id, type: spine_node, domain, hub,
constellation, vectors, search_anchors, chronology, semantic_links) + body
sections in fixed order: # IMPULSE, # SUMMARY, # CLEANED_DATA, # IMPACT,
# SOURCE_BASE.
"""

DEV_SKILL = """\
# SPINE Memory Skill (dev overlay)

SPINE does NOT index source code — LSP / Tree-sitter / ripgrep own that.
SPINE stores intent: why a decision was made, what broke, what traps exist.

Routing rule:
  - symbol / path / line  -> ripgrep / LSP first
  - why / decision / history -> SPINE first
  - both -> SPINE for context, ripgrep for ground truth

CODE_MEMORY node: one type, four kinds (adr | postmortem | gotcha | contract),
plus repo_ref {path, commit, lines}, code_refs ["path::symbol@commit"],
status: active | superseded | historical.
"""

GENERAL_TEMPLATE = """\
---
id: NOTE_001
type: spine_node
domain: Заметки
search_anchors:
  - якорь_один
  - якорь_два
  - якорь_три
---

# IMPULSE
TODO: две строки

# SUMMARY
TODO: 3-5 предложений

# CLEANED_DATA
TODO: факты

# IMPACT
impact:
  strategic_weight: 0.5
  key_insight: |
    TODO

# SOURCE_BASE
TODO: сырой источник
---
"""

DEV_TEMPLATE = """\
---
id: ADR_001
type: spine_node
domain: Архитектура
kind: adr
status: active
repo_ref:
  path: src/example.py
  commit: HEAD
  lines: ""
code_refs:
  - "src/example.py"
search_anchors:
  - пример_решения
  - архитектурный_выбор
  - компромисс
---

# IMPULSE
TODO: две строки — суть решения

# SUMMARY
TODO: 3-5 предложений — почему, альтернативы, компромисс

# CLEANED_DATA
TODO: сухие факты

# IMPACT
impact:
  strategic_weight: 0.5
  key_insight: |
    TODO

# SOURCE_BASE
TODO: обсуждение / PR body / разбор инцидента
---
"""

EMPTY_INDEX = {
    'forward': {}, 'reverse': {},
    'embed_forward': {}, 'embed_reverse': {},
    'code_index': {},
}


def _version():
    try:
        return importlib.metadata.version('spine-memory')
    except importlib.metadata.PackageNotFoundError:
        return 'unknown'


def cmd_init(args):
    target = args.dir or '.'
    spine_dir = os.path.join(target, '.spine')
    dirs = ['nodes', 'raw', 'anchors', 'thoughts', 'temp']
    for d in dirs:
        os.makedirs(os.path.join(spine_dir, d), exist_ok=True)

    skill = DEV_SKILL if args.preset == 'dev' else GENERAL_SKILL
    template = DEV_TEMPLATE if args.preset == 'dev' else GENERAL_TEMPLATE

    def _write(path, content, protect=False):
        if protect and os.path.exists(path) and not args.force:
            print('skip (exists, use --force): %s' % path)
            return
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(content)

    _write(os.path.join(spine_dir, 'SKILL.md'), skill, protect=True)
    tpl_name = '_TEMPLATE_dev.md' if args.preset == 'dev' else '_TEMPLATE.md'
    _write(os.path.join(spine_dir, 'nodes', tpl_name), template, protect=True)
    # All scaffolds are user data — never clobber them without --force.
    _write(os.path.join(spine_dir, 'reverse_index.json'),
           json.dumps(EMPTY_INDEX, ensure_ascii=False, indent=2), protect=True)
    _write(os.path.join(spine_dir, 'anchors', 'anchor_dump.json'),
           json.dumps({}, ensure_ascii=False, indent=2), protect=True)
    _write(os.path.join(spine_dir, 'spine.json'),
           json.dumps({'schema_version': 2}, ensure_ascii=False, indent=2), protect=True)
    _write(os.path.join(spine_dir, '.gitignore'), 'cache.json\ntemp/\n*.tmp\n', protect=True)

    print('SPINE graph scaffolded in %s (preset: %s)' % (spine_dir, args.preset))


def cmd_doctor():
    ok = True
    py = sys.version_info
    if py < (3, 10):
        print('[doctor] FAIL Python %d.%d < 3.10' % (py.major, py.minor))
        ok = False
    else:
        print('[doctor] OK   Python %d.%d.%d' % (py.major, py.minor, py.micro))

    print('[doctor] OK   spine-memory %s' % _version())

    root = _node_io.find_spine_root()
    if root is None:
        print('[doctor] WARN spine root: not found (run spine init)')
    else:
        print('[doctor] OK   spine root: %s' % root)

        nodes_dir = os.path.join(root, 'nodes')
        if os.path.isdir(nodes_dir):
            n = sum(1 for _ in _node_io.iter_md_files(nodes_dir))
            print('[doctor] OK   nodes: %d' % n)
        else:
            print('[doctor] WARN nodes/ not found (run spine init)')

    try:
        import fastmcp
        print('[doctor] OK   fastmcp %s' % getattr(fastmcp, '__version__', '?'))
    except ImportError:
        print('[doctor] WARN fastmcp not installed (spine mcp needs it)')

    return 0 if ok else 1


SCRIPT_MAP = {
    'index': '_build_index.py',
    'wander': '_wander.py',
    'preflight': 'spine_preflight.py',
    'audit': '_quality_audit.py',
    'crosslink': '_crosslink.py',
    'hook': '_git_hook.py',
    'daemon': 'night_daemon.py',
    'benchmark': 'benchmark_tokens.py',
    'embed': '_embed_links.py',
    'critic': '_critic_check.py',
}


USAGE = 'usage: spine <init|index|wander|preflight|critic|mcp|doctor|audit|crosslink|hook|daemon|benchmark|embed> [args]'


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(USAGE, file=sys.stderr)
        sys.exit(2)

    cmd = args[0]
    rest = args[1:]

    if cmd in ('-h', '--help'):
        print(USAGE)
        sys.exit(0)

    if cmd in ('--version', '-V'):
        print('spine %s' % _version())
        sys.exit(0)

    if cmd == 'init':
        p = argparse.ArgumentParser(prog='spine init')
        p.add_argument('--preset', choices=['general', 'dev'], default='general')
        p.add_argument('--dir', default='.')
        p.add_argument('--force', action='store_true',
                       help='overwrite existing index/template files')
        cmd_init(p.parse_args(rest))
        return

    if cmd == 'doctor':
        sys.exit(cmd_doctor())

    if cmd == 'mcp':
        # Run the MCP server in-process (no subprocess) so stdio stays clean.
        try:
            from spine_memory import mcp_server
        except ImportError:
            import mcp_server
        mcp_server.mcp.run()
        return

    script = SCRIPT_MAP.get(cmd)
    if not script:
        print('unknown command: %s' % cmd, file=sys.stderr)
        print(USAGE, file=sys.stderr)
        sys.exit(2)

    env = dict(os.environ)
    env['PYTHONPATH'] = BASE + os.pathsep + env.get('PYTHONPATH', '')
    res = subprocess.run([sys.executable, os.path.join(BASE, script)] + rest,
                         env=env, encoding='utf-8', errors='replace')
    sys.exit(res.returncode)


if __name__ == '__main__':
    main()
