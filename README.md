# Rowitness

Shrink a CSV bug report to the rows that still reproduce it, without rewriting surviving records.

**Status: 0.1.0rc1 prerelease.** The 35-test baseline passed all eight Ubuntu/Windows Python 3.10-3.13 CI jobs. Release hardening adds seeded fidelity tests and clean wheel/sdist installation checks. Independent real-world adoption is not established.

## Why

Deleting physical lines can split quoted multiline CSV fields. Rewriting parsed records can change quoting, BOMs and line endings, destroying the bug. Rowitness uses Python's CSV parser to index logical records, then concatenates their **original bytes**. The first logical record is kept as a header by default.

This is a new implementation of established delta-debugging ideas, not a novel minimization algorithm. See [ddmin](https://www.mimuw.edu.pl/~sl/teaching/SEMNIEZ/SLAJDY_0910/dd.pdf), [Picire](https://github.com/renatahodovan/Picire), [C-Reduce](https://github.com/csmith-project/creduce), and [SQLreduce](https://github.com/credativ/sqlreduce).

## Try without installing

Python 3.10+; no third-party runtime dependencies. From the repository root:

```sh
python -m rowitness reduce examples/input.csv --output reduced.csv --manifest manifest.json --expect-exit 42 --stderr-contains CONFLICTING_DUPLICATE_ID -- python examples/predicate.py "{input}"
```

The included **synthetic** example reduces 7 data records / 137 bytes to 2 records / 36 bytes. It retains both conflicting records, including their original formatting.

Verify with an explicitly authorized command, from the same working directory:

```sh
python -m rowitness verify reduced.csv --manifest manifest.json --expect-exit 42 --stderr-contains CONFLICTING_DUPLICATE_ID -- python examples/predicate.py "{input}"
```

Optional install into your own environment: `python -m pip install .`. This installs the `rowitness` command. Offline use without installation needs only Python.

## Packaged prerelease

GitHub prereleases provide a wheel, a complete source archive and SHA256SUMS. Download a wheel from the repository's Releases page, verify its SHA256 against the release checksum file, and install with `python -m pip install ./rowitness-0.1.0rc1-py3-none-any.whl`. Rowitness is not yet published to PyPI.

Source archives include tests and examples. Release checks install both formats in fresh environments outside the checkout and exercise tests plus both included failure predicates. See `docs/release-notes.md` for scope and limitations.

## Contract

- Pass argv after `--`, including `{input}`. No shell string is evaluated. The placeholder may appear within a token.
- `--expect-exit` is required. Prefer a precise `--stderr-contains` or `--stdout-contains` marker: an exit code alone cannot distinguish the desired crash from an unrelated failure.
- Default candidate checks repeat twice; baseline and final checks repeat three times. Repetition is not proof against flakiness.
- `--max-runs` bounds child-process invocations, including reserved final verification. A budget stop emits verified best-so-far output and exit **5**, without a minimality claim. A very small budget may preserve the entire input.
- Exit **0**: completed reduction or successful verification; **2**: usage/data/execution/verification error; **5**: verified budget-limited reduction; **130**: interrupted.
- A completed reduction is **row-wise 1-minimal under a deterministic predicate**: deleting any one remaining data record failed its tested predicate. It need not be the smallest subset globally. Candidate ordering is deterministic; arbitrary commands and environments need not be.
- `--delimiter ';'` selects another single-character delimiter. For TSV pass an actual tab character. `--no-header` makes every logical record removable.
- The manifest records input/output SHA256, retained original data-record indices, explicit argv, working directory, predicate, command output hashes and per-run verdicts/timings. Timings and output hashes can vary across runs. It is evidence, not a cryptographically signed attestation.
- Verification checks the output hash, command/predicate configuration, original working directory, and fresh predicate runs. It does not re-establish minimality, verify the original source, pin executable contents or reproduce your whole environment.
- Input, output and manifest must be different paths. Existing output files are never overwritten. Output and manifest are separate exclusive creates, not a two-file transaction; interruption can leave one file. Retry with fresh paths.

## Scope and limitations

UTF-8 only, optionally BOM-prefixed; Python's standard CSV dialect with strict parsing, default field-size limit (normally 131072 characters). Quoted multiline fields, Unicode, mixed line endings, blank records, and a missing final newline retain their original bytes. Blank records count as logical records, including a leading blank record being considered the header. Malformed CSV is rejected, so this version cannot reduce malformed-parser inputs. Ragged row widths are not rejected.

The input and candidate data are held in memory. Command output is spooled to temporary disk files and searched in chunks: this avoids unbounded RAM consumption but does not cap disk usage. Use this version on bounded trusted workloads.

The command runs with your permissions and inherited environment, from your current directory. **This is not an OS security sandbox.** Do not run commands from untrusted bug reports. Temporary candidate paths are fresh per run; a predicate that depends on the original path, sibling files, network state or randomness may be unsuitable. Manifests can expose command-line secrets and output hashes: review before sharing. No anonymization is performed.

Timeout cleanup kills the POSIX process group; Windows attempts `taskkill /T /F` and direct-process termination. Windows descendants that outlive a normally exiting parent are not fully contained in a Job Object in v0.1; commands must not daemonize or leave background workers. Strong cross-platform descendant containment remains a release-hardening item.

## Development

```sh
python -m unittest discover -s tests -v
```

GitHub Actions tests Python 3.10-3.14 on Ubuntu and Windows. Additional distribution jobs install and test both wheel and source archive outside the checkout. See the Actions tab for actual results.

## Roadmap

1. Validate real user reproducers before a stable release; baseline Windows/Ubuntu CI passes.
2. Strong Windows process-tree containment and output/disk limits.
3. Larger-field support and clearer error classifications.
4. Only then consider columns, cells, or additional file formats.

MIT licensed; see LICENSE. Maintained under MadisonHalili. This repository makes no claims of existing adoption or eligibility for maintainer grants.
