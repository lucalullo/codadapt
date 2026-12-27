# Qualification scope

## Local evidence

The automatic native reader passed 192 Windows Server Core container gates and
84 WSL gates, with 192 bit-for-bit parity checks in each environment. This
evidence applies to the matching runtime payloads of the native wheels. The
physical Windows measurement for the 32-row multiclass workload was not executed
under the host's application-control policy. A failed result from a previous
reader remains historical evidence for that reader.

On the earlier frozen CodAdapt 2.3.0 artifacts, Windows x86-64 CPython 3.12.10
passed 882 installed tests with four existing strict expected failures in each
backend profile. These results belong to the tested artifact hashes. Native and
pure wheel smoke tests and remaining gaps are recorded in the
[compatibility matrix](../docs/COMPATIBILITY.md). The following qualification
counts document the historical 2.2.0 review.

The 143 tests supplied with the source archive all pass on Windows 11 x64,
CPython 3.12.10 with the pinned CI dependency profile. Restoring applicable 2.1.0
unit tests expands this to **861 passes and four original strict expected
failures**, including optional EBM integration, sklearn checks, isolation of
training/validation data, weights, memory policies, multiclass, persistence and
serving. The original test assertions were retained.

The four expected failures are two pre-existing scope exceptions for each
estimator: arbitrary NumPy object arrays are unsupported, and weighted fitting
does not reproduce row repetition because quantiles and support counts are
unweighted. Both checks still execute with `xfail(strict=True)`; an unexpected
pass fails the suite. These are limitations, not successful checks or new waivers.

On the newer Windows dependency profile, the supplied suite has 141 passes and
two version-specific skips for the pandas 2.2.3 migration test. The source's
earlier review reported 143 Linux passes; that supplied history is separate from
fresh local results and from future GitHub runner results.

Tests use generated data, scikit-learn's bundled toy datasets and three small
authenticated synthetic snapshots. They exercise software fitting and loading;
they are not new predictive research or benchmark experiments. No protected
dataset is required. The old native-binary and retired build-tool tests do not
qualify a new binary. Source allowlists, archive contents,
metadata, licenses, RECORD, deterministic build, rebuild from sdist and installed
wheel are checked separately by the release tools.

## Historical performance boundaries

Archived-model prediction parity and timing/compression results apply to the
models, host and profiles originally measured. They are not automatically fresh
timings of this snapshot-reader revision. The release preserves the learning
rule. Inference and preprocessing execution paths have changed and are covered
by the paired output checks.

The 14-origin competitive benchmark includes every recorded outcome. It is
development evidence, not independent confirmation. C60 is not qualified and
independent Pareto is not certified. The standalone extension has separate
[serving evidence](../benchmarks/SERVING_EXTENSION.md).

## Hosted checks still required

All seven workflows include verification. The two publication workflows additionally
allow explicit manual, owner-operated uploads from `main`, in separate protected
publication jobs. The other five workflows are verification-only. Local `actionlint` and the workflow privilege
check do not execute GitHub-hosted jobs. Before publication, require successful
source, package, dependency, strict Twine and installed-wheel test jobs on the
declared Ubuntu/Windows Python matrix. Qualify macOS separately before claiming
it. Production PyPI publication requires the exact source commit and the same
distribution bytes verified on TestPyPI, together with the existing owner-review
protection on the `pypi` environment.

See [release verification](../release/README.md), [compatibility](../docs/COMPATIBILITY.md)
and [status](../release/STATUS.json). Publication remains a separate owner action.
