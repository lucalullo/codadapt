# Changelog

## 2.3.0

- Dispatch eligible requests automatically to reusable C++ inference plans. Retain the Python reader and explicit backend selection.
- Carry forward 2.2.0 image compatibility in matching producer profiles.
- Document paired inference measurements and the locally verified Windows and Linux Python profiles.
- Add a standalone standard-library serving extension to the source tree, with authenticated export, prediction receipts and deferred arithmetic audit.
- Explain raw score changes between two rows with the optional offline serving contrast tool.

## 2.2.0

**Migration:** Python >=3.12 is required; the optional C++ inference backend is not included. See [release notes](RELEASE_NOTES.md) for compatibility and migration guidance.

- Preserve the adaptive coded-memory learner, with combined classifier outputs, optional compressed snapshots and prepared immutable-input inference.
- Retain the original estimator API and document persistence, serving, and migration boundaries.
- Add the complete development benchmark tables, comparative figures and separate technical evidence.
- Repair specific pandas snapshot constructor compatibility issues; reject unsupported missing-value conversions and preserve the restricted reconstruction whitelist.
- Update the serving source contract to match the revised runtime. Existing images require their original producer or re-export.
- Generate package metadata from `pyproject.toml` and the exact README; restore automated source, package and installed-runtime checks.
- Retain all benchmark outcomes and scientific limitations. No new predictive candidate or independent Pareto certification is claimed.

## Prior versions

The original [2.1.0 changelog](docs/HISTORICAL_CHANGELOG_210.md) is retained as a separate historical record.
