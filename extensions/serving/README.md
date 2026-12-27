# Lightweight serving and deferred audit

Export a fitted CodAdapt 2.3.0 estimator once and serve its predictions with the Python standard library. The reader accepts a data-only image. The audit reconstructs the score as ordered memory contributions. The estimator wheel and `codadapt.serving` retain their existing APIs and formats.

## From snapshot to audit

Run the export in an environment that already has CodAdapt 2.3.0 and the model's dependencies. Start from a trusted snapshot created with `model.save(...)` and use its independently authenticated SHA-256. From the repository root:

```bash
python -I -B extensions/serving/tools/serving.py export --snapshot model.cda --snapshot-sha256 SNAPSHOT_SHA256 --model model.zlib
python -I -S -B extensions/serving/tools/serving.py inspect --model model.zlib --sha256 IMAGE_SHA256
python -I -S -B extensions/serving/tools/serving.py predict --model model.zlib --sha256 IMAGE_SHA256 --rows requests.json --compiled-addresses
```

Replace `IMAGE_SHA256` with the digest returned by export and preserve it separately from the image. `inspect` reports the fitted column order, feature kinds and classes. `requests.json` is an array of rows. Use arrays in fitted column order or JSON objects with the exact fitted names when the names are unique strings. Use `null` for missing values and finite binary64 numbers for numerical inputs. The typed image supports up to 512 columns and is subject to compressed and decoded size bounds.

To issue and replay a digest-only receipt:

```bash
python -I -S -B extensions/serving/serve.py keygen private/key.bin
python -I -S -B extensions/serving/tools/serving.py issue --create --model model.zlib --sha256 IMAGE_SHA256 --key private/key.bin --archive private/audit.db --rows requests.json
python -I -S -B extensions/serving/tools/serving.py replay --model model.zlib --sha256 IMAGE_SHA256 --key private/key.bin --archive private/audit.db RECEIPT --row original-row.json
```

First create the private directory with the access controls described below. `RECEIPT` is the handle from `issue`. Supply the matching original row in `original-row.json`. The archive can be reopened for later requests without `--create`. Use `--output FILE` on replay to verify a separately retained JSON prediction. For the faster append-only path, see `python -I -S -B extensions/serving/serve.py issue --help`. Its `--immediate` option keeps the trace at emission time.

For deployment, keep this directory together. Only export imports the scientific environment. The transactional path uses the standard-library `sqlite3` module. The predictor and inspector need no SQLite import.

## Choosing a path

| Workload | Path |
|---|---|
| Predictions without audit | Ordinary prediction, with optional `--compiled-addresses` |
| Rare audits, with local input retention acceptable | Append-only deferred receipts, batched writes |
| Frequent audits or fast access to trace after emission | Immediate compact trace |
| Transactional restart across writing sessions, with limited input retention | SQLite digest-only receipts, with the original input retained separately |

The compiled address plan preserves the order of arithmetic and the trace uses the reference reader. If an application already has a DataFrame or serves large multiclass batches, compare the ordinary library and C++ paths as well. See the [paired measurements](../../benchmarks/SERVING_EXTENSION.md).

## Trust and durability

SHA-256 checks content against a trusted digest. HMAC authenticates individual receipts to a holder of the secret key. A valid receipt does not prove that the archive includes every request or that it has never been rolled back. Retain the request-to-receipt mapping separately from the archive and protect the key independently. A digest does not anonymize a row.

- SQLite defaults to digest-only receipts. Replay needs the original row. Optional inline input keeps the row in clear text.
- Append-only deferred receipts keep the raw row in clear text for reconstruction. Immediate receipts retain the output and trace. The trace and output can contain sensitive derived information.
- New append-only logs, inline SQLite databases and generated keys require a private directory. On POSIX, use a directory owned by the serving account with mode `0700`. Sensitive files are created exclusively with mode `0600`. On Windows, use a local directory whose DACL grants access only to the serving account, SYSTEM and built-in Administrators. Directory and newly opened file DACLs are inspected before writing. Inline database reopen also checks access. Unknown or broader permissions are refused. Keep the storage location and its parent tree under administrative control.
- Existing append-only files retain their original format and remain readable. Check and restrict their access before replay. These permissions provide local access control. They do not encrypt the archive or protect copies and backups.

`flush` hands data to the operating system. `fsync` requests synchronization of the file. The SQLite path commits transactions using `synchronous=EXTRA`. Power-loss durability also depends on the surrounding storage and operating system. Trace reconstructs arithmetic and memory contributions. Feature attribution and causality are outside its scope.

Snapshot and image export synchronize a complete staged file beside its destination. On Windows publication uses a no-replace rename. On POSIX it uses an exclusive hard link. Use a filesystem supporting the applicable operation, such as NTFS on Windows or ext4 on Linux. An abrupt termination before publication can leave a `.codadapt-*.tmp` staging file. Remove it only after confirming that its writer has stopped. Publication does not synchronize the directory or guarantee survival after power loss.

The example and tests use existing synthetic fixtures. Real fitted states, input rows, keys and private research records are outside this source tree. CodAdapt code is covered by the [project license](../../LICENSE). The serving process uses the runtime's standard library.

## Why did the raw score change?

From the source checkout, use two JSON files, each containing one row in the same format as a prediction request. Use the trusted image digest from export. Keep the report private: even without feature values it reveals codes, model coefficients, addresses and outputs.

```bash
python -I -S -B extensions/serving/tools/contrast.py --model model.zlib --sha256 IMAGE_SHA256 --reference before.json --row after.json
```

The two outputs are ordinary predictions in reference, request order. Each head explains one raw score difference. Regression uses response units. Binary uses the logit for the second class. Multiclass follows class order, applying sigmoid to each head and dividing by the sum of those sigmoids for probabilities. Never add score terms to probabilities.

For each pair memory read, let a and d be the two recorded contributions. Read b by changing only the first code of the reference to its new value and c by changing only the second. Apply the same support masks as prediction. The individual changes are b − a and c − a. Count the joint remainder d − b − c + a once per pair. A singleton contributes its entire change to its column. The head totals aggregate across levels. Sum the individual vector and the joint terms once, without adding the detailed reads again. The fixed intercept cancels. Binary64 accumulation can leave a rounding remainder. For exact replay, start at the intercept and add the corresponding endpoint values in read order.

An alias means two distinct supported code combinations address the same slot in one memory. For example, a = d = 2, b = 5, c = −2 gives +3, −4 and +1, with zero net change. A masked read contributes zero even if the table holds a nonzero value. Support does not give a sample count, and an alias alone says nothing about prediction error.

These contrasts depend on the chosen reference. Mixed rows can be unrealistic. The joint term measures a local departure from additivity on this rectangle. It is neither a causal effect nor a population interaction test. To summarize a fixed panel, average absolute **aggregated** individual and joint changes separately per head, retaining zeros and reporting the reference. This measures score movement. Training gain and held-out loss after permutation answer different questions.

This optional tool handles singleton and pair memories only. It performs two checked traces and up to two extra table reads per pair with two changed codes. It keeps both traces and the report in memory. Use it offline for individual comparisons. Ordinary serving does not import it. It is available in the repository and source archive only.
