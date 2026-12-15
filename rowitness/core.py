"""Deterministic row reduction; deliberately no third-party runtime dependencies."""
from __future__ import annotations
import csv
import hashlib
import io
import math
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
from . import __version__


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DataError(ValueError):
    pass


class BudgetExceeded(Exception):
    pass


class CSVSource:
    """Index raw record spans using csv.reader's physical-line consumption."""
    def __init__(self, raw: bytes, delimiter: str = ',', header: bool = True):
        if len(delimiter) != 1 or delimiter in '\r\n"\0':
            raise DataError('delimiter must be one character, not a quote, newline or NUL')
        self.raw = raw
        self.bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:
            text = raw[len(self.bom):].decode('utf-8')
        except UnicodeDecodeError as exc:
            raise DataError('input must be UTF-8') from exc
        lines = list(io.StringIO(text, newline=''))
        ends = [len(self.bom)]
        for line in lines:
            ends.append(ends[-1] + len(line.encode('utf-8')))
        reader = csv.reader(iter(lines), delimiter=delimiter, strict=True)
        spans = []
        start = len(self.bom)
        try:
            for _ in reader:
                end = ends[reader.line_num]
                spans.append(raw[start:end])
                start = end
        except csv.Error as exc:
            raise DataError(f'invalid or oversized CSV record: {exc}') from exc
        self.prefix = self.bom + (spans.pop(0) if header and spans else b'')
        self.rows = spans

    def materialize(self, indices):
        return self.prefix + b''.join(self.rows[i] for i in indices)


def _kill_tree(proc):
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if proc.poll() is None:
            proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=5)


class Runner:
    """Run only explicitly supplied trusted argv. Not an OS security sandbox."""
    def __init__(self, command, expect_exit=1, stderr_contains=None, stdout_contains=None,
                 timeout=10.0, repeats=2, max_runs=1000, cwd=None):
        if not command or not any('{input}' in token for token in command):
            raise DataError('command must contain {input}')
        if not math.isfinite(timeout) or timeout <= 0 or repeats < 1 or max_runs < 1:
            raise DataError('timeout, repeats and max-runs must be positive')
        self.command = list(command)
        self.expect_exit = expect_exit
        self.stderr_contains = stderr_contains
        self.stdout_contains = stdout_contains
        self.timeout = timeout
        self.repeats = repeats
        self.max_runs = max_runs
        self.cwd = str(Path(cwd or Path.cwd()).resolve())
        self.events = []
        self.cache = {}

    def check(self, data, repeats=None, fresh=False, phase='candidate', reserve=0):
        count = repeats or self.repeats
        digest = sha(data)
        key = (digest, count)
        if not fresh and key in self.cache:
            return self.cache[key]
        if len(self.events) + count + reserve > self.max_runs:
            raise BudgetExceeded()
        interesting = True
        for _ in range(count):
            with tempfile.TemporaryDirectory(prefix='rowitness-') as directory:
                candidate = Path(directory) / 'candidate.csv'
                candidate.write_bytes(data)
                argv = [s.replace('{input}', str(candidate)) for s in self.command]
                start = time.monotonic()
                # Disk-spooled streams avoid unbounded RAM usage; hashes cover all output.
                with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
                    proc = subprocess.Popen(argv, cwd=self.cwd, stdin=subprocess.DEVNULL,
                        stdout=out, stderr=err, shell=False, start_new_session=(os.name != 'nt'))
                    timed_out = False
                    try:
                        proc.wait(timeout=self.timeout)
                    except subprocess.TimeoutExpired:
                        timed_out = True
                        _kill_tree(proc)
                    except BaseException:
                        _kill_tree(proc)
                        raise
                    finally:
                        # Reap descendants remaining in our POSIX process group.
                        if os.name != 'nt':
                            try:
                                os.killpg(proc.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                    def inspect(stream, literal):
                        stream.seek(0)
                        digest_obj = hashlib.sha256()
                        needle = literal.encode('utf-8') if literal is not None else None
                        found = needle is None or needle == b''
                        tail = b''
                        while True:
                            chunk = stream.read(65536)
                            if not chunk:
                                break
                            digest_obj.update(chunk)
                            if needle and needle in tail + chunk:
                                found = True
                            tail = (tail + chunk)[-max(0, len(needle or b'') - 1):] if needle and len(needle) > 1 else b''
                        return digest_obj.hexdigest(), found
                    out_hash, out_match = inspect(out, self.stdout_contains)
                    err_hash, err_match = inspect(err, self.stderr_contains)
                matched = (not timed_out and proc.returncode == self.expect_exit and out_match and err_match)
                self.events.append(dict(phase=phase, candidate_sha256=digest, bytes=len(data),
                    returncode=proc.returncode, timed_out=timed_out, interesting=matched,
                    stdout_sha256=out_hash, stderr_sha256=err_hash,
                    duration_seconds=round(time.monotonic() - start, 6)))
                interesting = interesting and matched
        self.cache[key] = interesting
        return interesting

    def predicate(self):
        return dict(expect_exit=self.expect_exit, stderr_contains=self.stderr_contains,
                    stdout_contains=self.stdout_contains, timeout=self.timeout,
                    runs_per_test=self.repeats)


def minimize(source, runner, verify_repeats=3):
    if verify_repeats < 1 or runner.max_runs < 2 * verify_repeats:
        raise DataError('max-runs must allow baseline and final verification')
    if not runner.check(source.raw, repeats=verify_repeats, fresh=True, phase='baseline'):
        raise DataError('baseline did not satisfy the predicate on every run')
    kept = list(range(len(source.rows)))
    complete = False
    reason = 'completed'
    def accepts(indices):
        return runner.check(source.materialize(indices), reserve=verify_repeats)
    try:
        if kept and accepts([]):
            kept = []
        n = 2
        while len(kept) >= 2:
            size = (len(kept) + n - 1) // n
            reduced = False
            for begin in range(0, len(kept), size):
                candidate = kept[:begin] + kept[begin + size:]
                if accepts(candidate):
                    kept = candidate
                    n = max(2, n - 1)
                    reduced = True
                    break
            if reduced:
                continue
            if n >= len(kept):
                break
            n = min(len(kept), n * 2)
        # A completed sweep after the last accepted deletion is required, even
        # for non-monotone predicates. Cached identical candidates remain valid
        # only under the documented deterministic-predicate assumption.
        changed = True
        while changed:
            changed = False
            for index in range(len(kept)):
                candidate = kept[:index] + kept[index + 1:]
                if accepts(candidate):
                    kept = candidate
                    changed = True
                    break
        complete = True
    except BudgetExceeded:
        reason = 'max_runs_reached'
    result = source.materialize(kept)
    if not runner.check(result, repeats=verify_repeats, fresh=True, phase='final'):
        raise DataError('final verification failed; predicate may be flaky')
    return result, dict(schema_version=1, tool='rowitness', tool_version=__version__,
        source_sha256=sha(source.raw), output_sha256=sha(result),
        source_bytes=len(source.raw), output_bytes=len(result),
        source_data_rows=len(source.rows), output_data_rows=len(kept),
        kept_data_rows_1based=[i + 1 for i in kept],
        row_1_minimal=complete, termination_reason=reason,
        predicate=runner.predicate(), command=runner.command, cwd=runner.cwd,
        verify_repeats=verify_repeats, subprocess_runs=len(runner.events), checks=runner.events)
