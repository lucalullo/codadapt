"""Verify the source-only serving path using the repository's synthetic snapshots."""

import json
from pathlib import Path
import struct
import subprocess
import sys

import pandas as pd
import pytest

from codadapt import CodAdaptClassifier, CodAdaptRegressor


ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "extensions/serving"
CLI = EXTENSION / "tools/serving.py"
FIXTURES = ROOT / "tests/fixtures"


def command(*args):
    guard = """
import runpy, sys

class StdlibGuard:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in ('codadapt', 'numpy', 'pandas', 'scipy', 'sklearn'):
            raise RuntimeError('Serving attempted a scientific import: ' + name)

sys.meta_path.insert(0, StdlibGuard())
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", guard, str(CLI), *map(str, args)],
                            capture_output=True, check=True, timeout=30)
    return [json.loads(row) for row in result.stdout.splitlines()]


def bits(value):
    return b"".join(struct.pack("<d", x) for x in value)


@pytest.mark.parametrize("task", ("binary", "multiclass", "regression"))
def test_source_extension_exports_and_serves_without_scientific_imports(tmp_path, monkeypatch, task):
    monkeypatch.syspath_prepend(str(EXTENSION / "tools"))
    monkeypatch.syspath_prepend(str(EXTENSION))
    from export_image import export_snapshot

    snapshot = FIXTURES / f"{task}.pkl"
    trusted = (FIXTURES / f"{task}.sha256").read_text().strip()
    data = json.loads((FIXTURES / f"{task}.json").read_bytes())
    model_class = CodAdaptRegressor if task == "regression" else CodAdaptClassifier
    native = model_class.load(snapshot, expected_sha256=trusted)
    limit = 8
    rows = data["rows"][:limit]
    expected = native.predict_all(pd.DataFrame(rows, columns=data["columns"]))
    image = tmp_path / "model.zlib"
    receipt = export_snapshot(snapshot, trusted, image)
    options = ["--model", image, "--sha256", receipt["sha256"]]
    schema, = command("inspect", *options)
    assert schema["task"] == task and schema["columns"] == data["columns"]
    batch = tmp_path / "batch.json"
    named_rows = [dict(reversed(list(zip(data["columns"], row, strict=True)))) for row in rows]
    batch.write_text(json.dumps(named_rows), encoding="utf-8")
    actual = command("predict", *options, "--rows", batch, "--compiled-addresses")
    for i, out in enumerate(actual):
        if task == "regression":
            assert bits(out["scores"]) == bits([expected[0][i]])
            assert out["prediction"] == expected[0][i] and not out["probabilities"]
        else:
            assert bits(out["scores"]) == bits([expected[0][i]] if task == "binary" else expected[0][i])
            assert out["probabilities"] == pytest.approx(expected[1][i], abs=2e-15, rel=0)
            assert out["prediction"] == expected[2][i]
    assert len(actual) == limit
    if task == "multiclass":
        key, ledger, row = (tmp_path / name for name in ("demo.key", "audit.db", "row.json"))
        key.write_bytes(bytes(range(32)))  # synthetic test key, never for a real archive
        row.write_text(json.dumps(rows[0]), encoding="utf-8")
        transaction = [*options, "--key", key, "--archive", ledger]
        emitted = command("issue", *transaction, "--rows", batch, "--create", "--compiled-addresses")
        replay, = command("replay", *transaction, emitted[0]["receipt"], "--row", row)
        assert replay["output"] == emitted[0]["output"] == actual[0]
        assert bits([head["score"] for head in replay["trace"]["heads"]]) == bits(actual[0]["scores"])
