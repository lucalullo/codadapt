"""Lossless shared native multiclass prediction and persistence."""

import sys

import numpy as np

from ._core import addresses, sigmoid
from ._multiclass_packing import pack, unpack
from ._inference import _BACKEND, predict_coded_memory_buckets
from .preprocessing import _pool_categorical_strings


class CompactHead:
    __slots__ = ("shared_state", "intercept", "levels")

    def __init__(self, shared_state, intercept, levels):
        self.shared_state, self.intercept, self.levels = shared_state, intercept, levels

    @property
    def table_size(self):
        return self.shared_state.table_size

    def scores(self, z):
        s = self.shared_state
        return predict_coded_memory_buckets(
            self.levels, s.encoder.level_views_, z, self.intercept, s.table_size
        )


def probabilities(logits):
    p = sigmoid(logits)
    total = p.sum(axis=1, keepdims=True)
    if not np.isfinite(p).all() or np.any(total <= 0):
        raise FloatingPointError("Invalid OVR probability mass; no silent uniform repair")
    return p / total


class SharedState:
    __slots__ = ("encoder", "classes", "table_size", "params")

    def __init__(self, encoder, classes, table_size, params):
        self.encoder, self.classes, self.table_size, self.params = (
            encoder,
            classes,
            table_size,
            params,
        )


class Artifact:
    __slots__ = ("shared_state", "heads", "_numeric_plan")

    @classmethod
    def create(cls, encoder, classes, heads, params):
        result = cls()
        result.__setstate__(pack(encoder, classes, heads, params))
        return result

    def _shared_support_scores(self, z_levels, block_rows):
        size = len(z_levels[0])
        if size > block_rows or any(head.shared_state is not self.shared_state for head in self.heads):
            return np.column_stack([head.scores(z_levels) for head in self.heads])
        encoder = self.shared_state.encoder
        if encoder._fit_dataframe_:
            routing = sys.modules.get(f"{__package__}._automatic_numeric")
            warm_reader = getattr(routing, "warm_mixed_scores", None)
            if warm_reader is not None:
                scores = warm_reader(self, encoder, z_levels)
                if scores is not None:
                    return scores
        results = [np.full(size, head.intercept, dtype=np.float64) for head in self.heads]
        encoders = encoder.level_views_
        table_size = self.shared_state.table_size
        for pos, (encoder, z) in enumerate(zip(encoders, z_levels)):
            columns = {}
            for head, result in zip(self.heads, results):
                if pos >= len(head.levels):
                    continue
                level = head.levels[pos]
                main_features = level.get("main_features", range(len(level["main_tables"])))
                for feature, values in zip(main_features, level["main_tables"]):
                    result += values[z[:, feature]]
                for features, codes, values in zip(level["groups"], level["codes"], level["tables"]):
                    index = addresses(z, features, codes, table_size)
                    supported = np.ones(size, dtype=bool)
                    for feature in features:
                        column = columns.get(feature)
                        if column is None:
                            column = encoder.support_[feature][z[:, feature]]
                            columns[feature] = column
                        supported &= column
                    result += np.where(supported, values[index], 0.0)
        return np.column_stack(results)

    def decision_function(self, x):
        from ._batching import BLOCK_ROWS, decision
        auto = _BACKEND.get() == "auto"
        if type(x) is np.ndarray and auto:
            from ._automatic_numeric import numeric_scores
            scores = numeric_scores(self, x)
            if scores is not None:
                return scores
        if auto:
            return decision(self.shared_state.encoder, x,
                            lambda z: self._shared_support_scores(z, BLOCK_ROWS))
        return decision(self.shared_state.encoder, x,
                        lambda z: np.column_stack([h.scores(z) for h in self.heads]))

    def predict_proba(self, x):
        return probabilities(self.decision_function(x))

    def predict(self, x):
        return self.shared_state.classes[self.predict_proba(x).argmax(1)]

    def __getstate__(self):
        s = self.shared_state
        return pack(s.encoder, s.classes, self.heads, s.params)

    def __setstate__(self, wire):
        encoder, classes, records, table_size, params = unpack(wire)
        _pool_categorical_strings(encoder)
        self.shared_state = SharedState(encoder, classes, table_size, params)
        self.heads = tuple(
            CompactHead(self.shared_state, intercept, levels) for intercept, levels in records
        )
        self._numeric_plan = None
