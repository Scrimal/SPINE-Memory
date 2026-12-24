#!/usr/bin/env python3
"""Integration tests for night_daemon.main() and spine_preflight.main().

These two modules had the largest remaining coverage gaps; the tests exercise
the real command paths against temp graphs.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import night_daemon  # noqa: E402
import spine_preflight  # noqa: E402


class TestNightDaemonMain(unittest.TestCase):
    def _write_node(self, nodes, name, content):
        os.makedirs(nodes, exist_ok=True)
        with open(os.path.join(nodes, name), 'w', encoding='utf-8') as f:
            f.write(content)

    def test_main_generates_thoughts(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        self._write_node(nodes, 'A.md',
                         '---\nid: A\nstatus: active\n---\n'
                         '# IMPULSE\nimpulse here\n# SUMMARY\nsummary\n')
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['daemon']):
                night_daemon.main()
        thoughts = os.path.join(d, 'thoughts')
        md = [f for f in os.listdir(thoughts) if f.endswith('.md')]
        self.assertEqual(len(md), 1)
        content = open(os.path.join(thoughts, md[0]), encoding='utf-8').read()
        self.assertIn('impulse here', content)

    def test_main_with_todo_file(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        self._write_node(nodes, 'A.md', '---\nid: A\n---\n# IMPULSE\ni\n')
        todo = os.path.join(d, 'todo.md')
        with open(todo, 'w', encoding='utf-8') as f:
            f.write('- do the thing\n- another task\n')
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv',
                                   ['daemon', '--todo-file', todo]):
                night_daemon.main()
        thoughts = os.path.join(d, 'thoughts')
        md = [f for f in os.listdir(thoughts) if f.endswith('.md')][0]
        content = open(os.path.join(thoughts, md), encoding='utf-8').read()
        self.assertIn('do the thing', content)

    def test_load_all_skips_missing_folder(self):
        self.assertEqual(night_daemon.load_all(['/nonexistent/folder']), {})


class TestSpinePreflightMain(unittest.TestCase):
    def _graph(self, d):
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: NODE_A\n---\n# IMPULSE\nimpulse text\n')
        idx = os.path.join(d, 'reverse_index.json')
        with open(idx, 'w', encoding='utf-8') as f:
            json.dump({'code_index': {'src/a.py': ['NODE_A']}}, f)
        return idx, nodes

    def test_main_matches_files(self):
        d = tempfile.mkdtemp()
        idx, nodes = self._graph(d)
        with mock.patch.object(sys, 'argv',
                               ['preflight', '--index', idx, '--nodes', nodes,
                                '--files', 'src/a.py']):
            spine_preflight.main()  # should print NODE_A: impulse text

    def test_main_no_files_returns_silently(self):
        d = tempfile.mkdtemp()
        idx, nodes = self._graph(d)
        with mock.patch.object(sys, 'argv',
                               ['preflight', '--index', idx, '--nodes', nodes]):
            spine_preflight.main()  # no --files, no --repo -> "no changed files"

    def test_load_code_index(self):
        d = tempfile.mkdtemp()
        idx = os.path.join(d, 'reverse_index.json')
        with open(idx, 'w', encoding='utf-8') as f:
            json.dump({'code_index': {'a.py': ['X'], 'b.py': ['Y']}}, f)
        ci = spine_preflight.load_code_index(idx)
        self.assertEqual(ci, {'a.py': ['X'], 'b.py': ['Y']})

    def test_load_code_index_missing_key(self):
        d = tempfile.mkdtemp()
        idx = os.path.join(d, 'reverse_index.json')
        with open(idx, 'w', encoding='utf-8') as f:
            json.dump({'forward': {}}, f)
        self.assertEqual(spine_preflight.load_code_index(idx), {})


if __name__ == '__main__':
    unittest.main()
