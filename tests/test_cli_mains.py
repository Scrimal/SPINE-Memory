#!/usr/bin/env python3
"""Integration tests for CLI ``main()`` entry points (anchor check, crosslink, hook).

These exercise the real end-to-end command paths with temp graphs, closing the
large uncovered blocks in the *main()* functions.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _check_anchors  # noqa: E402
import _crosslink  # noqa: E402
import _git_hook  # noqa: E402
import _wander  # noqa: E402
import cli  # noqa: E402


class TestCheckAnchorsMain(unittest.TestCase):
    def _write(self, d, name, content):
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        return p

    def test_valid_anchor_passes(self):
        d = tempfile.mkdtemp()
        node = self._write(d, 'N.md',
                           '---\nid: N\nsearch_anchors: [alpha_beta]\n---\n# S\ns\n')
        dump = self._write(d, 'dump.json', json.dumps({'alpha_beta': ['N']}))
        with mock.patch.object(sys, 'argv', ['check', node, '--dump', dump]):
            with self.assertRaises(SystemExit) as cm:
                _check_anchors.main()
            self.assertEqual(cm.exception.code, 0)

    def test_no_anchors_exits_2(self):
        d = tempfile.mkdtemp()
        node = self._write(d, 'N.md', '---\nid: N\n---\n# S\ns\n')
        dump = os.path.join(d, 'dump.json')
        with mock.patch.object(sys, 'argv', ['check', node, '--dump', dump]):
            with self.assertRaises(SystemExit) as cm:
                _check_anchors.main()
            self.assertEqual(cm.exception.code, 2)

    def test_new_anchor_is_reported(self):
        d = tempfile.mkdtemp()
        node = self._write(d, 'N.md',
                           '---\nid: N\nsearch_anchors: [brand_new]\n---\n# S\ns\n')
        dump = self._write(d, 'dump.json', json.dumps({'other_key': ['X']}))
        with mock.patch.object(sys, 'argv', ['check', node, '--dump', dump]):
            with self.assertRaises(SystemExit) as cm:
                _check_anchors.main()
            self.assertEqual(cm.exception.code, 1)


class TestCrosslinkMain(unittest.TestCase):
    def test_dry_run_finds_pairs(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: A\nsearch_anchors: [alpha_beta, gamma_delta]\n---\n# S\ns\n')
        with open(os.path.join(nodes, 'B.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: B\nsearch_anchors: [alpha_beta, gamma_delta]\n---\n# S\ns\n')
        with mock.patch.object(sys, 'argv', ['crosslink', '--folder', nodes]):
            _crosslink.main()  # dry run, no write

    def test_apply_writes_links(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: A\nsearch_anchors: [alpha_beta, gamma_delta]\n---\n# S\ns\n')
        with open(os.path.join(nodes, 'B.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: B\nsearch_anchors: [alpha_beta, gamma_delta]\n---\n# S\ns\n')
        with mock.patch.object(sys, 'argv',
                               ['crosslink', '--folder', nodes, '--apply']):
            _crosslink.main()
        content = open(os.path.join(nodes, 'A.md'), encoding='utf-8').read()
        self.assertIn('[[B]]', content)


class TestCliDoctor(unittest.TestCase):
    def test_cmd_doctor_ok(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            self.assertEqual(cli.cmd_doctor(), 0)

    def test_main_doctor(self):
        d = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['spine', 'doctor']):
                with self.assertRaises(SystemExit) as cm:
                    cli.main()
                self.assertEqual(cm.exception.code, 0)


class TestWanderMain(unittest.TestCase):
    def test_main_walks_graph(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: A\nsemantic_links:\n  - "[[B]]::r"\n---\n# IMPULSE\na\n')
        with open(os.path.join(nodes, 'B.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: B\n---\n# IMPULSE\nb\n')
        with mock.patch.object(sys, 'argv',
                               ['wander', '--from', 'A', '--hops', '1',
                                '--folder', nodes]):
            _wander.main()


class TestGitHookMain(unittest.TestCase):
    def test_scaffold_gotcha_node(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv',
                                   ['hook', '--kind', 'gotcha',
                                    '--title', 'Test gotcha',
                                    '--body', 'some body']):
                _git_hook.main()
        temp_dir = os.path.join(d, 'temp')
        files = os.listdir(temp_dir)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith('.md'))
        content = open(os.path.join(temp_dir, files[0]), encoding='utf-8').read()
        self.assertIn('Test gotcha', content)

    def test_title_secret_is_scrubbed(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv',
                                   ['hook', '--kind', 'gotcha',
                                    '--title', 'OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrst']):
                _git_hook.main()
        temp_dir = os.path.join(d, 'temp')
        content = open(os.path.join(temp_dir, os.listdir(temp_dir)[0]),
                       encoding='utf-8').read()
        self.assertNotIn('sk-proj-abcdefghijklmnopqrst', content)
        self.assertIn('REDACTED', content)


if __name__ == '__main__':
    unittest.main()
