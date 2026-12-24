#!/usr/bin/env python3
"""Tests for the critic: sentence counting, summary limit, retention skip.

Run: python -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest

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


if __name__ == '__main__':
    unittest.main()
