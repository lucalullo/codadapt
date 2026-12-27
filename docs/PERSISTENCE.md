# Persistence and serving

Use trusted models and compatible dependency versions. Keep an authenticated
digest, the original model, and its original environment for rollback.

## Native persistence

The supported native pickle/joblib path is retained. The snapshot API remains available:

```python
from codadapt import CodAdaptClassifier

model.save("model.cda", compress=True)
restored = CodAdaptClassifier.load(
    "model.cda", expected_sha256=authenticated_digest
)
```

`save` creates a new file and refuses to overwrite an existing file. `compress=True`
uses zlib level 6. Loading validates the envelope and its bounds. The bounded
envelope supports up to 32 MiB of pickle payload and 33 MiB of file data. Larger
models retain the original native persistence path and its trust requirements.
Compression changes storage and loading costs.

The snapshot writer synchronizes a staging file in the destination directory.
It publishes with a no-replace rename on Windows and an exclusive hard link
on POSIX. The destination filesystem must support the relevant operation.
An interrupted writer may leave a
`.codadapt-*.tmp` file beside the destination. Check that the writer has
stopped before removing it. Synchronizing the file does not synchronize the
directory or guarantee power-loss durability.

## Compatibility and rollback

The previous technical build verified supported 2.1.0 native snapshots. The
revised codec passes the supplied synthetic snapshot tests. On pandas 2.2.3,
archived nonmissing Python string indexes can be migrated; unsupported missing
semantics and unlisted constructors are refused. This is not a universal
cross-version guarantee. Keep the original snapshot and environment. The
[conversion tool](../tools/convert_snapshot_to_native_pickle.py) can extract a
native pickle from an authenticated envelope without executing it:

```bash
python tools/convert_snapshot_to_native_pickle.py model.cda restored.pkl --expected-sha256 AUTHENTICATED_SHA256
```

Only replace the digest placeholder with an independently authenticated value.
Existing output files are refused. Extraction preserves the trust requirements
of the resulting pickle.

## Native serving API

```python
from codadapt.serving import export_model, load_model

receipt = export_model(model, "serving.image")
served = load_model(
    "serving.image", trusted=True,
    expected_sha256=receipt["artifact_sha256"]
)
```

Serving images bind their producer version, source contract and dependency
profile. The Linux native wheel and the pure wheel use different producer
contracts, even when both report version 2.3.0. When switching between them,
load an authenticated compatible estimator snapshot such as a `.cda` in the
destination environment and export a new image there. Keep the original producer
environment if only the serving image remains.

The reader checks known historical producer pairs and requires the earlier 2.3.0
automatic-reader image to match the corresponding dispatch profile. ABI and
dependency checks still apply. A checksum verifies integrity. Only load
pickle-based data from a trusted source.

## Separate lightweight companion

The [standalone serving extension](../extensions/serving/README.md) exports an existing fitted estimator or an authenticated native snapshot into a data-only image. The serving process loads that image using the standard library and can record receipts for deferred trace reconstruction. The extension's image and receipt formats are separate from `codadapt.serving`, pickle and `.cda` snapshots. Preserve the native snapshot and model-building environment for re-export. See the [serving benchmark](../benchmarks/SERVING_EXTENSION.md) for the measured cost of replay, retention and durability.
