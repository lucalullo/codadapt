"""Exercise automatic and explicit inference on installed wheels with synthetic probes."""

import argparse
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd

import codadapt
from codadapt.backends import inference_backend
from codadapt._inference import _BACKEND, _active_backend, _single_plan


def signature(values):
    return [hashlib.sha256(np.asarray(value).tobytes()).hexdigest() for value in values]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=["native", "python"])
    args = parser.parse_args()
    assert codadapt.__version__ == "2.3.0"
    assert _BACKEND.get() == "auto"
    mode = args.mode
    if mode == "native":
        from codadapt import _native_kernel
        assert _native_kernel.contract_version == 1
        assert Path(_native_kernel.__file__).parent == Path(codadapt.__file__).parent
    else:
        try:
            with inference_backend("native"):
                raise AssertionError("Native unexpectedly available in pure environment")
        except RuntimeError as error:
            assert isinstance(error.__cause__, ModuleNotFoundError)
    state = {}
    rng = np.random.default_rng(42)
    raw = rng.standard_normal((192, 4))
    frame = pd.DataFrame(raw, columns=list("abcd"))
    frame["category"] = np.where(raw[:, 3] < 0, "red", "blue")
    frame.loc[::13, "d"] = np.nan
    frame.loc[160::7, "category"] = "heldout"
    target = raw[:, 0] + raw[:, 1] * raw[:, 2]
    with tempfile.TemporaryDirectory() as tmp:
        for task, y, cls in (
            ("binary", target > 0, codadapt.CodAdaptClassifier),
            ("multiclass", np.digitize(target, [-0.5, 0.5]), codadapt.CodAdaptClassifier),
            ("regression", target, codadapt.CodAdaptRegressor),
        ):
            model = cls(random_state=7, verbosity=0).fit(frame.iloc[:160], y[:160])
            q = frame.iloc[160:]
            def measure(m):
                result = m.predict_all(q)
                session = m.prepare_inference(q)
                assert signature(session.predict_rows(np.arange(len(q)))) == signature(result)
                if task == "regression":
                    assert signature((m.predict(q),)) == signature(result)
                else:
                    assert signature((m.decision_function(q), m.predict_proba(q), m.predict(q))) == signature(result)
                return signature(result)
            expected = measure(model)
            with inference_backend(mode):
                assert _active_backend() == mode
                assert measure(model) == expected
                path = Path(tmp) / (task + ".cda")
                model.save(path, compress=True)
                assert measure(cls.load(path)) == expected
            assert _BACKEND.get() == "auto"
            state[task] = expected
    automatic = codadapt.CodAdaptRegressor(random_state=7, verbosity=0).fit(raw[:160], target[:160])
    with inference_backend("python"):
        expected = signature((automatic.predict(raw[160:]),))
    assert _single_plan(automatic) is None
    assert signature((automatic.predict(raw[160:]),)) == expected
    plan = _single_plan(automatic)
    if mode == "native":
        from codadapt._automatic_numeric import _plan_type
        assert isinstance(plan[0], _plan_type())
    else:
        assert plan is None
    print(json.dumps({"version": codadapt.__version__, "backend": mode, "fits": 4,
                      "automatic_native_plan_observed": plan is not None,
                      "module": codadapt.__file__, "predictions": state}, indent=2))


if __name__ == "__main__":
    main()
