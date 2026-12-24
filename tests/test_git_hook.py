#!/usr/bin/env python3
"""Tests for the secret scrubber: catches real keys, leaves code alone.

Run: python -m unittest discover -s tests
"""

import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'tools'))

import _node_io  # noqa: E402
import _git_hook  # noqa: E402


class TestScrubSecrets(unittest.TestCase):
    def test_catches_typical_secrets(self):
        secrets = [
            'OPENAI_API_KEY=sk-proj-abcdefghijklmnop',
            'DB_PASSWORD=hunter2secret123',
            'sk-ant-api03-abcdefghijklmnopqrstuvwxyz',
            'AKIAIOSFODNN7EXAMPLE',
            '123456789:' + 'A' * 35,
            '-----BEGIN RSA PRIVATE KEY-----',
            'postgres://user:secretpass@host/db',
        ]
        for s in secrets:
            self.assertIn('REDACTED', _git_hook.scrub_secrets(s), s)

    def test_leaves_plain_code_alone(self):
        plain = [
            'token = get_token()',
            'password: str = Field(...)',
            'api_key = os.getenv("OPENAI_API_KEY")',
        ]
        for s in plain:
            self.assertNotIn('REDACTED', _git_hook.scrub_secrets(s), s)

    def test_git_hook_uses_canonical_list(self):
        self.assertIs(_git_hook.scrub_secrets, _node_io.scrub_secrets)


if __name__ == '__main__':
    unittest.main()
