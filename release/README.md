# Release verification

CodAdapt **2.3.0** is a technical release with an unchanged predictive learner. It adds automatic native inference on eligible requests, improves snapshot I/O safeguards and includes a separate serving extension. Historical qualification records refer to their original source and distribution hashes. Hosted checks apply to the exact source revision.

## Artifacts and inventory

- `SOURCE_MANIFEST.txt` is the explicit sdist source allowlist.
- `MANIFEST.json` gives the byte count and SHA-256 of every allowlisted source
  file except the manifest and its digest. Its digest is in `SHA256SUMS.txt`.
- `SBOM.json` is the source/dependency inventory, with bundled-file hashes and
  separately identified external reference dependencies.
- Build the wheel and sdist locally using `python -m build`. The generated
  `dist/` directory is excluded from the sdist allowlist and Git tracking.
  The sdist includes the separate serving extension as source. The estimator
  wheels exclude it. Transfer the repository source tree without generated `dist/`.
- `STATUS.json` and [qualification](../qualification/README.md) describe the measured
  runtime profiles and their platform-specific limits.

## Reproduce checks without publishing

```bash
python -m pip install -r requirements/ci.txt -r requirements/packaging.txt -r requirements/test-optional.txt
python tools/verify_repository.py
python tools/check_workflows.py
python -m build
python -m twine check --strict dist/codadapt-2.3.0-py3-none-any.whl dist/codadapt-2.3.0.tar.gz
python -m pip install --no-deps --force-reinstall dist/codadapt-2.3.0-py3-none-any.whl
python -m pip check
python -m pytest -q tests
```

CI installs the built wheel and tests it using the source-layout test suite.
No source-tree `PYTHONPATH` masks the installed package. Both publishing workflows
are started manually on `main`, with no additional inputs. A manual dispatch
by the repository owner authorizes that channel. OIDC permissions are confined
to the isolated publishing job. No push, tag or release event triggers publication.

## Workflow coverage

Some filenames retain their historical names. The workflow titles and job matrices determine their current roles.

| Workflow | Role and job matrix |
| --- | --- |
| `ci.yml` | Source integrity, packaging and installed-wheel tests on Ubuntu and Windows, CPython 3.12 and 3.13 |
| `qualification.yml` | Python-backend release checks on Ubuntu and Windows, CPython 3.12 through 3.15 |
| `native-platform-r3.yml` | Python-backend compatibility regression checks on Ubuntu and Windows, CPython 3.12 |
| `native-release-linux.yml` | Linux wheel installation with the Python backend on Ubuntu, CPython 3.13 |
| `native-complete.yml` | Native inference checks on Ubuntu and Windows, CPython 3.12 through 3.15 |
| `publish-testpypi.yml` | Manual TestPyPI verification and Trusted Publishing. Native build jobs on Ubuntu and Windows, CPython 3.12 through 3.15. Source release job on Ubuntu, CPython 3.13. |
| `publish-pypi.yml` | Manual production verification and Trusted Publishing on Ubuntu. The verification job uses CPython 3.13 and checks the exact TestPyPI artifacts. |

The hosted matrix lists intended checks. Supported environments and measured compatibility are documented separately.

## Manual publication

1. Ensure the required CI matrix passes for the final commit, and check the existing
   Trusted Publishers: `publish-testpypi.yml` / `testpypi`, and
   `publish-pypi.yml` / `pypi`. Preserve the original `pypi` environment protection:
   sole owner reviewer, no administrative bypass, owner self-review permitted.
2. Run **Publish to TestPyPI** on `main` using **Run workflow**. No tokens,
   extra inputs or confirmation phrases are required. The jobs build and check
   the pure wheel, source distribution and target-native wheels, runs the installed-package tests, publishes their
   authenticated bytes through OIDC, then verifies the published files.
   Inspect the rendered project page.
3. Without changing the source commit, run **Publish to PyPI** on `main` using
   **Run workflow**. The workflow automatically finds a successful matching
   TestPyPI publication, retrieves its exact verified artifact without rebuilding,
   and compares it with the downloaded TestPyPI files. The existing production
   environment's owner approval still applies. Only identical distributions
   may be promoted. The complete production release is verified afterward.
4. An existing complete byte-identical release is verified without another upload.
   An unexpected, partial, differing or yanked release is a hard stop; do not use
   skip-existing to conceal a mismatch. On reruns the verification jobs keep the same run-scoped artifact name and the publishing job resolves its exact ID. If the source changes, repeat
   TestPyPI qualification before production promotion.

The workflows use the existing OIDC registrations. The static workflow checks
cover the repository policy. Hosted execution and registry acceptance require
separate verification. Previously checked runtime and native payload hashes can
be reused when a metadata-only package changes, while distribution hashes and
installation receipts are specific to the rebuilt artifacts.

After intentional source edits, refresh the inventory with
`python tools/update_manifest.py`. This is bookkeeping, not qualification.
Run the checks again. Do not change hashes to conceal an unreviewed change.
Keep original snapshots and environments for rollback. Do not inherit C++
binary claims or independent predictive claims from old artifacts.

[2.3.0 qualification status](QUALIFICATION_230.json).
