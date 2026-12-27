# Source layout

| Path | Purpose |
|---|---|
| `src/codadapt/` | 2.3.0 Python estimators, encoding, learning, inference, serving and persistence |
| `extensions/serving/` | Standalone data-only export, standard-library serving and authenticated audit. Source only, outside the wheels. |
| `native/` | Optional C++ reader and attribution |
| `tests/` | Release checks, synthetic regression tests and snapshot fixtures |
| `examples/` | Small, self-contained user examples (not executed as benchmarks) |
| `benchmarks/` | Current standalone evidence transcription, figures, aggregate data and historical panel |
| `docs/` | User and developer documentation |
| `qualification/` | Scope and review receipts |
| `release/` | Status, source manifest, integrity checks and SBOM |
| `licenses/` | MIT license for original components and preserved third-party notices |
| `tools/` | Local verification and conversion utilities |

The standard-library PEP 517 backend is in `tools/release_backend.py` and uses `release/SOURCE_MANIFEST.txt` as its source allowlist. Builds generate `PKG-INFO` and wheel metadata. Native release builds use `tools/build_native_release.py`. The two publication workflows use manual Trusted Publishing without additional dispatch inputs. See [release notes](../RELEASE_NOTES.md).
