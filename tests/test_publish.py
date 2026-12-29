"""Tests the start of publish.sh, with stand-ins for every program that has effects."""

import os
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      'build-aux', 'flatpak', 'publish.sh')
GIT = '''case "$*" in
  *rev-parse*) echo "$HOME/source" ;;
  *get-url*) echo nowhere ;;
  *ls-remote*) exit "$LS_REMOTE" ;;
esac'''


class Publishing(unittest.TestCase):
    def publish(self, code):
        """Run with an exit code for `git ls-remote`. Return the result and the calls."""
        with tempfile.TemporaryDirectory() as home:
            programs = os.path.join(home, 'bin')
            os.mkdir(programs)
            log = os.path.join(home, 'log')
            for name, body in (('git', GIT), ('gpg', 'echo fpr:::::::::KEY:'),
                               ('flatpak', ''), ('flatpak-builder', '')):
                path = os.path.join(programs, name)
                with open(path, 'w') as file:
                    file.write(f'#!/bin/sh\necho "{name} $*" >> "{log}"\n{body}\n')
                os.chmod(path, 0o755)
            result = subprocess.run(
                ['sh', SCRIPT, os.path.join(home, 'out'), '--dry-run'], capture_output=True,
                env={'PATH': f'{programs}:{os.environ["PATH"]}', 'HOME': home,
                     'LS_REMOTE': str(code)})
            with open(log) as file:
                return result.returncode, file.read()

    def test_continues_from_what_is_published(self):
        code, calls = self.publish(0)
        self.assertEqual(code, 0)
        self.assertIn('git clone', calls)
        self.assertIn('flatpak-builder', calls)

    def test_starts_empty_without_a_branch(self):
        code, calls = self.publish(2)
        self.assertEqual(code, 0)
        self.assertNotIn('git clone', calls)
        self.assertIn('flatpak-builder', calls)

    def test_stops_when_the_connection_fails(self):
        code, calls = self.publish(128)
        self.assertNotEqual(code, 0)
        self.assertNotIn('flatpak-builder', calls)


if __name__ == '__main__':
    unittest.main()
