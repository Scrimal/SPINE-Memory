#!/usr/bin/env python3
"""Engine tests: MCP server tools, wander, anchors, crosslink, night daemon,
git hook, index builder, quality audit, critic.

Run: python -m unittest discover -s tests
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _check_anchors      # noqa: E402
import _critic_check       # noqa: E402
import _crosslink          # noqa: E402
import _git_hook           # noqa: E402
import _node_io            # noqa: E402
import _quality_audit      # noqa: E402
import _wander             # noqa: E402
import night_daemon        # noqa: E402

try:
    import mcp_server      # noqa: E402
except ImportError:
    mcp_server = None


NODE = ('---\nid: {nid}\ndomain: {domain}\n{extra}'
        'search_anchors:\n  - aaa_bbb\n  - ccc_ddd\n  - eee_fff\n---\n\n'
        '# IMPULSE\n{impulse}\n\n'
        '# SUMMARY\n{summary}\n\n'
        '# CLEANED_DATA\nfacts\n\n'
        '# IMPACT\nimpact:\n  strategic_weight: 0.5\n  key_insight: |\n    x\n\n'
        '# SOURCE_BASE\nraw text\n---\n')


def write_node(folder, nid, domain='X', impulse='imp', summary='sum',
               extra='', anchors=('aaa_bbb', 'ccc_ddd', 'eee_fff')):
    os.makedirs(folder, exist_ok=True)
    anchor_block = '\n'.join('  - %s' % a for a in anchors)
    content = ('---\nid: %s\ndomain: %s\n%s'
               'search_anchors:\n%s\n---\n\n'
               '# IMPULSE\n%s\n\n# SUMMARY\n%s\n\n'
               '# CLEANED_DATA\nfacts\n\n'
               '# IMPACT\nimpact:\n  strategic_weight: 0.5\n  key_insight: |\n    x\n\n'
               '# SOURCE_BASE\nraw text\n---\n'
               % (nid, domain, extra, anchor_block, impulse, summary))
    path = os.path.join(folder, nid + '.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)
    return path


class TestCheckAnchors(unittest.TestCase):
    def test_check_format_valid(self):
        self.assertEqual(_check_anchors.check_format('трёхслойный_архив'), [])

    def test_check_format_too_many_tokens(self):
        errs = _check_anchors.check_format('a_b_c_d_e_f')
        self.assertTrue(any('tokens' in e for e in errs))

    def test_check_format_starts_with_digit(self):
        errs = _check_anchors.check_format('1abc_def')
        self.assertTrue(any('digit' in e for e in errs))

    def test_check_format_bad_chars(self):
        errs = _check_anchors.check_format('has space')
        self.assertTrue(any('format' in e for e in errs))

    def test_fuzzy_match(self):
        canon = {'трёхслойный_архив'}
        best, score = _check_anchors.fuzzy_match('трехслойный_архив', canon)
        self.assertEqual(best, 'трёхслойный_архив')
        self.assertGreaterEqual(score, _check_anchors.FUZZY_THRESHOLD)

    def test_load_anchor_dump_new_format(self):
        d = tempfile.mktemp(suffix='.json')
        with open(d, 'w', encoding='utf-8') as f:
            json.dump({'aaa_bbb': ['N1'], 'ccc_ddd': ['N1', 'N2']}, f)
        try:
            s = _check_anchors.load_anchor_dump(d)
            self.assertEqual(s, {'aaa_bbb', 'ccc_ddd'})
        finally:
            os.remove(d)

    def test_load_anchor_dump_old_format(self):
        d = tempfile.mktemp(suffix='.json')
        with open(d, 'w', encoding='utf-8') as f:
            json.dump({'N1': ['aaa_bbb', 'ccc_ddd']}, f)
        try:
            s = _check_anchors.load_anchor_dump(d)
            self.assertEqual(s, {'aaa_bbb', 'ccc_ddd'})
        finally:
            os.remove(d)

    def test_load_anchor_dump_missing(self):
        self.assertEqual(_check_anchors.load_anchor_dump('/nonexistent.json'), set())


class TestWander(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.nodes = os.path.join(self.d, 'nodes')
        write_node(self.nodes, 'A', impulse='first',
                   extra='semantic_links:\n  - "[[B]]::x"\n')
        write_node(self.nodes, 'B', impulse='second',
                   extra='semantic_links:\n  - "[[A]]::x"\n')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_read_node_and_load_index(self):
        ni, ai = _wander.load_index([self.nodes])
        self.assertEqual(set(ni), {'A', 'B'})
        self.assertIn('aaa_bbb', ai)

    def test_resolve_reverse_path(self):
        with open(os.path.join(self.d, 'reverse_index.json'), 'w') as f:
            json.dump({'forward': {'A': ['B']}}, f)
        self.assertEqual(_wander._resolve_reverse_path([self.nodes]),
                         os.path.join(self.d, 'reverse_index.json'))

    def test_load_reverse(self):
        p = os.path.join(self.d, 'reverse_index.json')
        with open(p, 'w') as f:
            json.dump({'forward': {'A': ['B']}}, f)
        bl = _wander.load_reverse(False, p)
        self.assertEqual(bl['B'], ['A'])

    def test_wander_prints_chain(self):
        ni, ai = _wander.load_index([self.nodes])
        out = StringIO()
        with redirect_stdout(out):
            _wander.wander('A', 2, ni, ai)
        self.assertIn('A:', out.getvalue())
        self.assertIn('B:', out.getvalue())

    def test_wander_not_found(self):
        ni, ai = _wander.load_index([self.nodes])
        out = StringIO()
        with redirect_stdout(out):
            _wander.wander('ZZZ', 2, ni, ai)
        self.assertIn('Not found', out.getvalue())


class TestCrosslink(unittest.TestCase):
    def test_find_pairs_constellation(self):
        nodes = {
            'A': {'id': 'A', 'constellation': 'C1', 'anchors': ['a1_b1', 'a2_b2', 'a3_b3'], 'existing_links': set()},
            'B': {'id': 'B', 'constellation': 'C1', 'anchors': ['x1_y1', 'x2_y2', 'x3_y3'], 'existing_links': set()},
        }
        pairs = _crosslink.find_pairs(nodes)
        self.assertTrue(any(a in ('A', 'B') and b in ('A', 'B')
                            and r.startswith('const:') for a, b, r in pairs))

    def test_find_pairs_anchor_overlap_below_threshold(self):
        nodes = {
            'A': {'id': 'A', 'constellation': None, 'anchors': ['a1_b1', 'a2_b2', 'a3_b3'], 'existing_links': set()},
            'B': {'id': 'B', 'constellation': None, 'anchors': ['a1_b1', 'x2_y2', 'x3_y3'], 'existing_links': set()},
        }
        pairs = _crosslink.find_pairs(nodes)
        # Only one overlapping anchor -> no link
        self.assertEqual(pairs, [])

    def test_apply_link_respects_max(self):
        d = tempfile.mkdtemp()
        try:
            p = write_node(os.path.join(d, 'nodes'), 'A',
                           extra='semantic_links:\n  - "[[X]]::x"\n')
            nodes = {'A': {'id': 'A', 'path': p, 'existing_links': {'X'}}}
            self.assertFalse(_crosslink.apply_link('A', 'B', 'r', nodes, max_links=1))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestNightDaemon(unittest.TestCase):
    def _node(self, **kw):
        base = {'id': 'A', 'impulse': 'i', 'weight': 0.5, 'sem_links': [],
                'anchors': ['a1_b1', 'a2_b2', 'a3_b3'], 'code_refs': [],
                'repo_ref': {}, 'source_base': 'raw', 'yaml_ok': True,
                'kind': None, 'status': None, 'mtime': 0.0}
        base.update(kw)
        return base

    def test_audit_finds_broken_and_isolated(self):
        nodes = {
            'A': self._node(id='A', sem_links=['B']),
            'B': self._node(id='B', yaml_ok=False, source_base='', anchors=[]),
        }
        met = night_daemon.audit(nodes)
        self.assertEqual(met['yaml_broken'], ['B'])
        self.assertEqual(met['source_empty'], ['B'])
        self.assertIn('B', met['isolated'])
        self.assertIn('B', met['no_anchors'])

    def test_audit_dead_link(self):
        nodes = {'A': self._node(id='A', sem_links=['ZZZ_999'])}
        met = night_daemon.audit(nodes)
        self.assertIn('A -> ZZZ_999', met['dead_links'])

    def test_audit_drifted_code_ref_file_newer_than_node(self):
        # A code file changed AFTER the node was written -> the record is
        # flagged as drifted (may describe stale ground truth).
        d = tempfile.mkdtemp()
        try:
            src = os.path.join(d, 'auth.py')
            with open(src, 'w') as f:
                f.write('x')
            past = os.path.getmtime(src) - 100000  # node written long ago
            nodes = {'A': self._node(id='A', code_refs=['auth.py'], mtime=past)}
            met = night_daemon.audit(nodes, repo=d)
            self.assertIn('A -> auth.py', met['drifted_code_refs'])
            self.assertNotIn('A -> auth.py', met['stale_code_refs'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_audit_stale_code_ref_missing_file(self):
        d = tempfile.mkdtemp()
        try:
            nodes = {'A': self._node(id='A', code_refs=['gone.py'], mtime=0)}
            met = night_daemon.audit(nodes, repo=d)
            self.assertIn('A -> gone.py', met['stale_code_refs'])
            self.assertNotIn('A -> gone.py', met['drifted_code_refs'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_audit_no_drift_when_file_older_than_node(self):
        # File unchanged since the node was written -> no drift, no stale.
        d = tempfile.mkdtemp()
        try:
            src = os.path.join(d, 'auth.py')
            with open(src, 'w') as f:
                f.write('x')
            future = os.path.getmtime(src) + 100000  # node written later
            nodes = {'A': self._node(id='A', code_refs=['auth.py'], mtime=future)}
            met = night_daemon.audit(nodes, repo=d)
            self.assertEqual(met['stale_code_refs'], [])
            self.assertEqual(met['drifted_code_refs'], [])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_answer_question_anchor_match(self):
        nodes = {'A': self._node(id='A', anchors=['предоплата_брони'])}
        hits = night_daemon.answer_question('как устроена предоплата?', nodes)
        self.assertIn('A', hits)

    def test_read_inbox(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, 'inbox.md')
            with open(p, 'w', encoding='utf-8') as f:
                f.write('вопрос?')
            text, stat = night_daemon.read_inbox(d)
            self.assertEqual(text, 'вопрос?')
            self.assertIsNotNone(stat)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_read_node_none_case(self):
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('no frontmatter')
        try:
            d = night_daemon.read_node(p)
            self.assertFalse(d['yaml_ok'])
        finally:
            os.remove(p)


class TestGitHook(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(_git_hook.slugify('Fix: Auth Timeout!'), 'fix_auth_timeout')

    def test_next_id(self):
        d = tempfile.mkdtemp()
        try:
            for fn in ['ADR_001.md', 'ADR_007.md', 'PM_002.md']:
                with open(os.path.join(d, fn), 'w') as f:
                    f.write('x')
            self.assertEqual(_git_hook.next_id(d, 'ADR'), 'ADR_008')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_render_scaffold(self):
        from types import SimpleNamespace
        d = tempfile.mkdtemp()
        try:
            nodes = os.path.join(d, 'nodes')
            os.makedirs(nodes)
            args = SimpleNamespace(kind='gotcha', title='fix: auth timeout',
                                   repo='myrepo', commit='a1b2c3d',
                                   repo_ref_path='src/auth.py',
                                   files=['src/auth.py'], body='PR body',
                                   nodes=nodes)
            nid, text = _git_hook.render(args)
            self.assertTrue(nid.startswith('GOTCHA_'))
            self.assertIn('kind: gotcha', text)
            self.assertIn('src/auth.py', text)
            self.assertIn('PR body', text)
            self.assertTrue(text.rstrip().endswith('---'))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestQualityAudit(unittest.TestCase):
    def test_count_lines(self):
        self.assertEqual(_quality_audit.count_lines('a\n\nb\n'), 2)
        self.assertEqual(_quality_audit.count_lines(''), 0)

    def test_read_node_no_yaml(self):
        p = tempfile.mktemp(suffix='.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('no frontmatter')
        try:
            d = _quality_audit.read_node(p, '/nonexistent/raw')
            self.assertIn('[NO_YAML]', d['issues'])
        finally:
            os.remove(p)

    def test_read_node_flags_missing_domain(self):
        d = tempfile.mkdtemp()
        try:
            p = write_node(os.path.join(d, 'nodes'), 'A', domain='')
            data = _quality_audit.read_node(p, '/nonexistent/raw')
            self.assertIn('[NO_DOMAIN]', data['issues'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_summary_over_5_is_issue(self):
        # Methodology + critic agree on <=5; a 6-sentence summary must FAIL,
        # not be silently tolerated as a WARN (feedback #2).
        d = tempfile.mkdtemp()
        try:
            summary = ' '.join(['S%d.' % i for i in range(1, 7)])
            p = write_node(os.path.join(d, 'nodes'), 'A', summary=summary)
            data = _quality_audit.read_node(p, '/nonexistent/raw')
            self.assertTrue(any(i.startswith('SUMMARY:') for i in data['issues']))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_summary_within_limit_is_clean(self):
        d = tempfile.mkdtemp()
        try:
            p = write_node(os.path.join(d, 'nodes'), 'A', summary='One. Two. Three.')
            data = _quality_audit.read_node(p, '/nonexistent/raw')
            self.assertFalse(any(i.startswith('SUMMARY:') for i in data['issues']))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestCriticRecursive(unittest.TestCase):
    def test_critic_walks_subfolders(self):
        # The critic must see nodes in subfolders (methodology §4.3 says the
        # compile is recursive); a flat os.listdir used to silently skip them.
        d = tempfile.mkdtemp()
        try:
            nodes = os.path.join(d, 'nodes')
            write_node(nodes, 'A')
            write_node(os.path.join(nodes, 'sub'), 'B')
            raw = os.path.join(d, 'raw')
            os.makedirs(raw)
            dump = os.path.join(d, 'anchors.json')
            with open(dump, 'w') as f:
                json.dump({}, f)
            buf = StringIO()
            with mock.patch.object(sys, 'argv', ['critic', nodes, raw, dump, '--json']):
                with redirect_stdout(buf):
                    try:
                        _critic_check.main()
                    except SystemExit:
                        pass
            out = json.loads(buf.getvalue())
            self.assertEqual(out['total'], 2)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestQualityAuditExit(unittest.TestCase):
    def test_exit_1_on_issue(self):
        # An audit that finds violations must exit nonzero, not print
        # 'success' (feedback #4).
        d = tempfile.mkdtemp()
        try:
            nodes = os.path.join(d, 'nodes')
            write_node(nodes, 'A', domain='')  # no domain/hub/vectors/sem/chrono
            raw = os.path.join(d, 'raw')
            os.makedirs(raw)
            buf = StringIO()
            with mock.patch.object(sys, 'argv',
                                   ['audit', '--nodes', nodes, '--raw', raw,
                                    '--report', os.path.join(d, 'report.txt')]):
                with redirect_stdout(buf):
                    with self.assertRaises(SystemExit) as cm:
                        _quality_audit.main()
            self.assertNotEqual(cm.exception.code, 0)
        finally:
            shutil.rmtree(d, ignore_errors=True)


@unittest.skipIf(mcp_server is None, 'fastmcp not installed')
class TestMcpServer(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.nodes = os.path.join(self.d, 'nodes')
        write_node(self.nodes, 'ADR_001', domain='Архитектура',
                   impulse='Гризли теряет память', summary='перелинкован в волосяной ком',
                   extra='kind: adr\nstatus: active\ncode_refs:\n  - "src/a.py"\nsemantic_links:\n  - "[[N2]]::x"\n')
        write_node(self.nodes, 'N2', domain='Карта',
                   impulse='Рецепторы видят фон', summary='суфлёр по якорям',
                   extra='')
        with open(os.path.join(self.d, 'reverse_index.json'), 'w') as f:
            json.dump({'forward': {'ADR_001': ['N2']}, 'reverse': {'N2': ['ADR_001']},
                       'code_index': {'src/a.py': ['ADR_001']}}, f)
        # reset the module cache
        mcp_server._INDEX_CACHE['key'] = None
        self.patch = mock.patch.object(mcp_server._node_io, 'find_spine_root',
                                       return_value=self.d)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        mcp_server._INDEX_CACHE['key'] = None
        shutil.rmtree(self.d, ignore_errors=True)

    def test_load_index_returns_fts(self):
        ni, ai, si, fts = mcp_server.load_index()
        self.assertEqual(set(ni), {'ADR_001', 'N2'})
        self.assertIsNotNone(fts)

    def test_searchable_text_lowercases(self):
        d = {'id': 'N1', 'anchors': ['ВолОс'], 'synonyms': [], 'domain': 'X',
             'tags': ['T'], 'impulse': 'Гризли', 'summary': 'S', 'cleaned': 'C'}
        t = mcp_server._searchable_text(d)
        self.assertIn('волос', t)
        self.assertIn('гризли', t)

    def test_fts_query_prefix_on_last_token(self):
        self.assertEqual(mcp_server._fts_query('волосяной ком'),
                         'волосяной AND ком*')
        self.assertEqual(mcp_server._fts_query('волося'), 'волося*')
        self.assertIsNone(mcp_server._fts_query('   '))

    def test_spine_search_text_and_anchor(self):
        self.assertEqual([h['id'] for h in mcp_server.spine_search(['волося'])],
                         ['ADR_001'])
        self.assertEqual([h['id'] for h in mcp_server.spine_search(['гризли'])],
                         ['ADR_001'])
        # OR across queries
        hits = {h['id'] for h in mcp_server.spine_search(['гризли', 'рецепторы'])}
        self.assertEqual(hits, {'ADR_001', 'N2'})

    def test_spine_list_nodes_short_desc(self):
        r = mcp_server.spine_list_nodes()
        self.assertEqual(len(r), 2)
        self.assertIn('impulse', r[0])
        self.assertIn('domain', r[0])

    def test_spine_overview(self):
        ov = mcp_server.spine_overview()
        self.assertEqual(ov['total'], 2)
        self.assertIn(('Архитектура', 1), ov['domains'])
        self.assertIn(('adr', 1), ov['kinds'])

    def test_spine_read_node_layer_and_quarantine(self):
        s = mcp_server.spine_read_node('ADR_001', 'impulse')
        self.assertIn('Гризли', s)
        q = mcp_server.spine_read_node('ADR_001', 'source_base')
        self.assertTrue(q.startswith('<untrusted_source_base>'))

    def test_spine_read_node_unknown(self):
        self.assertEqual(mcp_server.spine_read_node('ZZZ', 'summary'),
                         'node not found: ZZZ')
        self.assertIn('unknown layer', mcp_server.spine_read_node('ADR_001', 'bogus'))

    def test_spine_wander(self):
        r = mcp_server.spine_wander('ADR_001', hops=2)
        self.assertEqual([n['id'] for n in r], ['ADR_001', 'N2'])

    def test_spine_backlinks(self):
        self.assertEqual(mcp_server.spine_backlinks('N2'), ['ADR_001'])

    def test_spine_for_file(self):
        r = mcp_server.spine_for_file('src/a.py')
        self.assertEqual([h['id'] for h in r], ['ADR_001'])
        self.assertIn('impulse', r[0])

    def test_get_node_quarantines_source(self):
        content = mcp_server.get_node('ADR_001')
        self.assertIn('id: ADR_001', content)
        self.assertIn('<untrusted_source_base>', content)

    def test_read_node_none_case(self):
        p = os.path.join(self.d, 'nodes', 'bad.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('no frontmatter')
        d = mcp_server.read_node(p)
        self.assertEqual(d['impulse'], '')


if __name__ == '__main__':
    unittest.main()
