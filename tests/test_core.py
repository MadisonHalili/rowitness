import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from rowitness.core import CSVSource, Runner, DataError, minimize, sha
from rowitness.cli import main

PY = sys.executable
CONFLICT = "import csv,sys; r=list(csv.DictReader(open(sys.argv[1],newline='',encoding='utf-8-sig'))); found=any(a['id']==b['id'] and a['value']!=b['value'] for i,a in enumerate(r) for b in r[i+1:]); print('CONFLICT' if found else 'OK',file=sys.stderr); sys.exit(42 if found else 0)"

def runner(code=CONFLICT, **kw):
    return Runner([PY, '-c', code, '{input}'], expect_exit=42, **kw)


class SpanTests(unittest.TestCase):
    def test_multiline_quotes_and_bom(self):
        raw = b'\xef\xbb\xbfid,value\r\na,"multi\nline, ""quoted"""\r\nb,last'
        src = CSVSource(raw)
        self.assertEqual(len(src.rows), 2)
        self.assertEqual(src.materialize([0, 1]), raw)
        self.assertEqual(src.materialize([1]), b'\xef\xbb\xbfid,value\r\nb,last')

    def test_unicode_and_lone_cr(self):
        raw = 'id,value\r1,caf\u00e9\r2,\u96ea\r'.encode()
        src = CSVSource(raw)
        self.assertEqual(src.materialize([1]), 'id,value\r2,\u96ea\r'.encode())

    def test_vertical_tab_is_not_record_boundary(self):
        src = CSVSource(b'a,b\n1,x\x0by\n2,z\n')
        self.assertEqual(len(src.rows), 2)

    def test_delimiter(self):
        self.assertEqual(CSVSource(b'a;b\n1;"two;three"\n', ';').rows, [b'1;"two;three"\n'])

    def test_no_header(self):
        self.assertEqual(CSVSource(b'a\nb\n', header=False).materialize([1]), b'b\n')

    def test_empty_bom_header_only(self):
        for raw in (b'', b'\xef\xbb\xbf', b'a,b\n'):
            self.assertEqual(CSVSource(raw).materialize([]), raw)

    def test_blank_records_preserved(self):
        src = CSVSource(b'a\n\n1\n')
        self.assertEqual(src.rows, [b'\n', b'1\n'])

    def test_invalid_utf8(self):
        with self.assertRaises(DataError):
            CSVSource(b'\xff')

    def test_unclosed_quote(self):
        with self.assertRaises(DataError):
            CSVSource(b'a\n"open\n')

    def test_invalid_delimiters(self):
        for value in ('', 'xx', '"', '\n', '\0'):
            with self.assertRaises(DataError):
                CSVSource(b'a', value)


class ReductionTests(unittest.TestCase):
    raw = b'id,value\n1,ok\nx,first\n2,ok\nx,second\n3,ok\n'

    def test_two_row_reproducer_and_one_minimal(self):
        src = CSVSource(self.raw)
        run = runner(stderr_contains='CONFLICT', repeats=1)
        data, manifest = minimize(src, run, 2)
        self.assertEqual(data, b'id,value\nx,first\nx,second\n')
        self.assertTrue(manifest['row_1_minimal'])
        self.assertEqual(manifest['kept_data_rows_1based'], [2, 4])
        reduced = CSVSource(data)
        for i in range(2):
            self.assertFalse(run.check(reduced.materialize([1-i]), fresh=True))
        self.assertEqual(manifest['source_sha256'], sha(self.raw))

    def test_empty_is_interesting(self):
        data, manifest = minimize(CSVSource(self.raw), runner('import sys;sys.exit(42)', repeats=1), 1)
        self.assertEqual(data, b'id,value\n')
        self.assertTrue(manifest['row_1_minimal'])

    def test_single_row(self):
        data, manifest = minimize(CSVSource(b'h\nneeded\n'),
            runner("import sys;sys.exit(42 if b'needed' in open(sys.argv[1],'rb').read() else 0)", repeats=1), 1)
        self.assertEqual(data, b'h\nneeded\n')
        self.assertTrue(manifest['row_1_minimal'])

    def test_no_rows(self):
        data, info = minimize(CSVSource(b'h\n'), runner('import sys;sys.exit(42)'), 1)
        self.assertEqual(data, b'h\n')
        self.assertTrue(info['row_1_minimal'])

    def test_wrong_crash_rejected(self):
        run = runner("import sys;print('WRONG',file=sys.stderr);sys.exit(42)", stderr_contains='CONFLICT', repeats=1)
        self.assertFalse(run.check(b'h\n'))

    def test_stdout_match(self):
        run = runner("import sys;print('TARGET');sys.exit(42)", stdout_contains='TARGET', repeats=1)
        self.assertTrue(run.check(b'h\n'))

    def test_budget_reserves_final_checks(self):
        run = runner(stderr_contains='CONFLICT', repeats=2, max_runs=6)
        data, manifest = minimize(CSVSource(self.raw), run, 3)
        self.assertEqual(data, self.raw)
        self.assertFalse(manifest['row_1_minimal'])
        self.assertEqual(manifest['subprocess_runs'], 6)

    def test_bad_budget(self):
        with self.assertRaises(DataError):
            minimize(CSVSource(self.raw), runner(max_runs=2), 3)

    def test_baseline_failure(self):
        with self.assertRaisesRegex(DataError, 'baseline'):
            minimize(CSVSource(self.raw), runner('import sys;sys.exit(0)'), 1)

    def test_cache(self):
        run = runner('import sys;sys.exit(42)', repeats=1)
        run.check(b'h\n')
        run.check(b'h\n')
        self.assertEqual(len(run.events), 1)

    def test_timeout_not_interesting(self):
        run = runner('import time;time.sleep(3)', timeout=.1, repeats=1)
        self.assertFalse(run.check(b'a\n'))
        self.assertTrue(run.events[0]['timed_out'])

    def test_placeholder_required(self):
        with self.assertRaises(DataError):
            Runner([PY, '-c', 'pass'])

    def test_repeated_runs_detect_flake(self):
        with tempfile.TemporaryDirectory() as d:
            counter = str(Path(d) / 'counter')
            code = f"from pathlib import Path;import sys;p=Path({counter!r});n=int(p.read_text()) if p.exists() else 0;p.write_text(str(n+1));sys.exit(42 if n%2==0 else 0)"
            self.assertFalse(runner(code, repeats=2).check(b'h\n'))

    def test_nonmonotone_predicate(self):
        code = "import sys;n=len(open(sys.argv[1]).read().splitlines())-1;sys.exit(42 if n in (1,3,5) else 0)"
        data, info = minimize(CSVSource(b'h\na\nb\nc\nd\ne\n'), runner(code, repeats=1), 1)
        self.assertTrue(info['row_1_minimal'])
        self.assertIn(len(CSVSource(data).rows), (1,3,5))


class CLITests(unittest.TestCase):
    def test_reduce_verify_tamper_and_no_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='rowitness spaces ') as d:
            root = Path(d)
            src, out, man = [root / n for n in ('source.csv','out.csv','manifest.json')]
            src.write_bytes(ReductionTests.raw)
            args = ['--manifest', str(man), '--expect-exit', '42', '--stderr-contains', 'CONFLICT', '--', PY, '-c', CONFLICT, '{input}']
            self.assertEqual(main(['reduce', str(src), '--output', str(out)] + args), 0)
            self.assertEqual(main(['verify', str(out)] + args), 0)
            self.assertEqual(src.read_bytes(), ReductionTests.raw)
            self.assertEqual(main(['reduce', str(src), '--output', str(out)] + args), 2)
            out.write_bytes(b'tampered')
            self.assertEqual(main(['verify', str(out)] + args), 2)

    def test_same_paths_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'in.csv'; src.write_bytes(b'h\nx\n')
            self.assertEqual(main(['reduce',str(src),'--output',str(src),'--manifest',str(Path(d)/'m.json'), '--expect-exit','42','--',PY,'{input}']),2)

    def test_manifest_command_not_auto_executed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'out'; man=root/'m'; out.write_bytes(b'h\n')
            man.write_text(json.dumps(dict(schema_version=1,tool='rowitness',output_sha256=sha(b'h\n'),command=['evil'],predicate={})))
            self.assertEqual(main(['verify',str(out),'--manifest',str(man),'--expect-exit','42','--',PY,'-c','pass','{input}']),2)

    def test_budget_exit_five(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); src=root/'in'; src.write_bytes(ReductionTests.raw)
            self.assertEqual(main(['reduce',str(src),'--output',str(root/'out'),'--manifest',str(root/'m'),'--max-runs','6','--expect-exit','42','--',PY,'-c',CONFLICT,'{input}']),5)


if __name__ == '__main__':
    unittest.main()

class AuditRegressionTests(unittest.TestCase):
    def test_help_and_version(self):
        for args in (['--help'], ['--version'], ['reduce', '--help']):
            with self.assertRaises(SystemExit) as result:
                main(args)
            self.assertEqual(result.exception.code, 0)

    def test_nonfinite_timeout(self):
        for value in (float('nan'), float('inf'), 0, -1):
            with self.assertRaises(DataError):
                runner(timeout=value)

    def test_nonobject_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'out'; man=root/'m'; out.write_bytes(b'h\n'); man.write_text('[]')
            self.assertEqual(main(['verify',str(out),'--manifest',str(man),'--expect-exit','42','--',PY,'{input}']),2)

    def test_cwd_drift(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'out'; man=root/'m'; out.write_bytes(b'h\n')
            man.write_text(json.dumps(dict(schema_version=1,tool='rowitness',cwd=d,output_sha256=sha(b'h\n'))))
            self.assertEqual(main(['verify',str(out),'--manifest',str(man),'--expect-exit','42','--',PY,'{input}']),2)
