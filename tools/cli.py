#!/usr/bin/env python3
"""SPINE CLI — single entry point for the SPINE-Memory toolchain.

Commands:
  spine init [--preset general|dev] [--dir .] [--force]  scaffold a .spine/ graph
  spine index                                    rebuild reverse_index.json
  spine wander --from ID --hops N                traverse the graph
  spine preflight --files ...                    memory for changed code files
  spine critic [nodes] [raw] [anchor_dump]       deterministic node audit
  spine ingest [--nodes DIR] [--raw DIR]         critic -> crosslink -> audit -> index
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
import tempfile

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


def _run_tool(script, argv):
    """Запустить sibling-скрипт в subprocess, вернув CompletedProcess.

    PYTHONPATH указывает на каталог tools/, поэтому импорты работают и из
    source checkout, и из pip-installed пакета (GOTCHA_009: subprocess-тесты
    не дают coverage, но для оркестрации exit-code важнее).
    """
    env = dict(os.environ)
    env['PYTHONPATH'] = BASE + os.pathsep + env.get('PYTHONPATH', '')
    return subprocess.run([sys.executable, os.path.join(BASE, script)] + argv,
                          env=env, encoding='utf-8', errors='replace')


def cmd_ingest(args):
    """Единый pipeline: critic -> crosslink --apply -> audit -> index, fail-fast.

    Каждый шаг — отдельный sibling-скрипт; если шаг возвращает ненулевой код,
    цепочка останавливается (следующие шаги не запускаются), exit code шага
    пробрасывается наружу.
    """
    nodes = args.nodes
    raw = args.raw
    if not nodes:
        root = _node_io.require_spine_root()
        nodes = os.path.join(root, 'nodes')
        raw = raw or os.path.join(root, 'raw')
    raw = raw or 'raw'

    # 1) critic — детерминированный per-node аудит.
    critic_argv = [nodes, raw]
    if args.anchor_dump:
        critic_argv.append(args.anchor_dump)
    res = _run_tool('_critic_check.py', critic_argv)
    if res.returncode != 0:
        print('ingest: critic failed (exit %d) — aborting' % res.returncode,
              file=sys.stderr)
        sys.exit(res.returncode)

    # 2) crosslink — связать ноды по пересечению якорей.
    crosslink_argv = ['--apply', '--max', str(args.max)]
    if args.nodes:
        crosslink_argv = ['--folder', nodes] + crosslink_argv
    res = _run_tool('_crosslink.py', crosslink_argv)
    if res.returncode != 0:
        print('ingest: crosslink failed (exit %d) — aborting' % res.returncode,
              file=sys.stderr)
        sys.exit(res.returncode)

    # 3) audit — глобальный аудит качества (source/raw ratio, synonyms).
    fd, report = tempfile.mkstemp(prefix='spine_audit_', suffix='.txt')
    os.close(fd)
    try:
        res = _run_tool('_quality_audit.py',
                        ['--nodes', nodes, '--raw', raw, '--report', report])
    finally:
        try:
            os.remove(report)
        except OSError:
            pass
    if res.returncode != 0:
        print('ingest: audit failed (exit %d) — aborting' % res.returncode,
              file=sys.stderr)
        sys.exit(res.returncode)

    # 4) index — пересборка reverse_index.json + anchor canon.
    index_argv = ['--prune-anchors'] if args.prune_anchors else []
    res = _run_tool('_build_index.py', index_argv)
    if res.returncode != 0:
        print('ingest: index failed (exit %d)' % res.returncode, file=sys.stderr)
        sys.exit(res.returncode)


USAGE = 'usage: spine <init|index|wander|preflight|critic|ingest|mcp|doctor|audit|crosslink|hook|daemon|benchmark|embed> [args]'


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

    if cmd == 'ingest':
        p = argparse.ArgumentParser(prog='spine ingest',
                                    description='critic -> crosslink --apply -> audit -> index (fail-fast)')
        p.add_argument('--nodes', default=None, help='nodes dir (default: spine root nodes/)')
        p.add_argument('--raw', default=None, help='raw dir (default: raw)')
        p.add_argument('--anchor-dump', default=None, help='anchor dump json')
        p.add_argument('--max', type=int, default=3, help='max links per node')
        p.add_argument('--prune-anchors', action='store_true',
                       help='drop anchors with no remaining nodes on index rebuild')
        cmd_ingest(p.parse_args(rest))
        return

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

    sys.exit(_run_tool(script, rest).returncode)


if __name__ == '__main__':
    main()
