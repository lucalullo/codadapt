# Native inference sources

The C++ reader is based on the authenticated source from CodAdapt 2.1.0.
It preserves the accumulation order and uses strict floating-point compilation.
Native wheels contain the pybind11 copyright and BSD-3-Clause notice. They
require a compatible standard-GIL CPython ABI. No compiler is needed to install
a compatible wheel. Native plans are selected automatically on eligible requests.

To build a native wheel on an applicable x86-64 Windows or glibc Linux toolchain:

```bash
python -m pip install -r requirements/native-build.txt
python -B tools/build_native_release.py --work native-work --dist native-dist
```

On Linux, build in a reproducible environment and let auditwheel verify and
repair the manylinux_2_34 policy. Tools are build dependencies and are not
bundled in the CodAdapt wheel. See [installation](../docs/INSTALLATION.md) and
[compatibility](../docs/COMPATIBILITY.md).
