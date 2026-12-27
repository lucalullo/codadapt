# Installation

Install the latest compatible published release:

```bash
python -m pip install codadapt
```

The [PyPI project page](https://pypi.org/project/codadapt/) lists the published versions. Installing from a checkout is a separate operation and does not depend on registry availability.

For this source revision, install locally from the repository root. Use a compatible dependency environment; the [CI dependency profile](../requirements/ci.txt) matches the tested core dependency versions. The [historical Windows lock](../requirements/verified.lock) describes the preceding build and is not a portable resolver lock.

```bash
python -m pip install -r requirements/ci.txt
python -m pip wheel --no-build-isolation --no-deps . --wheel-dir dist
python -m pip install --no-deps dist/codadapt-2.3.0-py3-none-any.whl
python -m pip check
python -m pytest -q tests
```

Alternatively use `python -m pip install --no-build-isolation --no-deps .` in an existing compatible environment. The standard-library PEP 517 backend generates metadata directly from `pyproject.toml` and `README.md` and builds a pure-Python distribution. Run `python tools/verify_repository.py` to check source integrity and deterministic archives. See [compatibility](COMPATIBILITY.md) for the precise tested profile. The MIT terms and third-party notices are described in the [license guide](../licenses/README.md).

## Windows native wheels

An application-control policy can block the native CPython module after a wheel
installs successfully. Use the pure-Python wheel on a host that disallows the
extension. To replace a native wheel in the same environment, use
`python -m pip install --no-deps --force-reinstall dist/codadapt-2.3.0-py3-none-any.whl`.

## Standalone serving

Use the [serving extension guide](../extensions/serving/README.md) from a repository checkout or extracted source archive. Export from the installed CodAdapt environment. Inspect, run and replay a serving image from a standard-library Python process. The extension does not need a package installation on the serving host.
