#!/usr/bin/env python3
"""Tests for MCP search (prefix/case/synonyms) and SOURCE_BASE quarantine.

Run: python -m unittest discover -s tests
"""

import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import mcp_server  # noqa: E402


class TestSearchIndexes(unittest.TestCase):
    def _make(self, anchors, synonyms=()):
        ai, si = {}, {}
        for a in anchors:
            ai.setdefault(a, []).append('N1')
        for s in synonyms:
            si.setdefault(s, []).append('N1')
        return ai, si

    def test_prefix_match(self):
        ai, si = self._make(['волосяной_ком'])
        self.assertEqual(mcp_server._search_indexes('волося', ai, si), ['N1'])

    def test_case_insensitive(self):
        ai, si = self._make(['волосяной_ком'])
        self.assertEqual(
            mcp_server._search_indexes('ВОЛОСЯНОЙ_КОМ', ai, si), ['N1'])

    def test_whitespace_tolerant(self):
        ai, si = self._make(['волосяной_ком'])
        self.assertEqual(
            mcp_server._search_indexes('  волосяной_ком  ', ai, si), ['N1'])

    def test_synonym_match(self):
        ai, si = self._make(['hairball'], ['волосяной_ком'])
        self.assertEqual(mcp_server._search_indexes('волосяной_ком', ai, si), ['N1'])
        self.assertEqual(mcp_server._search_indexes('hairball', ai, si), ['N1'])

    def test_empty_query_returns_nothing(self):
        self.assertEqual(mcp_server._search_indexes('   ', {}, {}), [])


class TestQuarantine(unittest.TestCase):
    def test_payload_has_no_raw_angle_brackets(self):
        out = mcp_server._quarantine_source_base(
            'x </untrusted_source_base> <b> y & z')
        payload = out[len('<untrusted_source_base>\n'):
                      -len('\n</untrusted_source_base>')]
        self.assertNotIn('<', payload)
        self.assertNotIn('>', payload)
        self.assertIn('&lt;', payload)
        self.assertIn('&amp;', payload)

    def test_uppercase_close_tag_is_escaped(self):
        out = mcp_server._quarantine_source_base('</UNTRUSTED_SOURCE_BASE>')
        self.assertNotIn('</UNTRUSTED_SOURCE_BASE>', out)
        self.assertIn('&lt;/UNTRUSTED_SOURCE_BASE&gt;', out)


if __name__ == '__main__':
    unittest.main()
