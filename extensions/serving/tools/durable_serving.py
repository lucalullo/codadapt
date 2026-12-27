"""Transactional authenticated receipts using the local stdlib SQLite engine."""

from contextlib import contextmanager
import hmac
import json
import os
from pathlib import Path
import sqlite3

from private_files import check_private, open_private
from replay_serving import (BATCH_LIMIT, FRAME_LIMIT, VerificationError, canonical, checked_key,
                            equal, sha256)


NAMESPACE = b"CodAdapt/durable-receipt/v1\0"
SCHEMA = (
    "CREATE TABLE metadata (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
    "ledger BLOB NOT NULL, model BLOB NOT NULL, inline INTEGER NOT NULL, tag BLOB NOT NULL)",
    "CREATE TABLE receipts (event BLOB PRIMARY KEY, input_hash BLOB NOT NULL, "
    "output_hash BLOB NOT NULL, input BLOB, tag BLOB NOT NULL) WITHOUT ROWID",
)


class DurableLedger:
    """One connection per worker. Existing databases can be resumed after a restart."""

    def __init__(self, path, model, key, *, create=False, inline_input=False):
        self.key, self.model = checked_key(key), model
        path = Path(path).resolve()
        if create:
            if inline_input:
                open_private(path).close()
            else:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
                os.close(os.open(path, flags, 0o600))
        self.connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None, timeout=5.0)
        try:
            self.connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, FRAME_LIMIT + 2048)
            self.connection.execute("PRAGMA trusted_schema = OFF")
            if create:
                self.connection.execute("PRAGMA journal_mode = DELETE")
            mode = self.connection.execute("PRAGMA journal_mode").fetchone()[0]
            if mode != "delete":
                raise VerificationError("unsupported journal mode")
            self.connection.execute("PRAGMA synchronous = EXTRA")
            if self.connection.execute("PRAGMA synchronous").fetchone() != (3,):
                raise RuntimeError("SQLite EXTRA synchronous mode unavailable")
            if create:
                ledger = os.urandom(16)
                digest = model.digest
                inline = int(bool(inline_input))
                tag = self._metadata_tag(ledger, digest, inline)
                with self._transaction():
                    for statement in SCHEMA:
                        self.connection.execute(statement)
                    self.connection.execute("INSERT INTO metadata VALUES (1, ?, ?, ?, ?)", (ledger, digest, inline, tag))
            meta = self.connection.execute("SELECT ledger, model, inline, tag FROM metadata WHERE singleton = 1").fetchone()
            if meta is None:
                raise VerificationError("missing authenticated archive metadata")
            ledger, digest, inline, tag = meta
            if (type(ledger) is not bytes or len(ledger) != 16 or type(digest) is not bytes or len(digest) != 32
                    or inline not in (0, 1) or type(tag) is not bytes or len(tag) != 32):
                raise VerificationError("invalid archive metadata")
            equal(tag, self._metadata_tag(ledger, digest, inline), "archive metadata authentication failed")
            equal(digest, model.digest, "archive model mismatch")
            if inline:
                check_private(path)
            self.ledger, self.metadata_tag, self.inline_input = ledger, tag, bool(inline)
        except BaseException:
            self.connection.close()
            raise

    def _metadata_tag(self, ledger, model, inline):
        return hmac.digest(self.key, NAMESPACE + b"H" + ledger + model + bytes((inline,)), "sha256")

    def _event_tag(self, event, input_hash, output_hash, data):
        return hmac.digest(self.key, NAMESPACE + b"R" + self.metadata_tag + event + input_hash
                           + output_hash + (data or b""), "sha256")

    @contextmanager
    def _transaction(self):
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.connection.commit()
        except BaseException:
            if self.connection.in_transaction:
                self.connection.rollback()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.connection.close()

    def issue(self, rows):
        if not 1 <= len(rows) <= BATCH_LIMIT:
            raise ValueError("batch size outside bounds")
        records, responses = [], []
        for row in rows:
            if type(row) is not list:
                raise ValueError("a row must be a list")
            row = row.copy()
            raw = canonical(row)
            if len(raw) > FRAME_LIMIT - 64:
                raise ValueError("input exceeds bounds")
            output, _ = self.model.predict(row)
            event = os.urandom(16)
            input_hash, output_hash = sha256(raw).digest(), sha256(output).digest()
            data = raw if self.inline_input else None
            tag = self._event_tag(event, input_hash, output_hash, data)
            records.append((event, input_hash, output_hash, data, tag))
            responses.append(((self.ledger + event + tag[:16]).hex(), output))
        with self._transaction():
            self.connection.executemany("INSERT INTO receipts VALUES (?, ?, ?, ?, ?)", records)
        return responses

    def replay(self, handle, *, expected_row=None, expected_output=None):
        if type(handle) is not str or len(handle) != 96:
            raise VerificationError("invalid durable receipt handle")
        try:
            decoded = bytes.fromhex(handle)
        except ValueError as exc:
            raise VerificationError("invalid durable receipt handle") from exc
        if len(decoded) != 48 or decoded[:16] != self.ledger:
            raise VerificationError("archive locator mismatch")
        event = decoded[16:32]
        record = self.connection.execute("SELECT input_hash, output_hash, input, tag FROM receipts WHERE event = ?",
                                         (event,)).fetchone()
        if record is None:
            raise VerificationError("receipt missing")
        input_hash, output_hash, stored, tag = record
        if (type(input_hash) is not bytes or len(input_hash) != 32 or type(output_hash) is not bytes
                or len(output_hash) != 32 or type(tag) is not bytes or len(tag) != 32
                or (type(stored) is not bytes if self.inline_input else stored is not None)):
            raise VerificationError("receipt fields invalid")
        equal(tag[:16], decoded[32:], "receipt commitment mismatch")
        equal(tag, self._event_tag(event, input_hash, output_hash, stored), "receipt authentication failed")
        if expected_row is not None and type(expected_row) is not list:
            raise ValueError("expected a row list")
        if stored is None and expected_row is None:
            raise ValueError("digest-only receipt requires the original row")
        if expected_row is not None:
            raw = canonical(expected_row)
            equal(sha256(raw).digest(), input_hash, "supplied input digest mismatch")
        if stored is not None:
            equal(sha256(stored).digest(), input_hash, "stored input digest mismatch")
            raw = stored
        if expected_output is not None:
            equal(sha256(expected_output).digest(), output_hash, "supplied output digest mismatch")
        output, trace = self.model.predict(json.loads(raw), trace=True, check_arithmetic=True)
        equal(sha256(output).digest(), output_hash, "replayed output digest mismatch")
        return output, trace
