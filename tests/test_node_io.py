#!/usr/bin/env python3
"""Tests for SPINE graph-root discovery (find_spine_root / require_spine_root).

Run: python -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _node_io  # noqa: E402


class TestFindSpineRoot(unittest.TestCase):
    def test_returns_graph_root_or_none(self):
        # The invariant that closes the site-packages bug: find_spine_root
        # must never return a directory that is not a real graph root.
        d = tempfile.mkdtemp()
        old = os.getcwd()
        os.chdir(d)
        try:
            old_env = os.environ.pop('SPINE_DIR', None)
            try:
                root = _node_io.find_spine_root()
            finally:
                if old_env is not None:
                    os.environ['SPINE_DIR'] = old_env
            self.assertTrue(
                root is None or (
                    os.path.isdir(os.path.join(root, 'nodes')) and
                    os.path.exists(os.path.join(root, 'reverse_index.json'))
                ),
                'find_spine_root returned a non-graph dir: %r' % root)
        finally:
            os.chdir(old)

    def test_spine_dir_env_wins(self):
        d = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            self.assertEqual(_node_io.find_spine_root(), os.path.abspath(d))


class TestRequireSpineRoot(unittest.TestCase):
    def test_exits_with_code_1_when_no_graph(self):
        with mock.patch('_node_io.find_spine_root', return_value=None):
            with self.assertRaises(SystemExit) as cm:
                _node_io.require_spine_root()
            self.assertEqual(cm.exception.code, 1)

    def test_returns_root_when_found(self):
        d = tempfile.mkdtemp()
        with mock.patch('_node_io.find_spine_root', return_value=d):
            self.assertEqual(_node_io.require_spine_root(), d)


if __name__ == '__main__':
    unittest.main()
