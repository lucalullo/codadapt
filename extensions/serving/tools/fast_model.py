"""Lossless inference plan over the addresses used by a frozen serving image."""

import json

from replay_serving import Model


_ENCODER = json.JSONEncoder(ensure_ascii=True, separators=(",", ":"), allow_nan=False)


class FastModel(Model):
    """Prepare indices once. Trace requests retain the authenticated reference reader."""

    def __init__(self, path, trusted_sha256):
        super().__init__(path, trusted_sha256)
        state = self.state
        active = [set() for _ in state["maps"]]
        for bank in state["banks"]:
            for use, head in zip(active, bank["levels"]):
                use.update(f for f, _ in head["single"])
                use.update(f for features, _, _ in head["interaction"] for f in features)
        used = [sorted(features) for features in active]
        slots = [{f: i for i, f in enumerate(features)} for features in used]
        self.maps = [tuple((f, maps[f]) for f in features)
                     for maps, features in zip(state["maps"], used, strict=True)]
        self.plan = []
        for bank in state["banks"]:
            heads = []
            for j, (head, slot) in enumerate(zip(bank["levels"], slots)):
                main = tuple((slot[f], table) for f, table in head["single"])
                interactions = tuple((tuple((slot[f], book, state["support"][j][f])
                                            for f, book in zip(features, books, strict=True)), table, len(table))
                                     for features, books, table in head["interaction"])
                heads.append((main, interactions))
            self.plan.append((bank["intercept"], tuple(heads)))

    def predict(self, row, trace=False, *, check_arithmetic=False):
        if trace:
            return super().predict(row, trace=True, check_arithmetic=check_arithmetic)
        try:
            fine = self.api.encode(self.state, row)
        except OverflowError as exc:
            raise ValueError("serving value outside the binary64 domain") from exc
        coarse = [[mapping[fine[feature]] for feature, mapping in maps] for maps in self.maps]
        scores = []
        for intercept, heads in self.plan:
            score = intercept
            for (singles, interactions), codes in zip(heads, coarse):
                for slot, table in singles:
                    score += table[codes[slot]]
                for bindings, table, size in interactions:
                    address = 0
                    for slot, book, support in bindings:
                        q = codes[slot]
                        if not support[q]:
                            score += 0.0
                            break
                        address += book[q]
                    else:
                        score += table[address % size]
            scores.append(score)
        task = self.state["task"]
        if task == "regression":
            probabilities, prediction = [], scores[0]
        elif task == "binary":
            q = self.api.sigmoid(scores[0])
            probabilities = [1-q, q]
            prediction = self.state["classes"][int(scores[0] > 0)]
        else:
            mass = [self.api.sigmoid(score) for score in scores]
            total = 0.0
            for value in mass:
                total += value
            if not 0 < total < float("inf"):
                raise FloatingPointError("OVR mass")
            probabilities = [v / total for v in mass]
            prediction = self.state["classes"][max(range(len(probabilities)), key=probabilities.__getitem__)]
        return _ENCODER.encode({"scores": scores, "probabilities": probabilities, "prediction": prediction}).encode("ascii"), None
