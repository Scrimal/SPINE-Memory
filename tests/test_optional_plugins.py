#!/usr/bin/env python3
"""Tests for the optional plugins (_embed_links, benchmark_tokens).

These are NOT core: the agent never computes vectors (an external GPU worker
does) and token counting is local (tiktoken if installed, else chars/4). We
test the *storage/counting logic* — not the external computation.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _embed_links  # noqa: E402
import benchmark_tokens  # noqa: E402


class TestInjectEmbedLinks(unittest.TestCase):
    def test_inject_into_node_without_section(self):
        content = "---\nid: A\n---\n# SUMMARY\ns\n"
        out = _embed_links.inject_embed_links(content, [['B', 0.9], ['C', 0.5]])
        self.assertIn('## EMBED_LINKS', out)
        self.assertIn('- [[B]] (0.900)', out)
        self.assertIn('- [[C]] (0.500)', out)

    def test_inject_replaces_existing_section(self):
        content = ("---\nid: A\n---\n# SUMMARY\ns\n"
                   "## EMBED_LINKS\n- [[OLD]] (0.500)\n")
        out = _embed_links.inject_embed_links(content, [['NEW', 1.0]])
        self.assertIn('- [[NEW]] (1.000)', out)
        self.assertNotIn('OLD', out)

    def test_node_ending_with_separator_keeps_it_last(self):
        content = "---\nid: A\n---\n# SUMMARY\ns\n---\n"
        out = _embed_links.inject_embed_links(content, [['B', 0.8]])
        self.assertIn('## EMBED_LINKS', out)
        self.assertTrue(out.rstrip().endswith('---'))


class TestEmbedLinksMain(unittest.TestCase):
    def test_main_injects_into_nodes(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: A\n---\n# S\ns\n')
        inp = os.path.join(d, 'links.json')
        with open(inp, 'w', encoding='utf-8') as f:
            json.dump({'A': [['B', 0.9]]}, f)
        with mock.patch.object(sys, 'argv',
                               ['embed', '--input', inp, '--folder', nodes]):
            _embed_links.main()
        content = open(os.path.join(nodes, 'A.md'), encoding='utf-8').read()
        self.assertIn('- [[B]] (0.900)', content)

    def test_main_skips_node_with_empty_links(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        with open(os.path.join(nodes, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: A\n---\n# S\ns\n')
        inp = os.path.join(d, 'links.json')
        with open(inp, 'w', encoding='utf-8') as f:
            json.dump({'A': []}, f)
        with mock.patch.object(sys, 'argv',
                               ['embed', '--input', inp, '--folder', nodes]):
            _embed_links.main()
        content = open(os.path.join(nodes, 'A.md'), encoding='utf-8').read()
        self.assertNotIn('## EMBED_LINKS', content)


class TestCountTokens(unittest.TestCase):
    def test_returns_positive_int_for_nonempty(self):
        n = benchmark_tokens.count_tokens('hello world')
        self.assertIsInstance(n, int)
        self.assertGreater(n, 0)

    def test_monotonic_in_length(self):
        short = benchmark_tokens.count_tokens('a' * 10)
        long = benchmark_tokens.count_tokens('a' * 1000)
        self.assertGreater(long, short)


class TestBenchmarkTokensMain(unittest.TestCase):
    def test_main_reports_savings(self):
        d = tempfile.mkdtemp()
        raw = os.path.join(d, 'raw')
        nodes = os.path.join(d, 'nodes')
        os.makedirs(raw)
        os.makedirs(nodes)
        with open(os.path.join(raw, 'raw_001.md'), 'w', encoding='utf-8') as f:
            f.write('x' * 400)  # long raw chunk
        with open(os.path.join(nodes, 'NODE_001.md'), 'w', encoding='utf-8') as f:
            f.write('---\nid: NODE_001\n---\n'
                    '# IMPULSE\nshort\n# SUMMARY\nbrief\n# CLEANED_DATA\nsmall\n')
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['benchmark']):
                benchmark_tokens.main()  # should print TOTAL + AVERAGE SAVING

    def test_main_no_raw_dir_returns(self):
        d = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['benchmark']):
                benchmark_tokens.main()  # raw dir not found -> return


if __name__ == '__main__':
    unittest.main()
