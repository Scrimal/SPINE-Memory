#!/usr/bin/env python3
"""Tier-1 tests for the index builder (_build_index).

Focuses on the pure, load-bearing helpers that had near-zero coverage:
invert(), _code_ref_path(), and the cache contract (_fingerprint / _load_cache).
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _build_index  # noqa: E402


class TestInvert(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(_build_index.invert({}), {})

    def test_basic_inversion(self):
        forward = {'A': ['B', 'C'], 'B': ['C']}
        rev = _build_index.invert(forward)
        self.assertEqual(rev['C'], ['A', 'B'])
        self.assertEqual(rev['B'], ['A'])

    def test_deduplicates_and_sorts_targets(self):
        forward = {'A': ['C', 'B', 'C'], 'B': ['C']}
        rev = _build_index.invert(forward)
        self.assertEqual(rev['C'], ['A', 'B'])


class TestCodeRefPath(unittest.TestCase):
    def test_python_style(self):
        self.assertEqual(
            _build_index._code_ref_path('src/a.py::fn@commit'), 'src/a.py')

    def test_cpp_method_maxsplit(self):
        # '::' inside a C++ method name must not split the path off.
        self.assertEqual(
            _build_index._code_ref_path('file.cpp::Class::method@c0ffee'),
            'file.cpp')

    def test_no_commit(self):
        self.assertEqual(
            _build_index._code_ref_path('src/b.py::fn'), 'src/b.py')

    def test_strips_whitespace(self):
        self.assertEqual(
            _build_index._code_ref_path('  path.py::fn  '), 'path.py')


class TestCacheContract(unittest.TestCase):
    def test_fingerprint_fields(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'f.txt')
        with open(p, 'wb') as f:
            f.write(b'hello')
        fp = _build_index._fingerprint(p)
        self.assertEqual(fp['size'], 5)
        self.assertEqual(len(fp['hash']), 12)
        self.assertIn('mtime_ns', fp)

    def test_load_cache_missing_returns_default(self):
        d = tempfile.mkdtemp()
        c = _build_index._load_cache(os.path.join(d, 'nope.json'))
        self.assertEqual(c['cache_version'], 1)
        self.assertEqual(c['files'], {})

    def test_load_cache_drops_legacy_list_entries(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'cache.json')
        with open(p, 'w') as f:
            json.dump({
                'cache_version': 1,
                'files': {
                    'legacy.md': [123, 45, 'abc'],
                    'modern.md': {'mtime_ns': 1, 'size': 2, 'hash': 'abc', 'meta': {}},
                },
            }, f)
        c = _build_index._load_cache(p)
        self.assertNotIn('legacy.md', c['files'])
        self.assertIn('modern.md', c['files'])

    def test_load_cache_rejects_wrong_version(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'cache.json')
        with open(p, 'w') as f:
            json.dump({'cache_version': 999, 'files': {}}, f)
        c = _build_index._load_cache(p)
        self.assertEqual(c['files'], {})


class TestMainBuildIndex(unittest.TestCase):
    """Integration: main() builds forward/reverse + embed + anchor canon."""

    def _node(self, nodes_dir, name, content):
        with open(os.path.join(nodes_dir, name), 'w', encoding='utf-8') as f:
            f.write(content)

    def test_main_builds_full_index(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        self._node(nodes, 'A.md',
                   '---\nid: A\nsearch_anchors: [alpha]\n'
                   'semantic_links:\n  - "[[B]]::reason"\n---\n'
                   '# SUMMARY\ns\n## EMBED_LINKS\n- [[C]]\n')
        self._node(nodes, 'B.md', '---\nid: B\n---\n# SUMMARY\ns\n')

        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['_build_index.py']):
                _build_index.main()

        ri = json.load(open(os.path.join(d, 'reverse_index.json'), encoding='utf-8'))
        self.assertEqual(ri['forward'], {'A': ['B'], 'B': []})
        self.assertEqual(ri['embed_forward'], {'A': ['C'], 'B': []})
        self.assertEqual(ri['reverse'], {'B': ['A']})
        self.assertEqual(ri['embed_reverse'], {'C': ['A']})

        ad = json.load(open(os.path.join(d, 'anchors', 'anchor_dump.json'), encoding='utf-8'))
        self.assertEqual(ad['alpha'], ['A'])

    def test_main_prune_anchors_drops_empty(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        self._node(nodes, 'A.md', '---\nid: A\nsearch_anchors: [keepme]\n---\n# S\ns')
        # seed an anchor with no live node
        ad_dir = os.path.join(d, 'anchors')
        os.makedirs(ad_dir)
        with open(os.path.join(ad_dir, 'anchor_dump.json'), 'w') as f:
            json.dump({'stale': ['GONE'], 'keepme': []}, f)

        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['_build_index.py', '--prune-anchors']):
                _build_index.main()

        ad = json.load(open(os.path.join(d, 'anchors', 'anchor_dump.json'), encoding='utf-8'))
        self.assertNotIn('stale', ad)
        self.assertEqual(ad['keepme'], ['A'])

    def test_main_is_reproducible(self):
        d = tempfile.mkdtemp()
        nodes = os.path.join(d, 'nodes')
        os.makedirs(nodes)
        self._node(nodes, 'A.md', '---\nid: A\n---\n# S\ns')
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['_build_index.py']):
                _build_index.main()
        first = open(os.path.join(d, 'reverse_index.json'), encoding='utf-8').read()
        # second run should be a no-op via cache and leave bytes identical
        with mock.patch.dict(os.environ, {'SPINE_DIR': d}):
            with mock.patch.object(sys, 'argv', ['_build_index.py']):
                _build_index.main()
        second = open(os.path.join(d, 'reverse_index.json'), encoding='utf-8').read()
        self.assertEqual(first, second)


if __name__ == '__main__':
    unittest.main()
