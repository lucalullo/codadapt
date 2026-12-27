"""Build a wheel for the current host and verify a Linux policy tag with auditwheel."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

from build_native_extension import compile_extension
from package_native import build_native_wheel



def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    args.dist.mkdir(parents=True, exist_ok=True)
    state = compile_extension(args.work)
    target = args.dist if sys.platform == "win32" else args.work / "local-wheel"
    wheel = build_native_wheel(Path(state["extension"]), state["sha256"], target)
    if sys.platform == "linux":
        env = os.environ.copy()
        env["SOURCE_DATE_EPOCH"] = "1767225600"
        subprocess.run([sys.executable, "-m", "auditwheel", "repair", "--only-plat",
                        "--plat", "manylinux_2_34_x86_64", "--wheel-dir", str(args.dist), str(wheel)],
                       env=env, check=True)


if __name__ == "__main__":
    main()
