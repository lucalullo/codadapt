"""Persistence and receipt regression tests using frozen synthetic state."""

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import stat
import subprocess
import sys
import zlib

import pandas as pd
import pytest

from codadapt import CodAdaptClassifier, CodAdaptRegressor
from codadapt import _serialization as snapshot
from codadapt.serving import _contract


ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extensions/serving"
FIXTURES = ROOT / "tests/fixtures"


@pytest.fixture
def extension(monkeypatch):
    for path in (ROOT / "tools", EXT, EXT / "tools"):
        monkeypatch.syspath_prepend(str(path))
    import replay_serving
    return replay_serving


def trusted_bytes(task):
    data = (FIXTURES / f"{task}.pkl").read_bytes()
    assert hashlib.sha256(data).hexdigest() == (FIXTURES / f"{task}.sha256").read_text().strip()
    return data


def private_directory(path):
    if os.name == "posix":
        path.chmod(0o700)
    elif os.name == "nt":
        account = next(csv.reader(subprocess.check_output(
            ["whoami", "/user", "/fo", "csv", "/nh"], text=True
        ).strip().splitlines()))[1]
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r",
                        f"*{account}:(OI)(CI)(F)", "*S-1-5-18:(OI)(CI)(F)",
                        "*S-1-5-32-544:(OI)(CI)(F)"], check=True, capture_output=True)


@pytest.mark.parametrize("task", ["binary", "multiclass", "regression"])
def test_snapshot_wire_and_predictions_unchanged(extension, tmp_path, task):
    from convert_snapshot_to_native_pickle import convert

    original = trusted_bytes(task)
    cls = CodAdaptRegressor if task == "regression" else CodAdaptClassifier
    data = json.loads((FIXTURES / f"{task}.json").read_bytes())
    frame = pd.DataFrame(data["rows"], columns=data["columns"])
    model = snapshot.restore(original)
    expected = model.predict_all(frame)
    for compressed in (False, True):
        destination = tmp_path / f"{compressed}.cda"
        assert model.save(destination, compress=compressed) == len(destination.read_bytes())
        assert destination.read_bytes() == snapshot.encode_model(model, compressed)
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        pickle_path = tmp_path / f"{compressed}.pkl"
        receipt = convert(destination, pickle_path, digest)
        assert receipt["SHA256"] == hashlib.sha256(pickle_path.read_bytes()).hexdigest()
        assert snapshot.restore(pickle_path.read_bytes()).predict(frame).tolist() == model.predict(frame).tolist()
        actual = cls.load(destination, expected_sha256=digest).predict_all(frame)
        for old, new in zip(expected, actual, strict=True):
            assert new.dtype == old.dtype and new.shape == old.shape
            if old.dtype.hasobject:
                assert new.tolist() == old.tolist()
            else:
                assert new.tobytes() == old.tobytes()
        with pytest.raises(ValueError, match="digest mismatch"):
            cls.load(destination, expected_sha256="0" * 64)


@pytest.mark.parametrize("service", ["snapshot", "converter"])
def test_read_exact_cap_truncation_and_growth(extension, monkeypatch, tmp_path, service):
    import convert_snapshot_to_native_pickle as converter

    source = tmp_path / "source"
    limit = 33 * 1024**2
    with source.open("wb") as stream:
        stream.truncate(limit)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if service == "snapshot":
        monkeypatch.setattr(snapshot, "restore", len)

        def read():
            return snapshot.load_model(source, expected_sha256=digest)

    else:
        monkeypatch.setattr(converter, "extract_native", lambda wire: str(len(wire)).encode())

        def read():
            output = tmp_path / "converted"
            converter.convert(source, output, digest)
            return int(output.read_bytes())

    assert read() == limit
    with source.open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(ValueError, match="limit|bound"):
        read()
    real_size = snapshot.os.fstat
    for change in (-2, 1):
        monkeypatch.setattr(snapshot.os, "fstat", lambda fd, change=change: type(
            "Size", (), {"st_size": real_size(fd).st_size + change})())
        source.write_bytes(b"abc")
        with pytest.raises(ValueError, match="size changed"):
            read()


@pytest.mark.skipif(os.name != "posix", reason="POSIX allows replacement of an open pathname")
def test_path_replacement_does_not_redirect_open_snapshot(tmp_path, monkeypatch):
    source, replacement = tmp_path / "source", tmp_path / "replacement"
    data = snapshot.encode_model(42)
    other = snapshot.encode_model(99)
    source.write_bytes(data)
    replacement.write_bytes(other)
    original_stat = os.fstat

    def replace_once(fd):
        monkeypatch.setattr(os, "fstat", original_stat)
        info = original_stat(fd)
        replacement.replace(source)
        return info

    monkeypatch.setattr(os, "fstat", replace_once)
    try:
        value = snapshot.load_model(source, expected_sha256=hashlib.sha256(data).hexdigest())
    except ValueError as exc:
        # Some mounted filesystems invalidate an open handle after replacement.
        assert str(exc) in {"Snapshot file size changed during the read", "Snapshot file digest mismatch"}
    else:
        assert value == 42
    assert snapshot.load_model(source, expected_sha256=hashlib.sha256(other).hexdigest()) == 99


@pytest.mark.parametrize("service", ["snapshot", "converter", "export"])
def test_no_partial_output_or_clobber(extension, tmp_path, monkeypatch, service):
    import convert_snapshot_to_native_pickle as converter
    import export_image

    if service == "snapshot":
        writer = snapshot
        publish = lambda p: snapshot.save_model(42, p)
        expected = snapshot.encode_model(42)
    elif service == "converter":
        writer = converter
        source = tmp_path / "source"
        source.write_bytes(snapshot.encode_model(42, True))
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        publish = lambda p: converter.convert(source, p, digest)
        expected = converter.extract_native(source.read_bytes())
    else:
        writer = export_image
        model = snapshot.restore(trusted_bytes("binary"))
        publish = lambda p: export_image.export_fitted(model, p)
        expected = zlib.compress(extension.canonical(export_image.image(model, "binary", None)), 6)

    destination = tmp_path / "final"
    foreign = tmp_path / ".codadapt-other.tmp"
    foreign.write_bytes(b"other writer")
    with monkeypatch.context() as patch:
        def fsync_failure(fd):
            raise OSError("fsync failure")

        patch.setattr(writer.os, "fsync", fsync_failure)
        with pytest.raises(OSError, match="fsync failure"):
            publish(destination)
    for phase in ("write", "flush"):
        with monkeypatch.context() as patch:
            original = writer.NamedTemporaryFile

            class Interrupted:
                def __init__(self, **options):
                    self.file = original(**options)
                    self.name = self.file.name

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    self.file.close()

                def write(self, data):
                    self.file.write(data[:2])
                    if phase == "write":
                        raise OSError("write failure")

                def flush(self):
                    raise OSError("flush failure")

            patch.setattr(writer, "NamedTemporaryFile", Interrupted)
            with pytest.raises(OSError, match=f"{phase} failure"):
                publish(destination)
    assert not destination.exists()
    assert list(tmp_path.glob(".codadapt-*.tmp")) == [foreign]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(publish, destination) for _ in range(2)]
        assert sum(isinstance(result.exception(), FileExistsError) for result in results) == 1
        assert sum(result.exception() is None for result in results) == 1
    assert destination.read_bytes() == expected
    with pytest.raises(FileExistsError):
        publish(destination)
    assert destination.read_bytes() == expected
    assert foreign.read_bytes() == b"other writer"
    assert list(tmp_path.glob(".codadapt-*.tmp")) == [foreign]


def test_process_exit_before_publication(tmp_path):
    destination = tmp_path / "final"
    import codadapt
    package_dir = str(Path(codadapt.__file__).resolve().parent.parent)
    script = """
import os, sys
sys.path.insert(0, sys.argv[2])
from codadapt._serialization import save_model
if os.name == "nt":
    os.rename = lambda *args: os._exit(37)
else:
    os.link = lambda *args: os._exit(37)
save_model(42, sys.argv[1])
"""
    result = subprocess.run([sys.executable, "-B", "-c", script, str(destination), package_dir],
                            capture_output=True, timeout=30)
    assert result.returncode == 37, result.stderr
    assert not destination.exists()
    staged, = tmp_path.glob(".codadapt-*.tmp")
    assert staged.read_bytes() == snapshot.encode_model(42)


@pytest.mark.parametrize("mode", ["deferred", "immediate", "inline", "digest"])
def test_receipts_after_restart_and_directory_protection(extension, tmp_path, mode):
    from durable_serving import DurableLedger
    from export_image import export_fitted

    directory = tmp_path / "private"
    directory.mkdir()
    private_directory(directory)
    model_path = tmp_path / "state"
    data = json.loads((FIXTURES / "binary.json").read_bytes())
    row = data["rows"][0]
    key = bytes(32)  # Test key only.
    receipt = export_fitted(snapshot.restore(trusted_bytes("binary")), model_path)
    path = directory / "ledger"
    model = extension.Model(model_path, receipt["sha256"])
    if mode in ("inline", "digest"):
        with DurableLedger(path, model, key, create=True, inline_input=mode == "inline") as ledger:
            (handle, output), = ledger.issue([row])
        open_reader = lambda: DurableLedger(path, extension.Model(model_path, receipt["sha256"]), key)
    else:
        setting = extension.DEFERRED if mode == "deferred" else extension.IMMEDIATE
        with extension.LedgerWriter(path, model, key, mode=setting, sync="fsync") as ledger:
            (handle, output), = ledger.issue([row])
        open_reader = lambda: extension.LedgerReader(path, key, model=extension.Model(model_path, receipt["sha256"]))
    expected, trace = model.predict(row, trace=True, check_arithmetic=True)
    with open_reader() as ledger:
        assert ledger.replay(handle, expected_row=row, expected_output=output) == (expected, trace)
        with pytest.raises(ValueError, match="output digest mismatch"):
            ledger.replay(handle, expected_row=row, expected_output=b"changed")
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("mask", [0o000, 0o077, 0o777])
@pytest.mark.skipif(os.name != "posix", reason="POSIX umask and mode contract")
def test_permission_is_explicit_under_different_umasks(extension, tmp_path, mask):
    from private_files import open_private

    private_directory(tmp_path)
    path = tmp_path / "sensitive"
    previous = os.umask(mask)
    try:
        with open_private(path) as output:
            output.write(b"test")
    finally:
        os.umask(previous)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        open_private(path)


def test_broader_directory_permissions_are_refused(extension, tmp_path):
    from private_files import open_private

    private_directory(tmp_path)
    if os.name == "nt":
        subprocess.run(["icacls", str(tmp_path), "/grant", "*S-1-1-0:(OI)(CI)(RX)"],
                       check=True, capture_output=True)
    else:
        tmp_path.chmod(0o755)
    try:
        with pytest.raises(PermissionError, match="private file and directory"):
            open_private(tmp_path / "must-not-exist")
        assert not (tmp_path / "must-not-exist").exists()
    finally:
        private_directory(tmp_path)
        if os.name == "nt":
            subprocess.run(["icacls", str(tmp_path), "/remove:g", "*S-1-1-0"], check=True, capture_output=True)


def test_keygen_uses_private_exclusive_create(extension, tmp_path):
    private_directory(tmp_path)
    key_path = tmp_path / "key"
    command = [sys.executable, "-I", "-S", "-B", str(EXT / "serve.py"), "keygen", str(key_path)]
    result = subprocess.run(command, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    before = key_path.read_bytes()
    assert len(before) == 32
    result = subprocess.run(command, capture_output=True, timeout=30)
    assert result.returncode == 1 and key_path.read_bytes() == before


def test_authenticated_huge_integers_and_malformed_image_fail_closed(extension, tmp_path):
    from export_image import export_fitted
    from fast_model import FastModel

    path = tmp_path / "state"
    model = snapshot.restore(trusted_bytes("binary"))
    receipt = export_fitted(model, path)
    data = json.loads((FIXTURES / "binary.json").read_bytes())
    row = data["rows"][0].copy()
    row[0] = 10**400
    for base in (extension.Model, FastModel):
        instance = base(path, receipt["sha256"])
        with pytest.raises(ValueError, match="binary64"):
            instance.predict(row)
    malformed = tmp_path / "malformed"
    malformed.write_bytes(b"not zlib")
    with pytest.raises(extension.VerificationError, match="model digest mismatch"):
        extension.Model(malformed, receipt["sha256"])
    digest = hashlib.sha256(malformed.read_bytes()).hexdigest()
    with pytest.raises(extension.VerificationError, match="compressed serving image"):
        extension.Model(malformed, digest)
    rows = tmp_path / "rows.json"
    rows.write_text(json.dumps([row]), encoding="utf-8")
    for tool in (EXT / "serve.py", EXT / "tools/serving.py"):
        for image, sha, message in ((path, receipt["sha256"], b"binary64"),
                                    (malformed, digest, b"compressed serving image")):
            result = subprocess.run([sys.executable, "-I", "-S", "-B", str(tool), "predict",
                                     "--model", str(image), "--sha256", sha, "--rows", str(rows)],
                                    capture_output=True, timeout=30)
            assert result.returncode == 1 and not result.stdout
            assert message in result.stderr and b"Traceback" not in result.stderr


def test_producer_pair_is_not_a_cross_product():
    current = _contract.producer()
    old_contract, old_native = _contract.LEGACY_230_RELEASE
    with pytest.raises(ValueError, match="native_source_sha256"):
        _contract.validate_producer(dict(current, contract_sha256=old_contract))
    with pytest.raises(ValueError, match="native_source_sha256"):
        _contract.validate_producer(dict(current, native_source_sha256=old_native))


def test_large_receipt_batch_is_replayable(extension, tmp_path):
    private_directory(tmp_path)

    class Model:
        digest = hashlib.sha256(b"synthetic model").digest()

        def predict(self, row, trace=False, *, check_arithmetic=False):
            output = extension.canonical({"scores": [0.0]})
            auditory = extension.canonical({"heads": [{"score": 0.0, "intercept": 0.0, "reads": []}]})
            return output, auditory if trace else None

    model = Model()
    rows = [[chr(index + 65) * (360 << 10)] for index in range(3)]
    path = tmp_path / "ledger"
    with extension.LedgerWriter(path, model, bytes(32)) as writer:
        committed = writer.issue(rows)
    assert path.stat().st_size > extension.FRAME_LIMIT
    with extension.LedgerReader(path, bytes(32), model=model) as reader:
        for (handle, output), row in zip(committed, rows, strict=True):
            assert reader.replay(handle, expected_row=row, expected_output=output) == model.predict(row, trace=True)


def test_compressed_format_rejects_seeded_truncations_and_suffixes(extension, tmp_path):
    from convert_snapshot_to_native_pickle import extract_native

    original = snapshot.encode_model(42, True)
    rng = random.Random(20261212)
    for _ in range(64):
        size = rng.randrange(1, len(original))
        invalid = original[:size]
        with pytest.raises(ValueError):
            snapshot.decode_model(invalid)
        with pytest.raises(ValueError):
            extract_native(invalid)
        trailer = rng.randbytes(rng.randrange(1, 25))
        with pytest.raises(ValueError):
            snapshot.decode_model(original + trailer)
        with pytest.raises(ValueError):
            extract_native(original + trailer)


@pytest.mark.parametrize(("payload", "message"), [
    ([], "serving image must contain a JSON object"),
    ({"format": "PRIVATE_CODED_CELL_STATE_CP90", "producer": "2.2.0"},
     "invalid serving image schema"),
    ({"format": "PRIVATE_CODED_CELL_STATE_CP90", "producer": "2.2.0",
      "task": "binary", "schemas": [None], "columns": ["x"]},
     "invalid serving image schema"),
])
def test_authenticated_malformed_json_image_reports_controlled_error(extension, tmp_path, payload, message):
    image = tmp_path / "malformed"
    wire = zlib.compress(extension.canonical(payload))
    image.write_bytes(wire)
    digest = hashlib.sha256(wire).hexdigest()
    with pytest.raises(extension.VerificationError, match=message):
        extension.Model(image, digest)
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(EXT / "tools/serving.py"),
         "inspect", "--model", str(image), "--sha256", digest],
        capture_output=True, timeout=30,
    )
    assert result.returncode == 1 and not result.stdout
    assert message.encode() in result.stderr and b"Traceback" not in result.stderr


def test_read_only_serving_does_not_import_private_writer():
    command = ("import sys; sys.path.insert(0,sys.argv[1]); "
               "import replay_serving; assert 'private_files' not in sys.modules")
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", command, str(EXT)],
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
