#!/usr/bin/env python3
"""Smoke tests for SPINE-Memory core (stdlib unittest, no pytest).

Run:
  python -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

try:
    from spine_memory import _node_io
except ImportError:
    import _node_io

NODES = os.path.join(BASE, 'nodes')


class TestReadNode(unittest.TestCase):
    def test_read_kedr_001(self):
        d = _node_io.read_node(os.path.join(NODES, 'KEDR_001.md'))
        self.assertIsNotNone(d)
        self.assertEqual(d['id'], 'KEDR_001')
        self.assertEqual(d['domain'], 'Связь')
        self.assertGreaterEqual(len(d['search_anchors']), 3)
        self.assertIn('KEDR_002', d['semantic_links'])
        self.assertTrue(d['source_base'])

    def test_parse_inline_and_block_lists(self):
        self.assertEqual(_node_io.parse_list('[a, b, c]'), ['a', 'b', 'c'])
        self.assertEqual(_node_io.parse_list('- a\n- b\n'), ['a', 'b'])


class TestAddSemanticLink(unittest.TestCase):
    def _write(self, content):
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        return p

    def test_add_to_node_without_field(self):
        # Regression: a node with NO semantic_links must not get a
        # leading-space ' semantic_links:' (it would become nested YAML and
        # unreadable by the top-level key parser).
        content = ('---\nid: T1\ndomain: X\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n'
                   '# IMPULSE\nimp\n\n# SOURCE_BASE\nraw\n')
        p = self._write(content)
        try:
            self.assertTrue(_node_io.add_semantic_link(p, 'T2', 'reason'))
            with open(p, 'r', encoding='utf-8') as f:
                out = f.read()
            self.assertNotIn('\n semantic_links:', out)
            self.assertIn('\nsemantic_links:\n', out)
            d = _node_io.read_node(p)
            self.assertIn('T2', d['semantic_links'])
        finally:
            os.remove(p)

    def test_add_existing_link_is_noop(self):
        content = ('---\nid: T1\ndomain: X\nsemantic_links:\n'
                   '  - "[[T2]]::x"\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp\n')
        p = self._write(content)
        try:
            self.assertFalse(_node_io.add_semantic_link(p, 'T2', 'x'))
        finally:
            os.remove(p)


class TestSourceBaseProtection(unittest.TestCase):
    def test_source_base_not_truncated(self):
        # SOURCE_BASE must swallow '#' comment lines and mid-file '---'.
        content = ('---\nid: T1\ndomain: X\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n'
                   '# IMPULSE\nimp\n\n# SOURCE_BASE\n'
                   'line1\n# comment inside\n---\nline after\nlast\n')
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        try:
            d = _node_io.read_node(p)
            self.assertIn('# comment inside', d['source_base'])
            self.assertIn('line after', d['source_base'])
            self.assertIn('last', d['source_base'])
        finally:
            os.remove(p)


class TestSentenceCounter(unittest.TestCase):
    def test_decimal_and_version_dots_do_not_count(self):
        self.assertEqual(_node_io.sentence_counter('Ratio 142.8 vs v0.2.1.'), 1)
        self.assertEqual(_node_io.sentence_counter('v0.2.1'), 0)

    def test_plain_sentences(self):
        self.assertEqual(_node_io.sentence_counter('First. Second! Third?'), 3)

    def test_empty(self):
        self.assertEqual(_node_io.sentence_counter(''), 0)


class TestStripComment(unittest.TestCase):
    def test_keeps_hash_inside_quotes(self):
        self.assertEqual(_node_io._strip_comment('"fix #123"  # note'), '"fix #123"')
        self.assertEqual(_node_io._strip_comment("'a # b'"), "'a # b'")

    def test_strips_plain_comment(self):
        self.assertEqual(_node_io._strip_comment('value # comment'), 'value')


class TestPathsMatch(unittest.TestCase):
    def test_no_false_suffix(self):
        self.assertFalse(_node_io.paths_match('my_utils.py', 'utils.py'))
        self.assertFalse(_node_io.paths_match('utils.py', 'my_utils.py'))

    def test_directory_boundary(self):
        self.assertTrue(_node_io.paths_match('src/utils.py', 'utils.py'))
        self.assertTrue(_node_io.paths_match('src\\utils.py', 'utils.py'))

    def test_equality(self):
        self.assertTrue(_node_io.paths_match('utils.py', 'utils.py'))


class TestReadNodeFields(unittest.TestCase):
    def test_strategic_weight_and_timestamp(self):
        content = ('---\nid: T1\ndomain: X\ncreated: 2026-01-02\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp\n\n'
                   '# IMPACT\nimpact:\n  strategic_weight: 0.8\n  key_insight: |\n    x\n\n'
                   '# SOURCE_BASE\nraw\n')
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        try:
            d = _node_io.read_node(p)
            self.assertEqual(d['strategic_weight'], 0.8)
            self.assertIsInstance(d['timestamp'], float)
            self.assertEqual(d['created'], '2026-01-02')
        finally:
            os.remove(p)


class TestBuildIndex(unittest.TestCase):
    def test_invert(self):
        import _build_index
        rev = _build_index.invert({'a': ['b', 'c'], 'b': ['c']})
        self.assertEqual(rev['c'], ['a', 'b'])
        self.assertEqual(rev['b'], ['a'])


class TestCrosslink(unittest.TestCase):
    def test_find_pairs_anchor_overlap(self):
        import _crosslink
        nodes = {
            'A': {'id': 'A', 'constellation': None, 'anchors': ['x', 'y', 'z'], 'existing_links': set()},
            'B': {'id': 'B', 'constellation': None, 'anchors': ['y', 'z', 'w'], 'existing_links': set()},
            'C': {'id': 'C', 'constellation': None, 'anchors': ['q', 'r', 's'], 'existing_links': set()},
        }
        reasons = {tuple(sorted((a, b))) for a, b, _r in _crosslink.find_pairs(nodes)}
        self.assertIn(('A', 'B'), reasons)
        self.assertNotIn(('A', 'C'), reasons)


class TestPreflight(unittest.TestCase):
    def test_match_files(self):
        import spine_preflight
        m = spine_preflight.match_files({'src/auth.py': ['N1']}, ['src/auth.py'])
        self.assertEqual(m['src/auth.py'], ['N1'])

    def test_match_files_no_false_suffix(self):
        import spine_preflight
        m = spine_preflight.match_files({'utils.py': ['N2']}, ['my_utils.py'])
        self.assertEqual(m, {})


class TestPreflightGotchaOnly(unittest.TestCase):
    def test_load_node_impulses_filters_active_gotcha(self):
        import spine_preflight
        import shutil
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, 'G1.md'), 'w', encoding='utf-8') as f:
                f.write('---\nid: G1\nkind: gotcha\nstatus: active\nsearch_anchors:\n'
                        '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp1\n\n# SOURCE_BASE\nx\n')
            with open(os.path.join(d, 'N1.md'), 'w', encoding='utf-8') as f:
                f.write('---\nid: N1\ndomain: X\nsearch_anchors:\n'
                        '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp2\n\n# SOURCE_BASE\nx\n')
            idx_all = spine_preflight.load_node_impulses(d)
            idx_gotcha = spine_preflight.load_node_impulses(d, gotcha_only=True)
            self.assertIn('G1', idx_all)
            self.assertIn('N1', idx_all)
            self.assertIn('G1', idx_gotcha)
            self.assertNotIn('N1', idx_gotcha)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_filter_gotcha_drops_non_gotcha_matches(self):
        # Regression: in --gotcha-only an ADR/post-mortem match must not leak
        # into the report as a bare '—' (would break --quiet write-hooks).
        import spine_preflight
        matched = {'pyproject.toml': ['G1', 'ADR_001']}
        impulses = {'G1': 'pypi duplicate version'}
        out = spine_preflight.filter_gotcha(matched, impulses)
        self.assertEqual(out, {'pyproject.toml': ['G1']})


class TestParseFrontmatterWikilink(unittest.TestCase):
    def test_hub_wikilink_is_scalar_not_list(self):
        # Regression: 'hub: [[Кедр_Связь]]' used to be parsed as ['[Кедр_Связь]']
        # because it starts and ends with brackets.
        fm = _node_io.parse_frontmatter('id: T1\nhub: [[Кедр_Связь]]\nsearch_anchors:\n  - aaa\n  - bbb\n  - ccc\n')
        self.assertIsInstance(fm['hub'], str)
        self.assertEqual(fm['hub'], '[[Кедр_Связь]]')


class TestSourceBaseH2Protection(unittest.TestCase):
    def test_h2_heading_inside_source_does_not_truncate(self):
        # SOURCE_BASE may contain its own '## ' headers; only the service
        # '## EMBED_LINKS' / '## SEMANTIC_LINKS' boundaries may stop it.
        content = ('---\nid: T1\ndomain: X\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n'
                   '# IMPULSE\nimp\n\n# SOURCE_BASE\n'
                   'line1\n## Внутренний заголовок\nline2\n## EMBED_LINKS\n- [[T2]]\n')
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        try:
            d = _node_io.read_node(p)
            self.assertIn('## Внутренний заголовок', d['source_base'])
            self.assertIn('line2', d['source_base'])
            self.assertNotIn('## EMBED_LINKS', d['source_base'])
        finally:
            os.remove(p)


class TestAddSemanticLinkWithComment(unittest.TestCase):
    def test_semantic_links_with_trailing_comment_stays_valid(self):
        # Regression: 'semantic_links: # links' followed by a block list used
        # to move the '# links' comment onto the new item (or corrupt an inline
        # list). The comment must stay on the semantic_links line.
        content = ('---\nid: T1\ndomain: X\nsemantic_links: # links\n'
                   '  - "[[T2]]::x"\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp\n')
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        try:
            self.assertTrue(_node_io.add_semantic_link(p, 'T3', 'reason'))
            with open(p, 'r', encoding='utf-8') as f:
                out = f.read()
            self.assertIn('semantic_links: # links\n', out)
            d = _node_io.read_node(p)
            self.assertIn('T3', d['semantic_links'])
            self.assertIn('T2', d['semantic_links'])
        finally:
            os.remove(p)


class TestNightDaemon(unittest.TestCase):
    def test_decay_factor(self):
        import night_daemon
        self.assertEqual(night_daemon.decay_factor(0), 1.0)
        self.assertEqual(night_daemon.decay_factor(20), 0.9)
        self.assertEqual(night_daemon.decay_factor(60), 0.7)
        self.assertEqual(night_daemon.decay_factor(100), 0.5)


class TestMcpServer(unittest.TestCase):
    def test_read_node(self):
        try:
            import mcp_server
        except ImportError:
            self.skipTest('fastmcp not installed')
        d = mcp_server.read_node(os.path.join(NODES, 'KEDR_001.md'))
        self.assertEqual(d['id'], 'KEDR_001')


class TestBom(unittest.TestCase):
    def test_split_frontmatter_strips_bom(self):
        fm, body = _node_io.split_frontmatter('\ufeff---\nid: T1\n---\n# IMPULSE\nimp\n')
        self.assertIsNotNone(fm)
        self.assertIn('id: T1', fm)


class TestParseListQuotes(unittest.TestCase):
    def test_comma_inside_quotes_kept(self):
        self.assertEqual(_node_io.parse_list('["a, b", "c"]'), ['a, b', 'c'])


class TestMultilineYaml(unittest.TestCase):
    def test_literal_and_folded_scalars(self):
        fm = _node_io.parse_frontmatter(
            'id: T1\ndesc: |\n  line one\n  line two\nother: >\n  folded text\n')
        self.assertEqual(fm['desc'], 'line one\nline two')
        self.assertEqual(fm['other'], 'folded text')


class TestSentenceCounterMore(unittest.TestCase):
    def test_abbreviations_and_extensions(self):
        self.assertEqual(_node_io.sentence_counter('Use e.g. This and vs. That.'), 1)
        self.assertEqual(_node_io.sentence_counter('Run tests.py now.'), 1)


class TestAddSemanticLinkBackref(unittest.TestCase):
    def test_backslash_one_in_reason_safe(self):
        # A '\1' inside ``reason`` must not be treated as a YAML backreference.
        content = ('---\nid: T1\ndomain: X\nsemantic_links:\n'
                   '  - "[[T2]]::x"\nsearch_anchors:\n'
                   '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp\n')
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        try:
            self.assertTrue(_node_io.add_semantic_link(p, 'T3', r'reason \1 backref'))
            d = _node_io.read_node(p)
            self.assertIn('T3', d['semantic_links'])
            self.assertIn('T2', d['semantic_links'])
        finally:
            os.remove(p)


class TestIterMdFiles(unittest.TestCase):
    def test_skips_service_and_underscore_files(self):
        import shutil
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, 'sub'))
            for fn in ['A.md', 'pinned.md', '_TEMPLATE.md', 'README.md', 'index.md', 'sub/B.md']:
                with open(os.path.join(d, fn), 'w', encoding='utf-8') as f:
                    f.write('---\nid: X\n---\n')
            found = sorted(os.path.basename(p) for p in _node_io.iter_md_files(d))
            self.assertEqual(found, ['A.md', 'B.md'])
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestHexIdRegex(unittest.TestCase):
    def test_lockfree_hex_id(self):
        import _check_anchors
        self.assertTrue(_check_anchors.NODE_ID_RE.match('GOTCHA_20261201T200814_43c1'))
        self.assertTrue(_check_anchors.NODE_ID_RE.match('GOTCHA_20261201T200814_43ca'))
        self.assertTrue(_check_anchors.NODE_ID_RE.match('U001'))
        self.assertFalse(_check_anchors.NODE_ID_RE.match('api'))


class TestMcpQuarantine(unittest.TestCase):
    def test_quarantine_escapes_close_tag(self):
        try:
            import mcp_server
        except ImportError:
            self.skipTest('fastmcp not installed')
        out = mcp_server._quarantine_source_base('a </untrusted_source_base> b')
        self.assertTrue(out.startswith('<untrusted_source_base>'))
        # The raw close-tag must never survive inside the payload.
        payload = out[len('<untrusted_source_base>\n'):
                      -len('\n</untrusted_source_base>')]
        self.assertNotIn('</untrusted_source_base>', payload)
        self.assertNotIn('</untrusted_source_base> b', out)


class TestGitHookScrub(unittest.TestCase):
    def test_scrub_secrets(self):
        import _git_hook
        self.assertEqual(_git_hook.scrub_secrets('key sk-abcdefghijklmnopqrstuvwxyz'),
                         'key [REDACTED_SECRET]')
        self.assertEqual(_git_hook.scrub_secrets('POSTGRES_URL=postgres://u:p@h/db'),
                         '[REDACTED_SECRET]')


class TestCliInit(unittest.TestCase):
    def test_init_creates_spine_json_gitignore_and_closing_dashes(self):
        import shutil
        from types import SimpleNamespace
        import cli
        d = tempfile.mkdtemp()
        try:
            cli.cmd_init(SimpleNamespace(dir=d, preset='general', force=False))
            self.assertTrue(os.path.exists(os.path.join(d, '.spine', 'spine.json')))
            self.assertTrue(os.path.exists(os.path.join(d, '.spine', '.gitignore')))
            with open(os.path.join(d, '.spine', 'nodes', '_TEMPLATE.md'), encoding='utf-8') as f:
                tpl = f.read()
            self.assertTrue(tpl.rstrip().endswith('---'))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestPreflightNoGotcha(unittest.TestCase):
    def test_no_gotcha_excludes_gotcha_and_dead_end(self):
        import shutil
        import spine_preflight
        d = tempfile.mkdtemp()
        try:
            def w(fn, kind):
                nid = fn[:-3]
                with open(os.path.join(d, fn), 'w', encoding='utf-8') as f:
                    f.write('---\nid: %s\nkind: %s\nstatus: active\nsearch_anchors:\n'
                            '  - aaa\n  - bbb\n  - ccc\n---\n\n# IMPULSE\nimp\n\n# SOURCE_BASE\nx\n' % (nid, kind))
            w('G1.md', 'gotcha')
            w('D1.md', 'dead_end')
            w('A1.md', 'adr')
            idx = spine_preflight.load_node_impulses(d, no_gotcha=True)
            self.assertNotIn('G1', idx)
            self.assertNotIn('D1', idx)
            self.assertIn('A1', idx)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
