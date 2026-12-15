# Changelog

## 0.1.0 - unreleased

- Byte-preserving logical CSV record slicing, BOM/header retention.
- Deterministic row-reduction ordering and final singleton sweep.
- Trusted argv predicates, output markers, repeats, timeouts and run budgets.
- Evidence manifests and explicit-command verification.
- Synthetic duplicate-ID and SQLite primary-key integration examples.
- Initial 32-test suite passed all eight Ubuntu/Windows Python 3.10-3.13 CI jobs.
- Added regression coverage for predicate tampering and cleanup timeout errors.
- Subprocess cleanup exceptions now map to documented CLI exit 2.
- Latest regression suite: 35 tests; inspect current CI for remote results.

Design critique from Gemini on TRW informed byte fidelity, predicate markers and flakiness handling. Implementation and tests were AI-assisted and independently source-reviewed; real-world validation remains open.
