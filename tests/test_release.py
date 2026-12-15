import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from rowitness.core import CSVSource, Runner, minimize, sha
from rowitness.cli import main
PY = sys.executable


class ReleaseHardeningTests(unittest.TestCase):
    def test_predicate_mismatch_does_not_execute_command(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out, man = root / 'out.csv', root / 'manifest.json'
            raw = b'h\n'
            out.write_bytes(raw)
            command = [PY, '-c', 'pass', '{input}']
            predicate = Runner(command, expect_exit=42).predicate()
            predicate['stderr_contains'] = 'ALTERED'
            man.write_text(json.dumps(dict(schema_version=1, tool='rowitness',
                cwd=str(Path.cwd().resolve()), output_sha256=sha(raw),
                command=command, predicate=predicate)))
            with patch('rowitness.cli.Runner.check') as check:
                self.assertEqual(main(['verify', str(out), '--manifest', str(man),
                    '--expect-exit', '42', '--'] + command), 2)
                check.assert_not_called()

    def test_cleanup_timeout_is_documented_cli_error(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = root / 'in.csv'
            src.write_bytes(b'h\nx\n')
            out, man = root / 'out.csv', root / 'manifest.json'
            with patch('rowitness.cli.minimize',
                       side_effect=subprocess.TimeoutExpired('cleanup', 5)):
                self.assertEqual(main(['reduce', str(src), '--output', str(out),
                    '--manifest', str(man), '--expect-exit', '42', '--', PY,
                    '-c', 'pass', '{input}']), 2)
            self.assertFalse(out.exists())
            self.assertFalse(man.exists())

    def test_sqlite_integration_and_singleton_deletions(self):
        script = str(Path(__file__).resolve().parents[1] / 'examples' / 'sqlite_predicate.py')
        raw = b'\xef\xbb\xbfid,value\r\n1,ok\r\nx,"first\nline"\r\n2,ok\r\nx,second'
        src = CSVSource(raw)
        run = Runner([PY, script, '{input}'], expect_exit=42,
                     stderr_contains='ROWITNESS_SQLITE_PRIMARY_KEY', repeats=1)
        reduced, info = minimize(src, run, 2)
        self.assertEqual(reduced, src.materialize([1, 3]))
        self.assertTrue(info['row_1_minimal'])
        result = CSVSource(reduced)
        for keep in ([0], [1]):
            self.assertFalse(run.check(result.materialize(keep), fresh=True))
        self.assertFalse(run.check(b'id,value\nx,first,extra\n', fresh=True))


if __name__ == '__main__':
    unittest.main()
