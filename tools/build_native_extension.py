"""Compile the native reader with strict floating point and baseline CPU flags."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys
import sysconfig

from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import Distribution

ROOT = Path(__file__).resolve().parents[1]


def compile_extension(work):
    if sys.implementation.name != "cpython" or sysconfig.get_config_var("Py_GIL_DISABLED"):
        raise SystemExit("Native reader requires standard-GIL CPython")
    if sys.platform not in {"win32", "linux"}:
        raise SystemExit("No qualified native build recipe for this platform")
    flags = ["/O2", "/fp:strict"] if sys.platform == "win32" else ["-O3", "-fno-fast-math", "-ffp-contract=off"]
    units = ("native/g/memory_read.cpp", "native/o/memory_read.cpp", "native/mixed_remap.cpp")
    module = Pybind11Extension(
        "codadapt._native_kernel", [str(ROOT / unit) for unit in units],
        cxx_std=17, extra_compile_args=flags,
    )
    dist = Distribution({"name": "codadapt", "ext_modules": [module], "cmdclass": {"build_ext": build_ext}})
    cmd = dist.get_command_obj("build_ext")
    cmd.build_lib = str(work / "extension")
    cmd.build_temp = str(work / "objects")
    cmd.force = True
    dist.run_command("build_ext")
    binary = Path(cmd.get_ext_fullpath(module.name)).resolve()
    data = {"extension": str(binary), "sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "source_sha256": {unit: hashlib.sha256((ROOT / unit).read_bytes()).hexdigest() for unit in
                              (*units, "native/g/numeric_levels.h", "native/g/read_plan.h", "native/o/read_plan.h")},
            "python": platform.python_version(), "arch": platform.machine(), "flags": flags}
    (work / "BUILD.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    compile_extension(args.work)


if __name__ == "__main__":
    main()
