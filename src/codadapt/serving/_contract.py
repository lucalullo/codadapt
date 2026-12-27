"""Source and producer identity checked before trusted predictive unpickling."""

import hashlib
import json
import platform
import struct
import sys
import sysconfig
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW = (HERE / "source_contract.json").read_bytes()
CONTRACT = json.loads(RAW)
CONTRACT_SHA256 = hashlib.sha256(RAW).hexdigest()
# Exact producer pair from the authenticated public 2.2.0 wheel.
LEGACY_220 = (
    "0d92a788ac22e847a7831bb74049b48c250d294828ecc0c2f18c01958ebabf90",
    "700c0c29503fcef3f6cdfe8f851b1bb496e6f265294805c092828bcc424040a3",
)
LEGACY_230_CANDIDATE = ("3470f2bd2fcb1b73f66b4923a2e6d007b9b5c622355486c7d9c4714d6d98945a",
    "ae95cb3f7a9f0853addf7cafed27f6f41dd4b4f7467f6c0663ec81444a5de416")
# Producer pair of the frozen 2.3.0 repository before persistence hardening.
LEGACY_230_RELEASE = (
    "db412add1d2a3c800f5eabfbd3b187858daa26cc3956b882965deb27fa6d4af2",
    "df145f206f90d8ac11166e67e3a2682228cc96fb9c4b7de484e24b56221698fc",
)
# Exact producer pair of the consolidated 2.3.0 repository.
LEGACY_230_CONSOLIDATED = (
    "781e37bb8c0e69ee08ce0c59b982c09302bb1a105361ccc62202ac87e66e1706",
    "958c8977d0c5be6d830cf421123a8b14a5c8d381755ebafd9e4da9208e359a1c",
)
# Producer pairs before the backend documentation refresh, by dispatch profile.
LEGACY_230_AUTOMATIC = {
    "9029bd8bced63a5445ca738fb3f2ba87a834ffd0cba7c29b58128a616196855c": (
        "87934ab09cead66fcf24146fe4d322d5644b1b7d7423d277f9fb41db650d903f",
        "7152a6149ce20ba4ef9f51fcf3eb6ab70710a9a237e361b6043e1ed2529ea1af",
    ),
    "9b1c16a9fd5f3d31b1f4bb21ccc0175eb80785b85a03cb054d1735f6e79c1486": (
        "206392e4a09c4e76e3fe06437a64db97b79f5260b3665bd05d987a3422307e37",
        "6b528f9ac1741abb2c1289555d7095ead37781014999b82780f512f2a6b7fbac",
    ),
}
for name, expected in CONTRACT["serving_sources"].items():
    if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
        raise ImportError("Private serving source integrity mismatch: " + name)


def producer():
    return dict(
        contract_sha256=CONTRACT_SHA256,
        native_source_sha256=CONTRACT["native_source_sha256"],
        python=list(sys.version_info[:3]),
        implementation=platform.python_implementation(),
        numpy=np.__version__,
        pandas=pd.__version__,
        byteorder=sys.byteorder,
        pointer_bits=struct.calcsize("P") * 8,
        GIL_disabled=bool(sysconfig.get_config_var("Py_GIL_DISABLED")),
        platform=sys.platform,
        machine=platform.machine(),
    )


def validate_producer(value, source_version=None):
    current = producer()
    if not isinstance(value, dict) or set(value) != set(current):
        raise ValueError("Unsupported producer metadata fields")
    if not (
        isinstance(value["python"], list)
        and len(value["python"]) == 3
        and all(type(v) is int and v >= 0 for v in value["python"])
    ):
        raise ValueError("Invalid producer Python version")
    if value["python"][:2] != current["python"][:2]:
        raise ValueError("Cross-Python-minor images require separate qualification")
    if source_version is None:
        source_version = CONTRACT["native_version"]
    if source_version == CONTRACT["native_version"]:
        expected = (
            (current["contract_sha256"], current["native_source_sha256"]),
            LEGACY_230_CONSOLIDATED,
            LEGACY_230_RELEASE,
        )
        previous = LEGACY_230_AUTOMATIC.get(CONTRACT["native_sources"].get("codadapt/_automatic_numeric.py"))
        if previous is not None:
            expected += (previous,)
    elif source_version == "2.2.0":
        expected = (LEGACY_220,)
    elif source_version == "2.3.0rc1":
        expected = (LEGACY_230_CANDIDATE,)
    else:
        raise ValueError("Unsupported producer source version")
    matching_sources = [native for contract, native in expected if contract == value["contract_sha256"]]
    if type(value["contract_sha256"]) is not str or not matching_sources:
        raise ValueError("Unsupported producer compatibility: contract_sha256")
    if type(value["native_source_sha256"]) is not str or value["native_source_sha256"] not in matching_sources:
        raise ValueError("Unsupported producer compatibility: native_source_sha256")
    for name in (
        "implementation",
        "numpy",
        "pandas",
        "byteorder",
        "pointer_bits",
        "GIL_disabled",
    ):
        if type(value[name]) is not type(current[name]) or value[name] != current[name]:
            raise ValueError("Unsupported producer compatibility: " + name)
    if current["implementation"] != "CPython" or current["GIL_disabled"]:
        raise ValueError("Only standard-GIL CPython is admitted")
    if (current["numpy"], current["pandas"]) not in {("2.5.4", "3.1.0"), ("1.26.4", "2.2.3"), ("2.3.5", "2.2.3")}:
        raise ValueError(
            "This serving contract requires a qualified NumPy/pandas dependency profile"
        )
    for name in ("platform", "machine"):
        if not isinstance(value[name], str) or not value[name]:
            raise ValueError("Invalid producer platform identity")
