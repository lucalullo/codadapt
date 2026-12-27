"""Local stdlib serving and authenticated, append-only prediction receipts."""

from functools import cache
import hashlib
import hmac
import json
import os
from pathlib import Path
import struct
from types import ModuleType
import zlib

READER_SHA = "76217ba3d1610db8c7bade6efc1f75727803c029e16fe631bf86913c900c14f3"
READER_PATH = Path(__file__).with_name("fixtures") / "stdlib_reader.py"
RECEIPT_MAGIC = b"CADR\x01"
HEADER = struct.Struct("<5sB16s32s")
LENGTH = struct.Struct("<I")
OFFSET = struct.Struct("<Q")
HANDLE = struct.Struct("<16sQ16s")
MODEL_LIMIT = 4 << 20
STATE_LIMIT = 16 << 20
FRAME_LIMIT = 1 << 20
BATCH_LIMIT = 256
DEFERRED = 1
IMMEDIATE = 2
sha256 = hashlib.sha256


class VerificationError(ValueError):
    """The artifact, ledger, or supplied prediction evidence failed verification."""


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest_bytes(value):
    return bytes.fromhex(value) if type(value) is str and len(value) == 64 else b""


def equal(actual, expected, message):
    if not hmac.compare_digest(actual, expected):
        raise VerificationError(message)


def read_bounded(path, limit):
    with open(path, "rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise VerificationError("file exceeds bounds")
    return raw


@cache
def reader_code():
    raw = read_bounded(READER_PATH, 1 << 16)
    equal(sha256(raw).digest(), bytes.fromhex(READER_SHA), "reader digest mismatch")
    api = ModuleType("frozen_companion")
    exec(compile(raw, str(READER_PATH), "exec"), vars(api))
    return api


class Model:
    def __init__(self, path, trusted_sha256):
        raw = read_bounded(path, MODEL_LIMIT)
        self.digest = sha256(raw).digest()
        equal(self.digest, digest_bytes(trusted_sha256), "model digest mismatch")
        decoder = zlib.decompressobj()
        try:
            wire = decoder.decompress(raw, STATE_LIMIT + 1)
        except zlib.error as exc:
            raise VerificationError("invalid compressed serving image") from exc
        if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or len(wire) > STATE_LIMIT:
            raise VerificationError("model compression bounds or trailing bytes")
        self.api = reader_code()
        state = json.loads(wire)
        if type(state) is not dict:
            raise VerificationError("serving image must contain a JSON object")
        try:
            self.state = self.api.prepare(state)
        except (KeyError, TypeError) as exc:
            raise VerificationError("invalid serving image schema") from exc

    def predict(self, row, trace=False, *, check_arithmetic=False):
        try:
            result = self.api.calculate(self.state, row, trace)
        except OverflowError as exc:
            raise ValueError("serving value outside the binary64 domain") from exc
        ordered = self.api.compact_trace(result) if trace else None
        if trace:
            del result["trace"]
            if check_arithmetic:
                verify_trace(result, ordered)
        return canonical(result), canonical(ordered) if trace else None


def checked_key(key):
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("a 32-byte HMAC key is required")
    return key


def frame_mac(key, header_mac, offset, length, payload):
    return hmac.digest(key, header_mac + OFFSET.pack(offset) + length + payload, "sha256")


class LedgerWriter:
    """Single writer, new file only. Each successful batch returns committed handles."""

    def __init__(self, path, model, key, *, mode=DEFERRED, sync="flush"):
        from private_files import open_private

        if mode not in (DEFERRED, IMMEDIATE) or sync not in ("flush", "fsync"):
            raise ValueError("unsupported ledger mode or durability")
        self.key = checked_key(key)
        self.model, self.mode, self.sync = model, mode, sync
        self.ledger_id = os.urandom(16)
        header = HEADER.pack(RECEIPT_MAGIC, mode, self.ledger_id, model.digest)
        self.header_mac = hmac.digest(key, header, "sha256")
        self.offset = HEADER.size + len(self.header_mac)
        self.failed = False
        self.stream = open_private(path)
        try:
            self.stream.write(header + self.header_mac)
            self.stream.flush()
        except BaseException:
            self.stream.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stream.close()

    def issue(self, rows):
        if self.failed or self.stream.closed:
            raise RuntimeError("ledger writer is closed or failed")
        if not 1 <= len(rows) <= BATCH_LIMIT:
            raise ValueError("batch size outside bounds")
        frames, responses = [], []
        offset = self.offset
        for row in rows:
            if type(row) is not list:
                raise ValueError("a row must be a list")
            row = row.copy()
            raw_row = canonical(row)
            if len(raw_row) > FRAME_LIMIT - 64:
                raise ValueError("input exceeds bounds")
            output, trace = self.model.predict(row, self.mode == IMMEDIATE)
            body = raw_row if trace is None else LENGTH.pack(len(output)) + output + trace
            payload = sha256(raw_row).digest() + sha256(output).digest() + body
            if len(payload) > FRAME_LIMIT:
                raise ValueError("receipt exceeds bounds")
            length = LENGTH.pack(len(payload))
            mac = frame_mac(self.key, self.header_mac, offset, length, payload)
            frame = length + payload + mac
            frames.append(frame)
            responses.append((HANDLE.pack(self.ledger_id, offset, mac[:16]).hex(), output))
            offset += len(frame)
        try:
            if offset - self.offset > FRAME_LIMIT:
                # Large batches already retain the validated frames. Avoid a
                # second batch-sized allocation while emitting the same bytes.
                self.stream.writelines(frames)
            else:
                self.stream.write(b"".join(frames))
            self.stream.flush()
            if self.sync == "fsync":
                os.fsync(self.stream.fileno())
        except BaseException:
            self.failed = True
            raise
        self.offset = offset
        return responses


def verify_trace(output, trace):
    """Check exact arithmetic using the recorded order, including signed zeros."""
    scores = output["scores"]
    heads = trace["heads"]
    if len(scores) != len(heads):
        raise VerificationError("trace head count mismatch")
    for score, head in zip(scores, heads, strict=True):
        accumulated = head["intercept"]
        for read in head["reads"]:
            accumulated += read[5]
        word = struct.pack("<d", score)
        if struct.pack("<d", accumulated) != word or struct.pack("<d", head["score"]) != word:
            raise VerificationError("trace arithmetic mismatch")


class LedgerReader:
    """Local random access by receipt handle. A reread never trusts an unsigned body."""

    def __init__(self, path, key, *, model=None, trusted_model_sha256=None):
        self.key = checked_key(key)
        self.model = model
        trusted = model.digest if model is not None else digest_bytes(trusted_model_sha256)
        self.stream = open(path, "rb")
        try:
            header = self.stream.read(HEADER.size)
            self.header_mac = self.stream.read(32)
            equal(self.header_mac, hmac.digest(key, header, "sha256"), "ledger header authentication failed")
            if len(header) != HEADER.size:
                raise VerificationError("ledger header size mismatch")
            magic, self.mode, self.ledger_id, model_sha = HEADER.unpack(header)
            if magic != RECEIPT_MAGIC or self.mode not in (DEFERRED, IMMEDIATE):
                raise VerificationError("ledger format mismatch")
            equal(model_sha, trusted, "ledger model mismatch")
            if self.mode == DEFERRED and model is None:
                raise ValueError("replay requires the authenticated model")
        except BaseException:
            self.stream.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stream.close()

    def replay(self, handle, *, expected_row=None, expected_output=None):
        if type(handle) is not str or len(handle) != HANDLE.size * 2:
            raise VerificationError("invalid receipt handle")
        try:
            ledger, offset, commitment = HANDLE.unpack(bytes.fromhex(handle))
        except (ValueError, struct.error) as error:
            raise VerificationError("invalid receipt handle") from error
        if ledger != self.ledger_id or not HEADER.size + 32 <= offset < 1 << 63:
            raise VerificationError("receipt locator mismatch")
        self.stream.seek(offset)
        length = self.stream.read(LENGTH.size)
        if len(length) != LENGTH.size:
            raise VerificationError("missing receipt")
        size, = LENGTH.unpack(length)
        if not 64 < size <= FRAME_LIMIT:
            raise VerificationError("invalid receipt size")
        record = self.stream.read(size + 32)
        if len(record) != size + 32:
            raise VerificationError("truncated receipt")
        payload, mac = record[:size], record[size:]
        equal(mac[:16], commitment, "receipt commitment mismatch")
        equal(mac, frame_mac(self.key, self.header_mac, offset, length, payload), "receipt authentication failed")
        input_sha, output_sha, body = payload[:32], payload[32:64], payload[64:]
        if expected_row is not None:
            equal(sha256(canonical(expected_row)).digest(), input_sha, "supplied input digest mismatch")
        if expected_output is not None:
            equal(sha256(expected_output).digest(), output_sha, "supplied output digest mismatch")
        if self.mode == DEFERRED:
            equal(sha256(body).digest(), input_sha, "stored input digest mismatch")
            output, trace = self.model.predict(json.loads(body), trace=True, check_arithmetic=True)
        else:
            if len(body) < LENGTH.size:
                raise VerificationError("invalid immediate receipt")
            output_len, = LENGTH.unpack_from(body)
            end = LENGTH.size + output_len
            if not LENGTH.size < end < len(body):
                raise VerificationError("invalid output size")
            output, trace = body[LENGTH.size:end], body[end:]
        equal(sha256(output).digest(), output_sha, "output digest mismatch")
        if self.mode == IMMEDIATE:
            verify_trace(json.loads(output), json.loads(trace))
        return output, trace
