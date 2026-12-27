"""Offline CLI for prediction, receipt issuance and audited replay."""

import argparse
import json
import os
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from replay_serving import DEFERRED, FRAME_LIMIT, IMMEDIATE, LedgerReader, LedgerWriter, Model, canonical, read_bounded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    create = operations.add_parser("keygen")
    create.add_argument("key", type=Path)
    for mode in ("predict", "issue", "replay"):
        command = operations.add_parser(mode)
        command.add_argument("--model", type=Path, required=True)
        command.add_argument("--sha256", required=True, help="independently authenticated model SHA-256")
        if mode in ("issue", "replay"):
            command.add_argument("--key", type=Path, required=True)
            command.add_argument("--ledger", type=Path, required=True)
        if mode in ("predict", "issue"):
            command.add_argument("--rows", type=Path, required=True, help="JSON array of rows")
        if mode == "issue":
            command.add_argument("--immediate", action="store_true")
            command.add_argument("--fsync", action="store_true")
        if mode == "replay":
            command.add_argument("handle")
            command.add_argument("--expect-row", type=Path, help="optional JSON row to authenticate")
            command.add_argument("--expect-output", type=Path, help="optional JSON output to authenticate")
    args = parser.parse_args()
    if args.operation == "keygen":
        from private_files import open_private

        with open_private(args.key) as stream:
            stream.write(secrets.token_bytes(32))
            stream.flush()
            os.fsync(stream.fileno())
        return
    model = Model(args.model, args.sha256)
    if args.operation in ("predict", "issue"):
        rows = json.loads(read_bounded(args.rows, 8 << 20))
        if type(rows) is not list:
            raise ValueError("expected a JSON array of rows")
        if args.operation == "predict":
            for row in rows:
                sys.stdout.write(model.predict(row)[0].decode("ascii") + "\n")
            return
    key = read_bounded(args.key, 32)
    if args.operation == "issue":
        with LedgerWriter(args.ledger, model, key, mode=IMMEDIATE if args.immediate else DEFERRED,
                          sync="fsync" if args.fsync else "flush") as ledger:
            for handle, output in ledger.issue(rows):
                sys.stdout.write('{"receipt":"' + handle + '","output":' + output.decode("ascii") + "}\n")
    else:
        expected_row = json.loads(read_bounded(args.expect_row, FRAME_LIMIT)) if args.expect_row else None
        if args.expect_row and type(expected_row) is not list:
            raise ValueError("expected a JSON row")
        expected_output = canonical(json.loads(read_bounded(args.expect_output, FRAME_LIMIT))) if args.expect_output else None
        with LedgerReader(args.ledger, key, model=model) as ledger:
            output, trace = ledger.replay(args.handle, expected_row=expected_row, expected_output=expected_output)
        sys.stdout.write('{"output":' + output.decode("ascii") + ',"trace":' + trace.decode("ascii") + "}\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, FloatingPointError, OSError) as exc:
        sys.exit(f"Serving refused: {exc}")
