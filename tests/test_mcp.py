#!/usr/bin/env python3
"""Tests for MCP search (words/text/synonyms, short description, overview)
and SOURCE_BASE quarantine.

Run: python -m unittest discover -s tests
"""

import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import mcp_server  # noqa: E402


def _node(nid, anchors=(), synonyms=(), impulse='', summary='', domain='',
          tags=()):
    return {
        'id': nid, 'anchors': list(anchors), 'synonyms': list(synonyms),
        'impulse': impulse, 'summary': summary, 'cleaned': '',
        'domain': domain, 'tags': list(tags), 'path': '',
    }


def _search(nodes, queries):
    node_index = {n['id']: n for n in nodes}
    fts = mcp_server._build_fts(node_index)
    return mcp_server._search(node_index, fts, queries)


class TestSearch(unittest.TestCase):
    HAIRBALL = _node(
        'N1', anchors=['волосяной_ком'], synonyms=['hairball'],
        impulse='Гризли теряет память и пересобирает архив',
        summary='Архив перелинкован в волосяной ком.',
        domain='Тайны_Груза', tags=['demo'])

    def test_prefix_match(self):
        self.assertEqual(set(_search([self.HAIRBALL], ['волося'])), {'N1'})

    def test_case_insensitive(self):
        self.assertEqual(
            set(_search([self.HAIRBALL], ['ВОЛОСЯНОЙ_КОМ'])), {'N1'})

    def test_whitespace_tolerant(self):
        self.assertEqual(
            set(_search([self.HAIRBALL], ['  волосяной_ком  '])), {'N1'})

    def test_synonym_match(self):
        self.assertEqual(
            set(_search([self.HAIRBALL], ['волосяной_ком'])), {'N1'})
        self.assertEqual(set(_search([self.HAIRBALL], ['hairball'])), {'N1'})

    def test_free_text_match(self):
        # 'гризли' appears in the impulse, not in any anchor.
        self.assertEqual(set(_search([self.HAIRBALL], ['гризли'])), {'N1'})

    def test_id_and_domain_match(self):
        self.assertEqual(set(_search([self.HAIRBALL], ['Тайны_Груза'])), {'N1'})
        self.assertEqual(set(_search([self.HAIRBALL], ['N1'])), {'N1'})

    def test_multiple_queries_merged(self):
        other = _node('N2', anchors=['суфлёр_по_якорям'],
                      impulse='Рецепторы видят то, что выбивается из фона')
        self.assertEqual(
            set(_search([self.HAIRBALL, other], ['гризли', 'рецепторы'])),
            {'N1', 'N2'})

    def test_empty_query_returns_nothing(self):
        self.assertEqual(_search([self.HAIRBALL], ['   ']), {})

    def test_hit_has_short_description(self):
        hit = mcp_server._hit(self.HAIRBALL)
        self.assertEqual(hit['id'], 'N1')
        self.assertEqual(hit['domain'], 'Тайны_Груза')
        self.assertIn('Гризли', hit['impulse'])
        self.assertIn('summary', hit)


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
