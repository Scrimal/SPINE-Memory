#!/usr/bin/env python3
"""CLI exit-code tests — the entry point must fail loudly, never silently.

Run: python -m unittest discover -s tests
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import cli  # noqa: E402


class TestCliExitCodes(unittest.TestCase):
    def _run(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            with self.assertRaises(SystemExit) as cm:
                cli.main(argv)
        return cm.exception.code, buf.getvalue()

    def test_help_exits_zero_and_prints_usage(self):
        code, out = self._run(['--help'])
        self.assertEqual(code, 0)
        self.assertIn('usage:', out.lower())

    def test_short_help_exits_zero(self):
        self.assertEqual(self._run(['-h'])[0], 0)

    def test_version_exits_zero(self):
        code, out = self._run(['--version'])
        self.assertEqual(code, 0)
        self.assertIn('spine', out.lower())

    def test_no_args_exits_nonzero(self):
        self.assertNotEqual(self._run([])[0], 0)

    def test_unknown_command_exits_nonzero(self):
        code, out = self._run(['definitely-not-a-real-command'])
        self.assertNotEqual(code, 0)
        self.assertIn('unknown command', out.lower())


class TestCliInit(unittest.TestCase):
    def test_init_preserves_user_edits(self):
        d = tempfile.mkdtemp()
        args = SimpleNamespace(dir=d, preset='general', force=False)
        cli.cmd_init(args)
        files = {
            'SKILL.md': 'SKILL.md',
            '_TEMPLATE.md': os.path.join('nodes', '_TEMPLATE.md'),
            'spine.json': 'spine.json',
            '.gitignore': '.gitignore',
        }
        paths = {}
        for name, rel in files.items():
            p = os.path.join(d, '.spine', rel)
            with open(p, 'w', encoding='utf-8') as f:
                f.write('SENTINEL_' + name + '\n')
            paths[name] = p
        # Second init must NOT clobber any of the four scaffold files.
        cli.cmd_init(args)
        for name, p in paths.items():
            with open(p, encoding='utf-8') as f:
                self.assertIn('SENTINEL_' + name, f.read(), name)


if __name__ == '__main__':
    unittest.main()
