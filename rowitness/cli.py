"""CLI entry point. Verify never executes a command taken from a manifest."""
import argparse
import json
import os
from pathlib import Path
import sys
import subprocess
from . import __version__
from .core import CSVSource, Runner, DataError, BudgetExceeded, minimize, sha


def parser():
    p = argparse.ArgumentParser(prog='rowitness', description='Shrink CSV reproducers without rewriting kept rows.')
    p.add_argument('--version', action='version', version=f'rowitness {__version__}')
    subs = p.add_subparsers(dest='action', required=True)
    for action in ('reduce', 'verify'):
        s = subs.add_parser(action)
        s.add_argument('input', type=Path)
        s.add_argument('--manifest', type=Path, required=True)
        s.add_argument('--expect-exit', type=int, required=True)
        s.add_argument('--stderr-contains')
        s.add_argument('--stdout-contains')
        s.add_argument('--timeout', type=float, default=10)
        s.add_argument('--runs-per-test', type=int, default=2)
        s.add_argument('--verify-repeats', type=int, default=3)
        s.add_argument('--max-runs', type=int, default=1000)
        if action == 'reduce':
            s.add_argument('--output', type=Path, required=True)
            s.add_argument('--delimiter', default=',')
            s.add_argument('--no-header', action='store_true')
    return p


def exclusive_write(path, data):
    # O_EXCL refuses existing files and symlinks rather than following them.
    created = False
    try:
        with open(path, 'xb') as stream:
            created = True
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        if created:
            Path(path).unlink(missing_ok=True)
        raise


def main(argv=None):
    p = parser()
    args = list(sys.argv[1:] if argv is None else argv)
    if '--' not in args:
        p.parse_args(args)  # Let argparse handle help/version before command validation.
        p.error('supply a trusted command after --, including {input}')
    split = args.index('--')
    cfg = p.parse_args(args[:split])
    command = args[split + 1:]
    try:
        if cfg.verify_repeats < 1:
            raise DataError('verify-repeats must be positive')
        raw = cfg.input.read_bytes()
        runner = Runner(command, cfg.expect_exit, cfg.stderr_contains, cfg.stdout_contains,
                        cfg.timeout, cfg.runs_per_test, cfg.max_runs)
        if cfg.action == 'verify':
            manifest = json.loads(cfg.manifest.read_text(encoding='utf-8'))
            if not isinstance(manifest, dict):
                raise DataError('manifest must be a JSON object')
            if manifest.get('cwd') != runner.cwd:
                raise DataError('working directory differs from manifest; change to its original directory')
            if manifest.get('schema_version') != 1 or manifest.get('tool') != 'rowitness':
                raise DataError('unsupported manifest')
            if manifest.get('output_sha256') != sha(raw):
                raise DataError('output hash mismatch')
            # Require exactly the recorded predicate and argv; user supplies argv
            # again to explicitly authorize it. No eval, shell, or auto-replay.
            if manifest.get('command') != command or manifest.get('predicate') != runner.predicate():
                raise DataError('explicit command or predicate differs from manifest')
            if not runner.check(raw, repeats=cfg.verify_repeats, fresh=True, phase='verify'):
                raise DataError('output no longer satisfies predicate')
            print('Verified: hash and explicitly supplied predicate match.')
            return 0
        paths = [cfg.input.resolve(), cfg.output.resolve(), cfg.manifest.resolve()]
        if len(set(paths)) != 3:
            raise DataError('input, output and manifest must be distinct paths')
        for path in (cfg.output, cfg.manifest):
            if path.exists() or path.is_symlink():
                raise DataError(f'refusing to overwrite {path}')
            if not path.parent.is_dir():
                raise DataError(f'parent directory does not exist: {path.parent}')
        source = CSVSource(raw, cfg.delimiter, not cfg.no_header)
        reduced, manifest = minimize(source, runner, cfg.verify_repeats)
        manifest.update(delimiter=cfg.delimiter, header=not cfg.no_header)
        # Each file is exclusively created; the pair is not a filesystem transaction.
        # If interrupted between writes, rerun using fresh paths.
        exclusive_write(cfg.manifest, (json.dumps(manifest, indent=2) + '\n').encode('utf-8'))
        exclusive_write(cfg.output, reduced)
        print(f'{len(source.rows)} -> {manifest["output_data_rows"]} data rows; '
              f'{len(raw)} -> {len(reduced)} bytes; {manifest["subprocess_runs"]} command runs; '
              f'{manifest["termination_reason"]}')
        return 0 if manifest['row_1_minimal'] else 5
    except KeyboardInterrupt:
        print('rowitness: interrupted', file=sys.stderr)
        return 130
    except (DataError, BudgetExceeded, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'rowitness: {str(exc) or "run budget exhausted"}', file=sys.stderr)
        return 2
