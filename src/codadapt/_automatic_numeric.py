"""Use the authenticated native plan for supported automatic inference."""

from functools import lru_cache
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import sys

import numpy as np

from ._batching import _METHODS, THRESHOLD, BucketEncoder
from ._inference import _load_native, _remember_single_plan, _single_plan

_DTYPES = (np.dtype("float32"), np.dtype("float64"))
_BUCKET_DTYPE = np.dtype("uint16")
_NATIVE_PROFILE = sys.implementation.name == "cpython" and sys.platform in {"linux", "win32"}


@lru_cache(maxsize=1)
def _plan_type():
    if not _NATIVE_PROFILE:
        return None
    spec = find_spec("codadapt._native_kernel")
    if spec is None or spec.origin is None:
        return None
    library = Path(spec.origin)
    capability = library.with_name("native_plan_capability.json")
    if not capability.is_file():
        return None
    if json.loads(capability.read_bytes()) != {
        "schema": 1,
        "reader": "read-plan-numeric-compact",
        "abi": f"cp{sys.version_info.major}{sys.version_info.minor}",
        "sha256": sha256(library.read_bytes()).hexdigest(),
    }:
        raise RuntimeError("Invalid native numeric reader capability")
    plan_type = getattr(_load_native(), "ReadPlan", None)
    if plan_type is None or not all(hasattr(plan_type, name) for name in ("encode_numeric_levels", "remap_rows")):
        raise RuntimeError("Native reader lacks the declared numeric plan")
    return plan_type


def _ordinary_ladder(encoder, x):
    if not _NATIVE_PROFILE or x.ndim != 2 or x.dtype not in _DTYPES or len(x) >= THRESHOLD:
        return None
    if (type(encoder) is not BucketEncoder or encoder._fit_dataframe_
            or x.shape[1] != encoder.n_features_in_
            or any(name in vars(encoder) or getattr(BucketEncoder, name) is not method
                   for name, method in _METHODS.items())
            or not all(schema["kind"] == "numeric" for schema in encoder.schemas_)):
        return None
    plan_type = _plan_type()
    if plan_type is None:
        return None
    validated = encoder._validate_input(x)
    ladder = plan_type.encode_numeric_levels(validated, encoder.schemas_, encoder.level_mappings_)
    if ladder is None:
        return None
    return plan_type, ladder


def numeric_scores(artifact, x):
    encoder = artifact.shared_state.encoder
    if any(head.shared_state.encoder is not encoder for head in artifact.heads):
        return None
    encoded = _ordinary_ladder(encoder, x)
    if encoded is None:
        return None
    plan_type, ladder = encoded
    return _planned_scores(artifact, encoder, ladder, plan_type)


def numeric_single_scores(model, x):
    encoder = model.shared_encoder_
    encoded = _ordinary_ladder(encoder, x)
    if encoded is None:
        return None
    plan_type, ladder = encoded
    return _single_scores(model, model, ladder, plan_type, external=True)


def prepared_scores(artifact, encoder, ladder):
    """Reuse the read plan after the session performs its original remapping."""
    if (artifact.shared_state.encoder is not encoder or not ladder
            or ladder[0].dtype != _BUCKET_DTYPE
            or any(head.shared_state.encoder is not encoder for head in artifact.heads)):
        return None
    plan_type = _plan_type()
    if plan_type is None:
        return None
    return _planned_scores(artifact, encoder, ladder, plan_type)


def warm_mixed_scores(artifact, encoder, ladder):
    """Score canonical codes when the native capability has already been resolved."""
    if (not _plan_type.cache_info().currsize
            or type(encoder) is not BucketEncoder
            or any(name in vars(encoder) or getattr(BucketEncoder, name) is not method
                   for name, method in _METHODS.items())):
        return None
    return prepared_scores(artifact, encoder, ladder)


def warm_single_dataframe_scores(model, request):
    """Apply the authenticated single-head plan to a canonical mixed DataFrame."""
    if not _plan_type.cache_info().currsize:
        return None
    encoder = model.shared_encoder_
    from .preprocessing import _mixed_frame_column

    if "level_mappings_" not in vars(encoder) or _mixed_frame_column(request, encoder) is None:
        return None
    plan_type = _plan_type()
    if plan_type is None:
        return None
    finest = encoder._transform(request, checked_mixed=True)
    remap = sys.modules["codadapt._native_kernel"].remap_all_rows
    ladder = remap(finest, encoder.level_mappings_)
    if ladder is None:
        ladder = encoder._remap_levels(finest)
    if not ladder or any(level.dtype != _BUCKET_DTYPE for level in ladder):
        from ._inference import predict_coded_memory_buckets

        return predict_coded_memory_buckets(
            model.levels_, model.encoders_, ladder, model.intercept_, model.table_size
        )
    return _single_scores(model, model, ladder, plan_type, external=True)


def prepared_single_scores(session, rows):
    """Gather and remap saved fine codes without copying an intermediate matrix."""
    model = session._native
    encoder = model.shared_encoder_
    mappings = encoder.level_mappings_
    if (session._codes.dtype != _BUCKET_DTYPE or not rows.dtype.isnative or not mappings
            or type(encoder) is not BucketEncoder):
        return None
    plan_type = _plan_type()
    if plan_type is None:
        return None
    ladder = plan_type.remap_rows(session._codes, rows, mappings)
    return _single_scores(session, model, ladder, plan_type)


def _single_scores(owner, model, ladder, plan_type, *, external=False):
    records = ((model.levels_, model.intercept_, model.table_size),)
    supports = tuple(view.support_ for view in model.encoders_)
    return _read_scores(owner, ladder, plan_type, model.shared_encoder_.n_features_in_,
                        records, supports, external=external)


def _planned_scores(artifact, encoder, ladder, plan_type):
    width = encoder.n_features_in_
    supports = tuple(view.support_ for view in encoder.level_views_)
    records = tuple((head.levels, head.intercept, head.table_size) for head in artifact.heads)
    return _read_scores(artifact, ladder, plan_type, width, records, supports)


def _read_scores(owner, ladder, plan_type, width, records, supports, *, external=False):
    entry = _single_plan(owner) if external else getattr(owner, "_numeric_plan", None)
    if entry is not None:
        plan, old_records, old_width = entry
        if width == old_width and len(records) == len(old_records) and all(
            levels is old_levels and intercept is old_intercept and size is old_size
            for (levels, intercept, size), (old_levels, old_intercept, old_size)
            in zip(records, old_records, strict=True)
        ):
            result = plan.predict(ladder, supports)
            if result is not None:
                return result
    if len(records) > 1:
        plan_type = getattr(plan_type, "OVRReadPlan", plan_type)
    plan = plan_type(records, supports, width)
    result = plan.predict(ladder, supports)
    if result is None:
        raise RuntimeError("Native numeric plan changed during construction")
    entry = plan, records, width
    if external:
        _remember_single_plan(owner, entry)
    else:
        owner._numeric_plan = entry
    return result
