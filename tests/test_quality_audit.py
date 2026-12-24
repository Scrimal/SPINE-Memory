#!/usr/bin/env python3
"""Tests for the quality audit's SRC/RAW retention accounting.

Run: python -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _quality_audit  # noqa: E402


class TestQualityAuditSrcPct(unittest.TestCase):
    def _write(self, content):
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        return p

    def test_src_pct_none_without_raw_ref(self):
        content = ('---\nid: T001\ndomain: X\nsearch_anchors:\n  - ааа_ббб\n'
                   '---\n# IMPULSE\nимп\n\n# SOURCE_BASE\nсырой текст\n---\n')
        p = self._write(content)
        d = tempfile.mkdtemp()
        r = _quality_audit.read_node(p, d)
        self.assertIsNone(r['src_pct'])

    def test_src_pct_measured_with_raw(self):
        content = ('---\nid: T001\ndomain: X\nchronology:\n  roots: "[[U001]]"\n'
                   'search_anchors:\n  - ааа_ббб\n---\n# IMPULSE\nимп\n\n'
                   '# SOURCE_BASE\nсырой текст тут\n---\n')
        p = self._write(content)
        d = tempfile.mkdtemp()
        with open(os.path.join(d, 'U001.md'), 'w', encoding='utf-8') as f:
            f.write('x' * 100)
        r = _quality_audit.read_node(p, d)
        self.assertIsNotNone(r['src_pct'])
        self.assertGreater(r['src_pct'], 0)


if __name__ == '__main__':
    unittest.main()
