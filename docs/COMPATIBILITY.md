# Compatibility

## Package and locally verified profiles

CodAdapt 2.3.0 declares Python **>=3.12** and provides a universal pure-Python
distribution. Native wheels use standard-GIL CPython and have explicit platform
and ABI tags. The default inference selects a native plan for supported requests
on compatible native installations.

The matrix identifies the verified environments for the automatic reader.
Container and WSL measurements cover their respective environments.

| Platform | CPython | Pure Python wheel | Native wheel |
|---|---|---|---|
| Windows Server Core x86-64, Hyper-V container | 3.12–3.15 | — | 192 bit-for-bit parity checks and 192 performance gates passed across the four native profiles. |
| Windows 11 x86-64, physical host | 3.15.2 | — | The 32-row multiclass p95 measurement for this reader was not executed under the host's application-control policy. |
| Ubuntu 24.04 WSL x86-64 | 3.12–3.15 | Isolated fallback tests | 192 bit-for-bit parity checks and 84 performance gates passed. The installed runtime suites recorded 885 passes, four skips and four expected failures per ABI. |
| macOS, Linux ARM64, Windows ARM64 and free-threaded Python | — | No estimator qualification claimed | No native qualification claimed |

An em dash indicates that this table supplies no separate pure-wheel qualification
for that environment. Historical Windows client results for earlier readers do
not qualify the automatic reader.

Windows native wheels link to the compatible CPython DLL and Microsoft Visual C++
runtime. For all four Linux wheels, the WSL x86-64 host loader resolved the final
ELF dependencies using only its glibc 2.39 system libraries. The extensions have
no embedded RPATH or RUNPATH. The audited manylinux policy is glibc 2.34.
Runtime at that exact minimum was outside the local test profile.
See the [native guide](../native/README.md) and [installation](INSTALLATION.md).

## Migration from 2.1.0

The public estimator names, default learner, class order, supported input schema
and weights are preserved. Python 3.10/3.11 belong to older releases.
On the qualified pandas 2.2.3 path, the restricted reader can restore supported
legacy nonmissing string indexes. Preserve original models and their environments
for rollback. See [persistence](PERSISTENCE.md).

## Native and experimental functionality

The explicit C++ context reports an unavailable or incompatible extension.
Without an eligible native plan, prediction uses Python. If a security policy
rejects loading the installed native module, use the pure wheel or explicitly
select Python. The `codadapt.experimental` APIs
retain their opt-in status. The producer-bound `codadapt.serving` package is
included. The [standalone serving extension](../extensions/serving/README.md)
lives in a separate directory in the repository and source distribution. Its
data-only reader and audit CLI run with Python’s standard library. Export requires
the CodAdapt 2.3.0 model-building environment. The extension is outside the wheels.

See [qualification](../qualification/README.md) for test scope and
[release verification](../release/README.md) for the release procedure.
