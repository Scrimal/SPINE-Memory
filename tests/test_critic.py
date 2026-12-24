#!/usr/bin/env python3
"""Tests for the critic: sentence counting, summary limit, retention skip.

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
import _critic_check  # noqa: E402


class TestSentenceCounter(unittest.TestCase):
    def test_bullet_list_counts_as_sentences(self):
        self.assertEqual(_node_io.sentence_counter('- a\n- b\n- c'), 3)

    def test_numbered_list_counts(self):
        self.assertEqual(_node_io.sentence_counter('1. a\n2. b\n3. c'), 3)

    def test_plain_sentences(self):
        self.assertEqual(_node_io.sentence_counter('One. Two. Three.'), 3)

    def test_empty(self):
        self.assertEqual(_node_io.sentence_counter(''), 0)


class TestCriticSummaryLimit(unittest.TestCase):
    def test_summary_limit_is_5(self):
        self.assertEqual(_critic_check.SUMMARY_LIMIT, 5)


class TestCriticRetentionSkip(unittest.TestCase):
    def test_node_without_raw_ref_flags_skip(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'T1.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('---\nid: T1\ndomain: X\nsearch_anchors:\n  - ааа_ббб\n'
                    '---\n# IMPULSE\nимп\n\n# SUMMARY\nКратко. Ещё.\n\n'
                    '# SOURCE_BASE\nraw\n---\n')
        r = _critic_check.check_node(p, d, set())
        self.assertTrue(r['skipped_retention'])
        self.assertFalse(r['fails'])


class TestCheckNodeBranches(unittest.TestCase):
    def _write(self, d, name, content):
        p = os.path.join(d, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        return p

    def test_impulse_too_many_lines(self):
        d = tempfile.mkdtemp()
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [ааа_ббб]\n---\n'
                        '# IMPULSE\nline1\nline2\nline3\n'
                        '# SUMMARY\nOne. Two.\n')
        r = _critic_check.check_node(p, d, set())
        self.assertTrue(any(f.startswith('IMPULSE') for f in r['fails']))

    def test_source_retention_below_min(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, 'U001.md'), 'w', encoding='utf-8') as f:
            f.write('x' * 1000)
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [ааа_ббб]\n'
                        'chronology:\n  roots: "[[U001]]"\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n'
                        '# SOURCE_BASE\nshort source\n')
        r = _critic_check.check_node(p, d, set())
        self.assertFalse(r['skipped_retention'])
        self.assertTrue(any(f.startswith('SOURCE') for f in r['fails']))

    def test_source_retention_above_min_passes(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, 'U001.md'), 'w', encoding='utf-8') as f:
            f.write('short source')
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [ааа_ббб]\n'
                        'chronology:\n  roots: "[[U001]]"\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n'
                        '# SOURCE_BASE\nshort source\n')
        r = _critic_check.check_node(p, d, set())
        self.assertFalse(r['skipped_retention'])
        self.assertFalse(any(f.startswith('SOURCE') for f in r['fails']))

    def test_anchors_bad_format(self):
        d = tempfile.mkdtemp()
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [bad]\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n')
        r = _critic_check.check_node(p, d, set())
        self.assertTrue(any(f.startswith('ANCHORS') for f in r['fails']))

    def test_vectors_without_comment(self):
        d = tempfile.mkdtemp()
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [ааа_ббб]\n'
                        'vectors:\n  - "домен::вектор"\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n')
        r = _critic_check.check_node(p, d, set())
        self.assertTrue(any(f.startswith('VECTORS') for f in r['fails']))

    def test_yaml_bare_anchors(self):
        d = tempfile.mkdtemp()
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors:\n  - "[[X]]"\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n')
        r = _critic_check.check_node(p, d, set())
        self.assertTrue(any(f.startswith('YAML') for f in r['fails']))

    def test_secret_warns_but_not_fails(self):
        import io
        from contextlib import redirect_stderr
        d = tempfile.mkdtemp()
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [ааа_ббб]\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n'
                        '# SOURCE_BASE\nsk-proj-abcdefghijklmnopqrst\n')
        buf = io.StringIO()
        with redirect_stderr(buf):
            r = _critic_check.check_node(p, d, set())
        self.assertIn('secret', buf.getvalue())
        self.assertFalse(r['fails'])


    def test_vectors_no_double_colon_returns_zero(self):
        content = "vectors:\n  - plain text\n"
        self.assertEqual(_critic_check._vectors_without_comment(content), 0)

    def test_anchor_in_canon_skips_fail(self):
        d = tempfile.mkdtemp()
        p = self._write(d, 'X.md',
                        '---\nid: X\nsearch_anchors: [ааа_ббб]\n---\n'
                        '# IMPULSE\none\n# SUMMARY\nOne. Two.\n')
        r = _critic_check.check_node(p, d, {'ааа_ббб'})
        self.assertFalse(any(f.startswith('ANCHORS') for f in r['fails']))

    def test_main_text_mode_exits_0_on_pass(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        raw = os.path.join(d, 'raw')
        os.makedirs(nodes)
        os.makedirs(raw)
        self._write(nodes, 'X.md',
                    '---\nid: X\nsearch_anchors: [ааа_ббб]\n---\n'
                    '# IMPULSE\none\n# SUMMARY\nOne. Two.\n')
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['critic', nodes, raw]):
                with self.assertRaises(SystemExit) as cm:
                    _critic_check.main()
                self.assertEqual(cm.exception.code, 0)

    def test_main_nodes_dir_not_found_exits_1(self):
        with mock.patch.object(sys, 'argv',
                               ['critic', '/nonexistent/nodes', '/nonexistent/raw']):
            with self.assertRaises(SystemExit) as cm:
                _critic_check.main()
            self.assertEqual(cm.exception.code, 1)


if __name__ == '__main__':
    unittest.main()
