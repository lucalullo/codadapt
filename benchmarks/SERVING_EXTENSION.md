# Lightweight serving and deferred audit benchmark

This engineering panel replays three frozen development models without fit. German Credit covers mixed binary inputs, Glass numerical multiclass inputs and Automobile mixed regression inputs including missing fields. It compares five paths with the same response contract. The estimator paths start from input rows and include construction of a typed DataFrame. The ordinary paths have no archival obligation. The trace paths are compared separately, with the same durability policy.

## Startup, RAM and throughput

Windows x86-64, CPython 3.12.10, one numerical thread. The replay used 378 validation feature rows from development, plus 16 boundary probes. Local Ubuntu WSL checks covered parity, restart behavior and the compiled serving plan. The complete comparative timing panel is Windows.

| Case | Library Python / C++ / ordinary stdlib, batch-one median | Library Python / C++ / ordinary stdlib, batch-256 throughput |
|---|---:|---:|
| German Credit | 4,460 / 4,414 / 16 µs | 20,078 / 18,938 / 61,718 rows/s |
| Glass | 1,530 / 935 / 69 µs | 70,261 / 84,409 / 14,369 rows/s |
| Automobile | 3,980 / 3,589 / 20 µs | 22,564 / 19,480 / 50,681 rows/s |

The lightweight process used about 21 MiB RSS after load versus 132–133 MiB for the estimator processes. Launch through first result took 133–162 ms on the lightweight paths and approximately 1.8–2.1 s on the estimator paths. These are process measurements including dependencies. With a DataFrame already available, the estimator avoids its construction cost. The C++ estimator has higher batch throughput on Glass in the measured comparison. The [full serving summary](data/serving_extension.csv) includes p50, p95, throughput, loaded and peak RSS and retained bytes for every measured path and batch size.

## Compact images and receipt costs

| Case | Compressed 2.3.0 snapshot | Lightweight image | Deferred / immediate record and index bytes per row at batch 32 |
|---|---:|---:|---:|
| German Credit | 4,471 B | 2,298 B | 300 / 917 B |
| Glass | 24,265 B | 27,089 B | 230 / 6,534 B |
| Automobile | 6,874 B | 4,596 B | 325 / 1,288 B |

The two serialized formats serve different uses. The image contains the state needed to predict, while the snapshot is used in the estimator environment. The smaller loaded process does not imply a smaller image for every model. Immediate records retain the output and compact trace. Deferred records retain an authenticated input and output digest with the material needed to replay. Receipt storage excludes the model, which is counted separately.

At a 10% audit rate with `flush`, deferring trace reduced total time by 21–56% at batches of 32 and 256, including writing the index, restoring the model for audit and retrieval. At batch one German Credit took about 9% longer. At 100% audit the immediate trace was faster overall in seven of nine cases. Single-row SQLite commits cost more than the append-only path. SQLite provides transactional restart and a digest-only mode for use with a separately retained input. See the [audit rates](data/serving_extension_audit.csv) and [operating guide](../extensions/serving/README.md#choosing-a-path).

## Correctness and use

On the three models and supported probes, the extension matched estimator scores bit for bit and preserved labels on both Windows and WSL. The maximum measured probability difference was about 1.11e-16, within the 2e-15 check. After a restart, the immediate and deferred readers returned the same output and ordered trace bytes within each platform. Export uses the installed estimator. Inspect, predict and audit use the standard library. These are deployment measurements. The [competitive quality panel](README.md) retains its original model versions and development scope.
