# CodAdapt 2.3.0

CodAdapt 2.3.0 uses the C++ reader automatically on eligible inference requests
when a compatible native wheel is installed. The pure-Python wheel requires no native module.
The adaptive coded-memory learner and its numerical and categorical encoders
retain the 2.2.0 semantics. Startup, throughput and p95 vary with batch size,
encoding and reuse of prepared input.

- Use the existing estimator APIs for fit, inference and persistence.
- Select the native reader through `codadapt.backends.inference_backend("native")`.
- Select the Python reader through `codadapt.backends.inference_backend("python")`.
- Use combined requests and authenticated immutable input preparation where the
  setup work can be amortized.
- Keep original snapshots, digests and dependency profiles for migration and rollback.
- Use the [standalone serving extension](extensions/serving/README.md) for a data-only image, standard-library prediction and optional audit replay. The estimator wheel retains its existing interfaces and dependencies.

See the [installation guide](docs/INSTALLATION.md), [compatibility matrix](docs/COMPATIBILITY.md),
[persistence requirements](docs/PERSISTENCE.md), and [benchmark overview](benchmarks/README.md).
Competitive development results retain their original release identities.
C60 remains unqualified and Pareto independent confirmation remains uncertified.
The [inference panel](benchmarks/INFERENCE_230.md) and [standalone serving panel](benchmarks/SERVING_EXTENSION.md) measure distinct workloads. Each records when setup, batching, audit frequency or durability changes the result.
