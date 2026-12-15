# Changelog

## 0.1.0rc1 - 2026-12-15

- Byte-preserving logical CSV record slicing, BOM/header retention.
- Deterministic row-reduction ordering and final singleton sweep.
- Trusted argv predicates, output markers, repeats, timeouts and run budgets.
- Evidence manifests and explicit-command verification.
- Synthetic duplicate-ID and SQLite primary-key integration examples.
- Initial 32-test suite passed all eight Ubuntu/Windows Python 3.10-3.13 CI jobs.
- Added regression coverage for predicate tampering and cleanup timeout errors.
- Subprocess cleanup exceptions now map to documented CLI exit 2.
- Regression suite: 38 tests, including 100 seeded CSV fidelity cases.
- Complete source distribution, wheel, checksums and installed-artifact acceptance checks.
- Single version source and prerelease publication workflow.

Design critique from Gemini on TRW informed byte fidelity, predicate markers and flakiness handling. Implementation and tests were AI-assisted and independently source-reviewed; real-world validation remains open.
