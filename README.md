<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/lucalullo/codadapt/main/docs/assets/branding/logo-dark.svg">
    <img alt="CodAdapt" src="https://raw.githubusercontent.com/lucalullo/codadapt/main/docs/assets/branding/logo.png" width="420">
  </picture>
</h1>

[![PyPI version](https://img.shields.io/pypi/v/codadapt)](https://pypi.org/project/codadapt/)

**Adaptive coded-memory learning for tabular data, with a scikit-learn-compatible Python API.**

## Why CodAdapt?

CodAdapt learns residual contributions through lookup memories for binary classification, multiclass classification and single-target regression. Numerical and categorical inputs are encoded during fitting and the learned preprocessing is reused for predictions. It supports dense numerical arrays and mixed pandas DataFrames.

## Project status

CodAdapt **2.3.0** accelerates inference automatically. With a compatible native wheel, eligible calls use **C++** through the usual prediction API. Other supported calls fall back to **Python**. The pure-Python wheel uses Python throughout. Both wheels provide the same learner, combined classifier outputs, prepared immutable inputs and compressed snapshots.

In the paired [inference benchmark](https://github.com/lucalullo/codadapt/blob/main/benchmarks/INFERENCE_230.md), automatic inference passed **192/192 performance gates** in Windows Server Core containers under Hyper-V and **84/84** in Ubuntu WSL. Across CPython 3.12–3.15, the median ratio of automatic to Python p50 latency across measured cases ranged from **0.282–0.307** in Windows containers and from **0.295–0.826** in WSL, depending on the Python version. Lower is faster. Predictions matched bit for bit in all 192 parity cases per environment. These are workload-specific inference results. The [release notes](https://github.com/lucalullo/codadapt/blob/main/RELEASE_NOTES.md) describe the unchanged learner.

## Install

```bash
python -m pip install codadapt==2.3.0
```

To install from a checkout of this version, run `python -m pip install .` from the repository root.

CodAdapt 2.3.0 requires Python 3.12 or later. The local compatibility checks cover CPython 3.12–3.15 on Windows x86-64 and Ubuntu WSL x86-64 to the levels listed in the [compatibility matrix](https://github.com/lucalullo/codadapt/blob/main/docs/COMPATIBILITY.md). Installation from source builds the pure-Python wheel by default. A native wheel adds an optional C++ inference reader for its specific ABI and platform. See the [installation guide](https://github.com/lucalullo/codadapt/blob/main/docs/INSTALLATION.md).

## Quick start

```python
from sklearn.datasets import load_breast_cancer
from sklearn.model_selection import train_test_split
from codadapt import CodAdaptClassifier

X, y = load_breast_cancer(return_X_y=True, as_frame=True)
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)
model = CodAdaptClassifier(random_state=42).fit(X_train, y_train)
print("Test accuracy:", model.score(X_test, y_test))
```

The classifier also supports multiclass targets. For regression, use `CodAdaptRegressor` with a numerical target. See [usage and examples](https://github.com/lucalullo/codadapt/blob/main/docs/USAGE.md). This example demonstrates the API, not the benchmark protocol.

### C++ inference

Use the standard prediction API for automatic dispatch. To request the C++ reader explicitly on a compatible native wheel:

```python
from codadapt.backends import inference_backend

with inference_backend("native"):
    predictions = model.predict(X_test)
```

The context can also wrap `predict_all` and repeated `predict_rows` calls on a
prepared input. It applies to inference and does not change the fitted model.
Use `inference_backend("python")` to select the Python reader explicitly. On
systems whose application policy blocks the native extension, install the
pure-Python wheel. See the [installation guide](https://github.com/lucalullo/codadapt/blob/main/docs/INSTALLATION.md).

### Lightweight serving and deferred audit

**Source extension only.** The [standalone serving extension](https://github.com/lucalullo/codadapt/tree/main/extensions/serving) ships in the repository and source distribution, outside all estimator wheels. Export a fitted model once in its CodAdapt environment. The lightweight reader then predicts from a data-only image using the Python standard library.

**Deferred audit** records authenticated receipts so you can replay selected predictions later. An **[arithmetic contrast](https://github.com/lucalullo/codadapt/blob/main/extensions/serving/tools/contrast.py)** compares two predictions, separating individual changes, joint memory terms and rounding. It explains a difference in raw scores (response units for regression, logits for classification). These terms do not add up to probability changes or establish causality.

On three frozen real development models, the lightweight process used about **21 MiB RSS after loading** on the measured Windows host. For batches of 32 and 256 with 10% of predictions audited, deferred tracing took **21–56% less total time** than saving every trace immediately in the measured `flush` profile. The comparison includes receipt writing and replay. See the [serving benchmark](https://github.com/lucalullo/codadapt/blob/main/benchmarks/SERVING_EXTENSION.md) for batch-one behavior, audit frequency and durability costs.

## Highlights

- Binary and multiclass classification; single-target regression.
- Automatic numerical/categorical encoding and supported missing-value handling.
- scikit-learn-compatible estimators, cloning and pipelines.
- Sample weights and optional balanced class weights.
- Combined classifier scores, probabilities and labels (`predict_all`).
- Prepared immutable-input sessions (`prepare_inference`) for repeated requests.
- Optional compressed, integrity-checked snapshots and trusted model persistence; producer-bound serving utilities.

## Benchmarks

| Scope | Evidence |
|---|---|
| Competitive evidence | 2.1.0 vs six fixed baseline configurations; 14 development origins. |
| Coverage | 97 of 98 estimator/dataset jobs measured; 83 paired comparisons, one missing. |
| Library performance | 2.2.0 combined outputs, prepared inputs and compression, and [2.3.0 inference measurements](https://github.com/lucalullo/codadapt/blob/main/benchmarks/INFERENCE_230.md). |
| Standalone serving | [Process RAM, latency, throughput, storage and audit](https://github.com/lucalullo/codadapt/blob/main/benchmarks/SERVING_EXTENSION.md) on three frozen development models. |
| Reproducibility | Per-dataset source and evidence guides, aggregate verification and figure regeneration; a separate historical fold-replay recipe is available. |

The [benchmark overview](https://github.com/lucalullo/codadapt/blob/main/benchmarks/README.md) links predictive quality, computational costs, complete figures, methodology, failures and numerical data. Each panel keeps its original version and workload. See the [reproducibility matrix](https://github.com/lucalullo/codadapt/blob/main/benchmarks/REPRODUCE.md) for coverage and missing inputs.

## When to use it

Use it when coded-memory learning and the measured quality-resource trade-off suit the workload. Danish occupancy, Concrete and Edge task execution times include favorable development comparisons. Prepared requests suit repeated inference on the same input. The standalone reader suits deployments that need a small process and occasional audit replay.

## When to consider alternatives

Consider alternatives when the primary objective is predictive quality on the evaluated multiclass workloads or when strict recall/FPR or deployment requirements are not satisfied. The six baselines often achieve better primary scores; inconclusive results are not equivalence.

## Limitations

Competitive comparisons remain development evidence, with independent Pareto confirmation and C60 unqualified. Compression, prepared-input setup and loaded RAM have separate costs. The [limitations guide](https://github.com/lucalullo/codadapt/blob/main/docs/LIMITATIONS.md) records the verified input and deployment boundaries.

## Documentation

- [Usage and examples](https://github.com/lucalullo/codadapt/blob/main/docs/USAGE.md)
- [API reference](https://github.com/lucalullo/codadapt/blob/main/docs/API.md)
- [Installation](https://github.com/lucalullo/codadapt/blob/main/docs/INSTALLATION.md)
- [Compatibility](https://github.com/lucalullo/codadapt/blob/main/docs/COMPATIBILITY.md)
- [Algorithm and parameters](https://github.com/lucalullo/codadapt/blob/main/docs/ALGORITHM.md)
- [Persistence and serving](https://github.com/lucalullo/codadapt/blob/main/docs/PERSISTENCE.md)
- [Lightweight serving extension](https://github.com/lucalullo/codadapt/tree/main/extensions/serving)
- [Benchmarks](https://github.com/lucalullo/codadapt/blob/main/benchmarks/README.md)
- [Performance](https://github.com/lucalullo/codadapt/blob/main/docs/PERFORMANCE.md)
- [Limitations](https://github.com/lucalullo/codadapt/blob/main/docs/LIMITATIONS.md)
- [Release notes](https://github.com/lucalullo/codadapt/blob/main/RELEASE_NOTES.md)
- [Changelog](https://github.com/lucalullo/codadapt/blob/main/CHANGELOG.md)
- [Reproducing benchmarks](https://github.com/lucalullo/codadapt/blob/main/benchmarks/REPRODUCE.md)
- [Citation](https://github.com/lucalullo/codadapt/blob/main/CITATION.cff)

## License

CodAdapt is created by Luca Lullo. Its original components are released under the [MIT License](https://github.com/lucalullo/codadapt/blob/main/LICENSE), Copyright (c) 2026 Luca Lullo. Third-party components retain their licenses; see the [third-party notices](https://github.com/lucalullo/codadapt/blob/main/licenses/README.md).

## Author

Created by [Luca Lullo](https://github.com/lucalullo).

[Portfolio](https://www.lucalullo.dev/) · [Kaggle](https://www.kaggle.com/lucalullo) · [GitHub](https://github.com/lucalullo)
