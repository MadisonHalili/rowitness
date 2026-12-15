# First public release candidate

This is Rowitness's first packaged prerelease, not a stable release or a claim of external adoption.

## Included

- Byte-preserving reduction of valid UTF-8 CSV logical records.
- Trusted argv predicates with literal failure markers, repeated checks and run budgets.
- Evidence manifests and fresh, explicit-command verification.
- Synthetic duplicate-ID and in-memory SQLite integration examples.
- Seeded byte-fidelity checks across 100 CSV cases, cross-chunk marker matching and version consistency tests.
- Wheel and source distribution, with SHA256 checksums. Source distribution includes examples, tests and contributor docs.

Release automation builds and installs both package formats into fresh environments outside the checkout, runs the full test suite and both reduce/verify demos, and gates publication on Ubuntu and Windows acceptance jobs. Checksums identify these files; they are not signatures or proof against a compromised release account.

## Installation

Download the wheel and SHA256SUMS from this release, verify its checksum, then run `python -m pip install ./rowitness-0.1.0rc1-py3-none-any.whl`. Python 3.10+ is required. The runtime has no third-party dependencies. This release is not published to PyPI.

For examples and tests, extract the source archive and follow README.md. Use only trusted commands and shareable data.

## Known limits

UTF-8 valid CSV only; input held in memory; default CSV field-size limit; child output spooled to disk without a disk cap. Windows normal-exit descendants are not Job-Object-contained. Row-wise 1-minimality assumes a deterministic predicate, not a globally minimum result. No anonymization or security sandbox is provided. Real-world validation remains open.
