# CodAdapt 2.3.0 inference measurements

## Automatic native reader

The automatic reader was tested on frozen synthetic binary, multiclass and
regression models. Each profile checked 48 combinations of numeric or mixed
input, ordinary or prepared requests, and batches of 1, 32, 512 and 8,192
rows. All 192 predictions matched bit for bit in each environment. Windows
Server Core under Hyper-V timed all 48 cells per ABI. Ubuntu WSL timed all
48 cells on CPython 3.13 and 12 selected cells per remaining ABI.

| Environment | CPython ABI | Gates passed | Auto vs explicit C++ median p50 ratio | Median p95 ratio | Largest p95 ratio | Auto vs Python median p50 ratio | Median p95 ratio |
|---|---:|---:|---:|---:|---:|---:|---:|
| Windows Server Core, Hyper-V | 3.12 | 48/48 | 0.610 | 0.617 | 0.966 | 0.282 | 0.309 |
| Windows Server Core, Hyper-V | 3.13 | 48/48 | 0.569 | 0.560 | 0.976 | 0.285 | 0.309 |
| Windows Server Core, Hyper-V | 3.14 | 48/48 | 0.605 | 0.623 | 0.990 | 0.290 | 0.311 |
| Windows Server Core, Hyper-V | 3.15 | 48/48 | 0.608 | 0.629 | 0.990 | 0.307 | 0.323 |
| Ubuntu WSL | 3.12 | 12/12 | 0.931 | 0.927 | 0.973 | 0.824 | 0.860 |
| Ubuntu WSL | 3.13 | 48/48 | 0.521 | 0.531 | 0.962 | 0.295 | 0.318 |
| Ubuntu WSL | 3.14 | 12/12 | 0.934 | 0.914 | 0.968 | 0.826 | 0.830 |
| Ubuntu WSL | 3.15 | 12/12 | 0.926 | 0.915 | 1.009 | 0.819 | 0.829 |

The [per-cell CSV](data/automatic_inference_230.csv) contains the three
block ratios for each timed cell and both paired A/A controls. Retain the rows
with `timed=1`, group by environment and ABI, then take the median of the three
ratios for each cell and metric. Take the median across cells to reproduce the
table, or the maximum for its largest-p95 column. Each block contains 201
timed calls per arm. A ratio below 1 means lower latency. The CSV preserves
the original gate decisions, including the p95 limits. The largest observed
WSL CPython 3.15 ratio against C++ is above 1 and within its original gate.

These are comparisons with Python and the explicit C++ reference in the
automatic-reader protocol. They describe the measured requests and environments.
The physical Windows 32-row multiclass p95 measurement for the automatic reader
was not executed. The historical physical result of 1.08489× against a 1.05×
limit belongs to an earlier reader.

## Historical explicit C++ comparison against 2.2.0

This engineering panel replays three frozen synthetic fitted models with no new
fit on a Windows x86-64 host with CPython 3.12.10 and one numerical thread.
Inputs and fitted state are shared across releases. Each task uses batches of
1, 32, 512 and 4,096. There are three rotated blocks and 31 timed invocations
per path per block. The repeated query rows are not independent datasets.

The [per-case table](data/inference_230.csv) reports all five release/backend
profiles separately. It includes median, p95, throughput, first prediction
after reader selection, setup and retained input bytes for prepared inputs.
RSS and peak working set describe the process, including interpreter and
dependencies. They do not measure the model alone.

| Path | Cases | Median ratio, 2.3.0 C++ / 2.2.0 Python | p95 ratio |
|---|---:|---:|---:|
| predict | 12 | 0.793 | 0.732 |
| encode | 12 | 0.994 | 0.988 |
| read | 12 | 0.268 | 0.317 |
| combined | 12 | 0.799 | 0.744 |
| prepared | 12 | 0.578 | 0.547 |

Ratios are medians of paired per-case ratios. Less than one means lower time.
The common raw predict path has a median ratio of **1.004**
against 2.1.0 C++, with a range of **0.368–1.549**.
The direct table includes slower as well as faster cases. A prepared request
can amortize setup across repeated calls. A single raw call pays for encoding
and may see much less benefit than the coded reads.

All scored outputs compared with the frozen reference met the recorded
bitwise checks. The public development [benchmark overview](README.md) retains
the predictive scores, costs, and limitations of the versions that produced
them. The inference panel adds no new evidence of predictive superiority.
