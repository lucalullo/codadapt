"""Offline, reference-dependent raw score contrasts for verified serving images."""

import argparse
import json
import math
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent)]
from replay_serving import FRAME_LIMIT, Model, canonical
from serving import ordered_row, read_json


def _tables(bank):
    for level in bank["levels"]:
        for _ in level["single"]:
            yield None
        yield from level["interaction"]


def _split(left, right, memory, support):
    level, _, features, old, _, a, _ = left
    new, d = right[3], right[5]
    changed = [f for f, x, y in zip(features, old, new, strict=True) if x != y]
    if len(features) > 2:
        raise ValueError("contrast supports only singleton and pair memories")
    if len(changed) < 2:
        return ([d - a if f in changed else 0.0 for f in features], 0.0)

    (i, j), (first, second), table = memory

    def lookup(x, y):
        if support[level][i][x] and support[level][j][y]:
            return table[(first[x] + second[y]) % len(table)]
        return 0.0

    b = lookup(new[0], old[1])
    c = lookup(old[0], new[1])
    return [b - a, c - a], math.fsum([d, -b, -c, a])


def _head(start, end, bank, support, width):
    singles = [[] for _ in range(width)]
    pairs = {}
    details = []
    for left, right, memory in zip(start["reads"], end["reads"], _tables(bank), strict=True):
        level, kind, features, old, address, a, valid = left
        _, _, _, new, dest, d, active = right
        parts, joint = _split(left, right, memory, support)
        for column, value in zip(features, parts, strict=True):
            singles[column].append(value)
        if len(features) == 2:
            pairs.setdefault(tuple(features), []).append(joint)
        details.append({
            "level": level, "kind": kind, "features": features,
            "codes": [old, new], "addresses": [address, dest],
            "supported": [valid, active], "values": [a, d],
            "alias": valid and active and old != new and address == dest,
            "individual": parts, "joint": joint,
        })
    individual = list(map(math.fsum, singles))
    shared = [{"features": list(key), "joint": math.fsum(values)} for key, values in pairs.items()]
    delta = end["score"] - start["score"]
    remainder = math.fsum([delta, *(-x for x in individual), *(-x["joint"] for x in shared)])
    return {"intercept": start["intercept"], "delta": delta, "individual": individual,
            "pairs": shared, "rounding": remainder, "reads": details}


def contrast(model, reference, row):
    """Compare two rows in raw head space. Treat returned codes as sensitive."""
    state = model.state
    columns = state["columns"]
    outputs, traces = [], []
    for item in (reference, row):
        output, trace = model.predict(ordered_row(item, columns), trace=True, check_arithmetic=True)
        outputs.append(json.loads(output))
        traces.append(json.loads(trace))
    heads = [_head(start, end, bank, state["support"], len(columns))
             for start, end, bank in zip(traces[0]["heads"], traces[1]["heads"], state["banks"], strict=True)]
    return {"model_sha256": model.digest.hex(), "task": state["task"], "columns": columns,
            "classes": state["classes"], "outputs": outputs, "heads": heads}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "sha256", "reference", "row"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    image = Model(args.model, args.sha256)
    print(canonical(contrast(image, read_json(args.reference, FRAME_LIMIT),
                             read_json(args.row, FRAME_LIMIT))).decode("ascii"))
