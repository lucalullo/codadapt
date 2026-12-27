"""Wrap a locally authenticated native build in a private, ABI-specific wheel."""

import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import sysconfig
import zipfile

import release_backend as backend


PYBIND11_LICENSE = "native/PYBIND11_LICENSE.txt"
PYBIND11_LICENSE_SHA256 = "83965b843b98f670d3a85bd041ed4b372c8ec50d7b4a5995a83ac697ba675dcb"


def native_payload(blob, extension_name, python_tag, platform_tag):
    payload = backend.wheel_payload()
    payload.pop(f"{backend.DIST}/RECORD")
    if platform_tag.startswith("linux_") or platform_tag.startswith("manylinux_"):
        dispatch = "codadapt/_automatic_numeric.py"
        windows_and_linux = b'sys.platform in {"linux", "win32"}'
        if payload[dispatch].count(windows_and_linux) != 1:
            raise ValueError("Unexpected native platform declaration")
        payload[dispatch] = payload[dispatch].replace(windows_and_linux, b'sys.platform == "linux"')
        contract_path = "codadapt/serving/source_contract.json"
        contract = json.loads(payload[contract_path])
        hashes = contract["native_sources"]
        hashes[dispatch] = hashlib.sha256(payload[dispatch]).hexdigest()
        contract["native_source_sha256"] = hashlib.sha256(
            json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        payload[contract_path] = (json.dumps(contract, ensure_ascii=False, indent=2) + "\n").encode()
    payload[f"codadapt/{extension_name}"] = blob
    capability = {
        "schema": 1, "reader": "read-plan-numeric-compact", "abi": python_tag,
        "sha256": hashlib.sha256(blob).hexdigest(),
    }
    payload["codadapt/native_plan_capability.json"] = (json.dumps(capability, indent=2) + "\n").encode()
    return payload


def build_native_wheel(extension, digest, destination):
    if sys.implementation.name != "cpython" or sysconfig.get_config_var("Py_GIL_DISABLED"):
        raise ValueError("This kernel requires standard-GIL CPython")
    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    if extension.name != "_native_kernel" + suffix:
        raise ValueError("Extension filename does not match the builder's interpreter ABI")
    blob = extension.read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("Extension SHA-256 disagrees with its build receipt")
    if sys.platform == "win32" and blob[:2] != b"MZ" or sys.platform.startswith("linux") and blob[:4] != b"\x7fELF":
        raise ValueError("Extension format does not match the builder's platform")
    if sys.platform not in {"win32", "linux"}:
        raise ValueError("This private binary packer has qualified targets on Windows and Linux only")
    python_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    platform_tag = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    return write_native_wheel(blob, extension.name, python_tag, platform_tag, destination)


def write_native_wheel(blob, extension_name, python_tag, platform_tag, destination):
    tag = f"{python_tag}-{python_tag}-{platform_tag}"
    payload = native_payload(blob, extension_name, python_tag, platform_tag)
    record = f"{backend.DIST}/RECORD"
    pybind11_license = (Path(__file__).resolve().parents[1] / PYBIND11_LICENSE).read_bytes()
    if hashlib.sha256(pybind11_license).hexdigest() != PYBIND11_LICENSE_SHA256:
        raise ValueError("Unexpected pybind11 notice")
    payload[f"{backend.DIST}/licenses/{PYBIND11_LICENSE}"] = pybind11_license
    metadata_file = f"{backend.DIST}/METADATA"
    headers, separator, body = payload[metadata_file].partition(b"\n\n")
    if not separator or b"License-Expression: MIT" not in headers.splitlines():
        raise ValueError("Unexpected pure distribution metadata")
    headers = headers.replace(b"License-Expression: MIT\n", b"License-Expression: MIT AND BSD-3-Clause\n", 1)
    payload[metadata_file] = headers + f"\nLicense-File: {PYBIND11_LICENSE}".encode() + separator + body
    payload[f"{backend.DIST}/WHEEL"] = (
        f"Wheel-Version: 1.0\nGenerator: codadapt-native-pack\nRoot-Is-Purelib: false\nTag: {tag}\n"
    ).encode()
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    for name, value in sorted(payload.items()):
        checksum = base64.urlsafe_b64encode(hashlib.sha256(value).digest()).decode().rstrip("=")
        writer.writerow((name, "sha256=" + checksum, len(value)))
    writer.writerow((record, "", ""))
    payload[record] = stream.getvalue().encode()
    destination.mkdir(parents=True, exist_ok=True)
    out = destination / f"{backend.SDIST}-{tag}.whl"
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, value in sorted(payload.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, value, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("extension", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(build_native_wheel(args.extension, args.sha256, args.destination))
