import copy
import importlib.util

import pytest

from codadapt.backends import inference_backend
from codadapt._inference import _BACKEND, _active_backend
from codadapt.serving import _contract


def test_auto_selection_and_context_restoration():
    before = _BACKEND.get()
    with inference_backend("python"):
        with inference_backend("auto"):
            assert _BACKEND.get() == "auto"
        assert _BACKEND.get() == "python"
    assert _BACKEND.get() == before


def test_automatic_producer_legacy_pair_is_bound_to_its_dispatch_profile():
    current = _contract.producer()
    profile = _contract.CONTRACT["native_sources"]["codadapt/_automatic_numeric.py"]
    own = _contract.LEGACY_230_AUTOMATIC[profile]
    other, = (value for key, value in _contract.LEGACY_230_AUTOMATIC.items() if key != profile)
    current["contract_sha256"], current["native_source_sha256"] = own
    _contract.validate_producer(current, "2.3.0")
    current["native_source_sha256"] = other[1]
    with pytest.raises(ValueError, match="native_source_sha256"):
        _contract.validate_producer(current, "2.3.0")
    current["contract_sha256"] = other[0]
    with pytest.raises(ValueError, match="contract_sha256"):
        _contract.validate_producer(current, "2.3.0")


def test_explicit_native_is_never_silent_fallback():
    if importlib.util.find_spec("codadapt._native_kernel") is None:
        with pytest.raises(RuntimeError, match="not built"):
            with inference_backend("native"):
                pytest.fail("Native was requested with no extension installed")
    else:
        with inference_backend("native"):
            assert _active_backend() == "native"


def test_legacy_producer_pair_is_version_bound():
    legacy = _contract.producer()
    legacy["contract_sha256"], legacy["native_source_sha256"] = _contract.LEGACY_220
    _contract.validate_producer(legacy, "2.2.0")
    with pytest.raises(ValueError, match="contract_sha256"):
        _contract.validate_producer(legacy, _contract.CONTRACT["native_version"])
    mixed = copy.deepcopy(legacy)
    mixed["native_source_sha256"] = _contract.producer()["native_source_sha256"]
    with pytest.raises(ValueError, match="native_source_sha256"):
        _contract.validate_producer(mixed, "2.2.0")


def test_candidate_producer_pair_requires_exact_candidate_identity():
    legacy = _contract.producer()
    legacy["contract_sha256"], legacy["native_source_sha256"] = _contract.LEGACY_230_CANDIDATE
    _contract.validate_producer(legacy, "2.3.0rc1")
    for version in ("2.2.0", "2.3.0", "other"):
        with pytest.raises(ValueError):
            _contract.validate_producer(legacy, version)
