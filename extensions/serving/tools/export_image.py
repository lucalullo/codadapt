"""Convert a fitted CodAdapt estimator into an authenticated, data-only image."""

import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import zlib

from replay_serving import (MODEL_LIMIT, STATE_LIMIT, canonical, digest_bytes, equal,
                            read_bounded, reader_code, sha256)


def local_scalar(value):
    import numpy as np
    import pandas as pd
    from codadapt.preprocessing import _BooleanKey

    if isinstance(value, _BooleanKey):
        return value == _BooleanKey.TRUE
    if isinstance(value, np.generic):
        value = value.item()
    if value is pd.NA or type(value) is float and math.isnan(value):
        return None
    if value is None or type(value) in (str, bool, int, float):
        return value
    raise TypeError(f"Unsupported model scalar: {type(value).__name__}")


def image(model, task, source_sha):
    """The CP90 wire schema shared with the historical fixture converter."""
    import codadapt

    enc = model.shared_encoder_
    sr = reader_code()
    schemas = []
    for s in enc.schemas_:
        if s["kind"] == "numeric":
            schemas.append({"kind": "numeric", "thresholds": s["thresholds"].tolist(),
                            "missing": int(s["missing_bucket"])})
        elif s["kind"] == "categorical":
            schemas.append({"kind": "categorical", "vocabulary": [
                [sr.tag(local_scalar(k)), int(v)] for k, v in s["vocabulary"].items()],
                "observed": [sr.tag(local_scalar(k)) for k in sorted(s["observed_categories"], key=repr)],
                **{name: int(s[name + "_bucket"]) for name in ("missing", "rare", "unknown")}})
        else:
            raise ValueError("unsupported fitted feature kind")
    heads = [(h.intercept, h.levels) for h in model._heads_] if task == "multiclass" else [(model.intercept_, model.levels_)]
    banks = [{"intercept": float(intercept), "levels": [{
        "single": [[int(f), table.tolist()] for f, table in zip(
            level.get("main_features", range(len(level["main_tables"]))), level["main_tables"], strict=True)],
        "interaction": [[fs.tolist(), [book.tolist() for book in books], table.tolist()]
                        for fs, books, table in zip(level["groups"], level["codes"], level["tables"], strict=True)],
    } for level in levels]} for intercept, levels in heads]
    columns = range(len(schemas)) if enc._columns_ is None else enc._columns_
    # This producer tag names the CP90 wire contract. The conversion runtime is recorded separately.
    return {"format": sr.FORMAT, "producer": "2.2.0", "conversion_runtime": codadapt.__version__, "source_model_SHA256": source_sha,
            "task": task, "columns": [local_scalar(x) for x in columns], "schemas": schemas,
            "classes": [local_scalar(label) for label in model.classes_] if task != "regression" else [],
            "maps": [[item.tolist() for item in maps] for maps in enc.level_mappings_],
            "support": [[v.tolist() for v in level.support_] for level in enc.level_views_], "banks": banks}


def validate_wire(state, fine_sizes, table_size):
    width = len(state["columns"])
    if not 1 <= width <= 512 or len(set(state["columns"])) != width:
        raise ValueError("CP90 requires 1–512 uniquely identified columns")
    if not state["maps"] or len(state["maps"]) != len(state["support"]):
        raise ValueError("incompatible encoder levels")
    for maps, support in zip(state["maps"], state["support"], strict=True):
        for mapping, mask, fine_size in zip(maps, support, fine_sizes, strict=True):
            if len(mapping) != fine_size or not mapping or min(mapping) < 0 or max(mapping) >= len(mask):
                raise ValueError("incompatible bucket mapping")
    count = len(state["classes"]) if state["task"] == "multiclass" else 1
    if len(state["banks"]) != count:
        raise ValueError("incompatible number of heads")
    for bank in state["banks"]:
        if len(bank["levels"]) > len(state["maps"]):
            raise ValueError("head has no matching encoder level")
        for level, maps in zip(bank["levels"], state["maps"]):
            for f, table in level["single"]:
                if not 0 <= f < width or len(table) <= max(maps[f]):
                    raise ValueError("incompatible unary table")
            for features, books, table in level["interaction"]:
                if not features or not table or len(table) != table_size:
                    raise ValueError("incompatible interaction table")
                for f, book in zip(features, books, strict=True):
                    if not 0 <= f < width or len(book) <= max(maps[f]):
                        raise ValueError("incompatible interaction codebook")


def export_fitted(model, destination, *, source_sha256=None):
    """Write a new CP90 image from a supported, fitted CodAdapt 2.3.0 estimator."""
    import codadapt

    if codadapt.__version__ != "2.3.0":
        raise ValueError("export requires CodAdapt 2.3.0 in the model-building environment")
    if type(model) not in (codadapt.CodAdaptClassifier, codadapt.CodAdaptRegressor):
        raise ValueError("export requires a native CodAdapt estimator")
    if getattr(model, "_is_fitted_", False) is not True:
        raise ValueError("fit the estimator before exporting it")
    if source_sha256 is not None and len(digest_bytes(source_sha256)) != 32:
        raise ValueError("invalid source snapshot SHA-256")
    if type(model) is codadapt.CodAdaptRegressor:
        task = "regression"
    elif len(model.classes_) == 2:
        task = "binary"
    elif len(model.classes_) > 2 and hasattr(model, "_ovr_artifact_"):
        task = "multiclass"
    else:
        raise ValueError("unsupported classifier layout")
    state = image(model, task, source_sha256)
    validate_wire(state, model.shared_encoder_.n_buckets_, model.table_size)
    wire = canonical(state)
    if len(wire) > STATE_LIMIT:
        raise ValueError("exported state exceeds the CP90 decoded-size limit")
    raw = zlib.compress(wire, 6)
    if len(raw) > MODEL_LIMIT:
        raise ValueError("exported image exceeds the CP90 file-size limit")
    path = Path(destination)
    stream = NamedTemporaryFile(dir=path.parent, prefix=".codadapt-", suffix=".tmp", delete=False)
    staged = Path(stream.name)
    try:
        with stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "nt":
            os.rename(staged, path)
        else:
            os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)
    return {"path": str(path), "sha256": sha256(raw).hexdigest(), "bytes": len(raw),
            "task": task, "columns": state["columns"], "kinds": [s["kind"] for s in state["schemas"]],
            "classes": state["classes"], "source_snapshot_sha256": source_sha256}


def export_snapshot(snapshot, expected_sha256, destination):
    """Verify the trusted source digest before deserializing the native snapshot."""
    import codadapt
    from codadapt._serialization import MAGIC, decode_model, restore

    if codadapt.__version__ != "2.3.0":
        raise ValueError("export requires CodAdapt 2.3.0 in the model-building environment")
    trusted = digest_bytes(expected_sha256)
    if len(trusted) != 32:
        raise ValueError("expected a trusted source snapshot SHA-256")
    raw = read_bounded(snapshot, 33 << 20)
    equal(sha256(raw).digest(), trusted, "source snapshot digest mismatch")
    model = decode_model(raw) if raw.startswith(MAGIC) else restore(raw)
    return export_fitted(model, destination, source_sha256=trusted.hex())
