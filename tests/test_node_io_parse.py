#!/usr/bin/env python3
"""Tier-1 tests for the node body parser (parse_body, extract_section, read_node).

These close the biggest coverage gap in the canonical module. Every test
asserts a concrete behaviour (exact string / value / None), never just
"does not crash".
"""

import datetime
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _node_io  # noqa: E402


class TestExtractSection(unittest.TestCase):
    def test_extracts_simple_section(self):
        body = "# IMPULSE\nsome text\n\n# SUMMARY\nsummary here"
        self.assertEqual(_node_io.extract_section(body, 'IMPULSE'), 'some text')

    def test_returns_empty_when_marker_missing(self):
        body = "# SUMMARY\nno impulse"
        self.assertEqual(_node_io.extract_section(body, 'IMPULSE'), '')

    def test_regular_section_stops_at_next_h1(self):
        body = "# SUMMARY\nline1\n# CLEANED_DATA\nline2"
        self.assertEqual(_node_io.extract_section(body, 'SUMMARY'), 'line1')

    def test_regular_section_stops_at_standalone_separator(self):
        body = "# CLEANED_DATA\nline1\n---\n# IMPACT\nline2"
        self.assertEqual(_node_io.extract_section(body, 'CLEANED_DATA'), 'line1')

    def test_source_base_keeps_inner_hash_comment_lines(self):
        body = (
            "# SOURCE_BASE\n"
            "raw line\n"
            "# this is a comment inside raw\n"
            "keep going\n"
            "---"
        )
        out = _node_io.extract_section(body, 'SOURCE_BASE')
        self.assertIn('raw line', out)
        self.assertIn('# this is a comment inside raw', out)
        self.assertIn('keep going', out)

    def test_source_base_stops_at_semantic_links_h2(self):
        body = "# SOURCE_BASE\nraw\n## SEMANTIC_LINKS\n- [[X]]"
        self.assertEqual(_node_io.extract_section(body, 'SOURCE_BASE'), 'raw')

    def test_source_base_stops_only_at_final_separator(self):
        body = "# SOURCE_BASE\nraw1\n---\nraw2\n---"
        out = _node_io.extract_section(body, 'SOURCE_BASE')
        self.assertIn('raw1', out)
        self.assertIn('raw2', out)
        self.assertFalse(out.rstrip().endswith('---'))


class TestParseBody(unittest.TestCase):
    def test_splits_all_sections(self):
        body = (
            "# IMPULSE\nimp\n"
            "# SUMMARY\nsumm\n"
            "# CLEANED_DATA\nclean\n"
            "# IMPACT\nimpact\n"
            "# SOURCE_BASE\nsrc"
        )
        secs = _node_io.parse_body(body)
        self.assertEqual(secs['impulse'], 'imp')
        self.assertEqual(secs['summary'], 'summ')
        self.assertEqual(secs['cleaned_data'], 'clean')
        self.assertEqual(secs['impact'], 'impact')
        self.assertEqual(secs['source_base'], 'src')

    def test_empty_body_yields_empty_strings(self):
        secs = _node_io.parse_body('')
        self.assertEqual(secs['impulse'], '')
        self.assertEqual(secs['summary'], '')

    def test_extracts_semantic_and_embed_links(self):
        body = (
            "# SUMMARY\ns\n"
            "## SEMANTIC_LINKS\n- [[TARGET_A]]\n- [[TARGET_B]]\n"
            "## EMBED_LINKS\n- [[E1]]"
        )
        secs = _node_io.parse_body(body)
        self.assertEqual(secs['semantic_links_body'], ['TARGET_A', 'TARGET_B'])
        self.assertEqual(secs['embed_links'], ['E1'])


class TestParseFrontmatter(unittest.TestCase):
    def test_block_map_chronology(self):
        fm = ('id: X\n'
              'chronology:\n'
              '  roots: "[[A]]"\n'
              '  after: "[[B]]"')
        d = _node_io.parse_frontmatter(fm)
        self.assertEqual(d['chronology'], {'roots': '[[A]]', 'after': '[[B]]'})

    def test_scalar_strips_trailing_comment(self):
        d = _node_io.parse_frontmatter('id: X\ndomain: test # comment')
        self.assertEqual(d['domain'], 'test')

    def test_schema_version_gate_warns(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            _node_io.parse_frontmatter('id: X\nschema_version: 3')
        self.assertIn('schema_version', buf.getvalue())

    def test_schema_version_default_is_silent(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            _node_io.parse_frontmatter('id: X')
        self.assertEqual(buf.getvalue(), '')


class _TempNodeMixin:
    def _write(self, content):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'NODE.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        return p


class TestAddSemanticLink(_TempNodeMixin, unittest.TestCase):
    def test_returns_false_without_frontmatter(self):
        p = self._write("no frontmatter\njust text")
        self.assertFalse(_node_io.add_semantic_link(p, 'TARGET', 'why'))

    def test_returns_false_when_target_present(self):
        p = self._write(
            "---\nid: X\nsemantic_links:\n  - \"[[TARGET]]::old\"\n---\n# S\ns"
        )
        self.assertFalse(_node_io.add_semantic_link(p, 'TARGET', 'why'))

    def test_add_link_to_missing_field(self):
        p = self._write("---\nid: X\n---\n# SUMMARY\ns")
        self.assertTrue(_node_io.add_semantic_link(p, 'TARGET', 'why'))
        d = _node_io.read_node(p)
        self.assertIn('TARGET', d['semantic_links'])

    def test_add_link_clears_empty_inline_list(self):
        p = self._write("---\nid: X\nsemantic_links: []\n---\n# SUMMARY\ns")
        self.assertTrue(_node_io.add_semantic_link(p, 'TARGET', 'why'))
        d = _node_io.read_node(p)
        self.assertIn('TARGET', d['semantic_links'])
        with open(p, encoding='utf-8') as f:
            content = f.read()
        self.assertNotIn('semantic_links: []', content)

    def test_reason_with_backreference_is_safe(self):
        p = self._write("---\nid: X\n---\n# SUMMARY\ns")
        self.assertTrue(_node_io.add_semantic_link(p, 'TARGET', r'uses \1 backref'))
        d = _node_io.read_node(p)
        self.assertIn('TARGET', d['semantic_links'])


class TestReadNode(_TempNodeMixin, unittest.TestCase):

    def test_returns_none_without_frontmatter(self):
        p = self._write("no frontmatter here\njust text")
        self.assertIsNone(_node_io.read_node(p))

    def test_reads_full_node(self):
        p = self._write(
            "---\n"
            "id: NODE_001\n"
            "tags: [a, b]\n"
            "domain: test\n"
            "synonyms: [foo]\n"
            "---\n"
            "# IMPULSE\nimpulse text\n"
            "# SUMMARY\nsummary text\n"
            "# IMPACT\nstrategic_weight: 3.5\n"
        )
        d = _node_io.read_node(p)
        self.assertEqual(d['id'], 'NODE_001')
        self.assertEqual(d['tags'], ['a', 'b'])
        self.assertEqual(d['domain'], 'test')
        self.assertEqual(d['synonyms'], ['foo'])
        self.assertEqual(d['impulse'], 'impulse text')
        self.assertEqual(d['summary'], 'summary text')
        self.assertEqual(d['strategic_weight'], 3.5)

    def test_strategic_weight_missing_is_none(self):
        p = self._write("---\nid: X\n---\n# SUMMARY\ns\n# IMPACT\nno weight")
        self.assertIsNone(_node_io.read_node(p)['strategic_weight'])

    def test_timestamp_priority_last_accessed_over_updated(self):
        p = self._write(
            "---\nid: X\ncreated: 2020-01-01\nupdated: 2021-01-01\n"
            "last_accessed: 2022-01-01\n---\n# SUMMARY\ns"
        )
        d = _node_io.read_node(p)
        self.assertEqual(
            d['timestamp'], datetime.datetime(2022, 1, 1).timestamp())

    def test_semantic_links_merge_yaml_and_body(self):
        p = self._write(
            "---\nid: X\nsemantic_links:\n  - \"[[YAML_LINK]]::reason\"\n---\n"
            "# SUMMARY\ns\n## SEMANTIC_LINKS\n- [[BODY_LINK]]\n"
        )
        d = _node_io.read_node(p)
        self.assertIn('YAML_LINK', d['semantic_links'])
        self.assertIn('BODY_LINK', d['semantic_links'])

    def test_legacy_impulse_from_frontmatter(self):
        p = self._write(
            "---\nid: X\nimpulse: |\n  legacy impulse here\n---\n# SUMMARY\ns\n"
        )
        d = _node_io.read_node(p)
        self.assertEqual(d['impulse'], 'legacy impulse here')


if __name__ == '__main__':
    unittest.main()
