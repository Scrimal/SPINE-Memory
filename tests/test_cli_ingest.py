#!/usr/bin/env python3
"""spine ingest — единый pipeline critic -> crosslink -> index.

Характеристика (GOTCHA_011): тест пишется ДО правки и ассертит
конкретное поведение (порядок шагов, fail-fast, exit-code), а не «не упало».
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import cli  # noqa: E402


def _run_ingest(argv):
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        with mock.patch.object(cli, 'subprocess') as sp:
            sp.run = mock.Mock()
            code = cli.main(argv)
    return code, sp.run, buf.getvalue()


class TestIngestOrchestration(unittest.TestCase):
    """Оркестрация шагов и fail-fast — через мок subprocess.run."""

    def _calls(self, sp_run):
        # run вызывается с одним позиционным списком: [python, path/to/script, ...]
        return [os.path.basename(c.args[0][1]) for c in sp_run.call_args_list]

    def _ok(self):
        r = mock.Mock()
        r.returncode = 0
        return r

    def test_happy_path_runs_full_chain(self):
        cli.subprocess.run = mock.Mock(return_value=self._ok())
        cli.cmd_ingest(SimpleNamespace(nodes='nodes', raw='raw', anchor_dump=None,
                                       max=3, prune_anchors=False))
        scripts = self._calls(cli.subprocess.run)
        self.assertEqual(scripts,
                         ['_critic_check.py', '_crosslink.py',
                          '_quality_audit.py', '_build_index.py'])

    def test_critic_fail_aborts_before_rest(self):
        bad = mock.Mock(); bad.returncode = 1
        cli.subprocess.run = mock.Mock(return_value=bad)
        with self.assertRaises(SystemExit) as cm:
            cli.cmd_ingest(SimpleNamespace(nodes='nodes', raw='raw', anchor_dump=None,
                                           max=3, prune_anchors=False))
        self.assertEqual(cm.exception.code, 1)
        self.assertEqual(self._calls(cli.subprocess.run), ['_critic_check.py'])

    def test_crosslink_fail_aborts_before_audit(self):
        ok = self._ok()
        bad = mock.Mock(); bad.returncode = 5
        cli.subprocess.run = mock.Mock(side_effect=[ok, bad])
        with self.assertRaises(SystemExit) as cm:
            cli.cmd_ingest(SimpleNamespace(nodes='nodes', raw='raw', anchor_dump=None,
                                           max=3, prune_anchors=False))
        self.assertEqual(cm.exception.code, 5)
        self.assertEqual(self._calls(cli.subprocess.run),
                         ['_critic_check.py', '_crosslink.py'])

    def test_audit_fail_aborts_before_index(self):
        ok = self._ok()
        bad = mock.Mock(); bad.returncode = 5
        cli.subprocess.run = mock.Mock(side_effect=[ok, ok, bad])
        with self.assertRaises(SystemExit) as cm:
            cli.cmd_ingest(SimpleNamespace(nodes='nodes', raw='raw', anchor_dump=None,
                                           max=3, prune_anchors=False))
        self.assertEqual(cm.exception.code, 5)
        self.assertEqual(self._calls(cli.subprocess.run),
                         ['_critic_check.py', '_crosslink.py', '_quality_audit.py'])


class TestIngestEndToEnd(unittest.TestCase):
    """Реальный happy path: init -> 2 валидные ноды -> ingest -> index есть."""

    NODE_A = """\
---
id: INGEST_A
type: spine_node
domain: Тест
hub: "[[Тест_Хаб]]"
vectors:
  - "тест::инджест"  # проверка pipeline
search_anchors:
  - тест_инджест
  - общий_якорь
  - проверка_пайплайн
chronology:
  roots: "[[NONE]]"
semantic_links: []
---

# IMPULSE
первая нода инджеста

# SUMMARY
Нода A для проверки pipeline. Связывается с B по общему якорю.

# CLEANED_DATA
- факт A1
- факт A2
- факт A3
- факт A4
- факт A5
- факт A6
- факт A7
- факт A8
- факт A9
- факт A10

# IMPACT
impact:
  strategic_weight: 0.5
  key_insight: |
    A

# SOURCE_BASE
сырьё A
---
"""

    NODE_B = """\
---
id: INGEST_B
type: spine_node
domain: Тест
hub: "[[Тест_Хаб]]"
vectors:
  - "тест::инджест"  # проверка pipeline
search_anchors:
  - тест_инджест
  - общий_якорь
  - проверка_пайплайн
chronology:
  roots: "[[NONE]]"
semantic_links: []
---

# IMPULSE
вторая нода инджеста

# SUMMARY
Нода B для проверки pipeline. Связывается с A по общему якорю.

# CLEANED_DATA
- факт B1
- факт B2
- факт B3
- факт B4
- факт B5
- факт B6
- факт B7
- факт B8
- факт B9
- факт B10

# IMPACT
impact:
  strategic_weight: 0.5
  key_insight: |
    B

# SOURCE_BASE
сырьё B
---
"""

    def test_ingest_builds_index_and_links(self):
        d = tempfile.mkdtemp()
        cli.cmd_init(SimpleNamespace(dir=d, preset='general', force=False))
        nodes = os.path.join(d, '.spine', 'nodes')
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write(self.NODE_A)
        with open(os.path.join(nodes, 'B.md'), 'w', encoding='utf-8') as f:
            f.write(self.NODE_B)

        cwd = os.getcwd()
        os.chdir(d)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(buf):
                cli.cmd_ingest(SimpleNamespace(nodes=None, raw=None,
                                               anchor_dump=None, max=3,
                                               prune_anchors=False))
        finally:
            os.chdir(cwd)

        index_path = os.path.join(d, '.spine', 'reverse_index.json')
        self.assertTrue(os.path.exists(index_path), 'ingest должен собрать index')
        with open(index_path, encoding='utf-8') as f:
            import json
            data = json.load(f)
        self.assertIn('INGEST_A', data['forward'])
        self.assertIn('INGEST_B', data['forward'])


if __name__ == '__main__':
    unittest.main()
