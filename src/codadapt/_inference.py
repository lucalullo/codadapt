"""Private inference boundary: no training dispatch, no serialized native state."""
from contextlib import contextmanager
from contextvars import ContextVar
from importlib import import_module
from weakref import ref

from ._training import predict_coded_memory_buckets as python_predict

_BACKEND = ContextVar("codadapt_private_inference_backend", default="auto")
_SINGLE_PLANS = {}


def _single_plan(model):
    entry = _SINGLE_PLANS.get(id(model))
    if entry is not None and entry[0]() is model:
        return entry[1]
    return None


def _remember_single_plan(model, plan):
    key = id(model)

    def discard(dead):
        current = _SINGLE_PLANS.get(key)
        if current is not None and current[0] is dead:
            _SINGLE_PLANS.pop(key, None)

    _SINGLE_PLANS[key] = ref(model, discard), plan


def _forget_single_plan(model):
    _SINGLE_PLANS.pop(id(model), None)


@contextmanager
def inference_backend(name):
    """Select automatic inference or explicitly select Python or the native reader.

    Automatic inference uses a native plan for supported requests on a
    compatible native installation and otherwise uses the Python reader.
    """
    if name not in {"auto", "python", "native"}:
        raise ValueError("Expected auto, python or native backend")
    if name == "native":
        _load_native()  # Fail before a run, never quietly label Python as native.
    token = _BACKEND.set(name)
    try:
        yield
    finally:
        _BACKEND.reset(token)


def _load_native():
    try:
        module = import_module("codadapt._native_kernel")
    except ModuleNotFoundError as error:
        if error.name != "codadapt._native_kernel":
            raise
        raise RuntimeError("CodAdapt native extension is not built in this laboratory") from error
    if module.contract_version != 1:
        raise RuntimeError("Unsupported CodAdapt native kernel contract")
    return module


def _active_backend():
    """Resolve the backend for low-level reads outside automatic plans."""
    selected = _BACKEND.get()
    if selected == "auto":
        return "python"
    return selected


def predict_coded_memory_buckets(levels, encoders, z_levels, intercept, table_size):
    if _active_backend() == "python":
        return python_predict(levels, encoders, z_levels, intercept, table_size)
    return _load_native().predict_head(levels, [e.support_ for e in encoders],
                                      z_levels, intercept, table_size)
