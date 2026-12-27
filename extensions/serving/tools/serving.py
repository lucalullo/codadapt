"""Export, inspect, predict and audit CodAdapt serving images locally."""

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from replay_serving import FRAME_LIMIT, Model, canonical, read_bounded


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key!r}")
        result[key] = value
    return result


def read_json(path, limit):
    return json.loads(read_bounded(path, limit), object_pairs_hook=unique_fields)


def ordered_row(row, columns):
    if type(row) is list:
        return row
    if type(row) is not dict:
        raise ValueError("a row must be a JSON array or named object")
    if not all(type(name) is str for name in columns) or len(set(columns)) != len(columns):
        raise ValueError("this model uses ordered arrays rather than named rows")
    if set(row) != set(columns):
        raise ValueError("named row must match the fitted column names exactly")
    return [row[name] for name in columns]


def transact(args, model, rows):
    import sqlite3
    from durable_serving import DurableLedger

    key = read_bounded(args.key, 32)
    try:
        if args.operation == "issue":
            with DurableLedger(args.archive, model, key, create=args.create, inline_input=args.inline_input) as archive:
                for handle, output in archive.issue(rows):
                    print('{"receipt":"' + handle + '","output":' + output.decode("ascii") + "}")
        else:
            row = ordered_row(read_json(args.row, FRAME_LIMIT), model.state["columns"]) if args.row else None
            output = canonical(read_json(args.output, FRAME_LIMIT)) if args.output else None
            with DurableLedger(args.archive, model, key) as archive:
                result, trace = archive.replay(args.receipt, expected_row=row, expected_output=output)
            print('{"output":' + result.decode("ascii") + ',"trace":' + trace.decode("ascii") + "}")
    except sqlite3.Error as exc:
        raise ValueError(f"archive error: {exc}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    export = commands.add_parser("export", help="export in the environment with CodAdapt 2.3.0 installed")
    export.add_argument("--snapshot", type=Path, required=True)
    export.add_argument("--snapshot-sha256", required=True, help="independently authenticated snapshot SHA-256")
    export.add_argument("--model", type=Path, required=True, help="new output image path")
    for mode in ("inspect", "predict", "issue", "replay"):
        sub = commands.add_parser(mode)
        sub.add_argument("--model", type=Path, required=True)
        sub.add_argument("--sha256", required=True, help="independently authenticated model SHA-256")
        if mode in ("issue", "replay"):
            sub.add_argument("--key", type=Path, required=True)
            sub.add_argument("--archive", type=Path, required=True)
        if mode in ("predict", "issue"):
            sub.add_argument("--compiled-addresses", action="store_true", help="use the measured immutable address plan")
            sub.add_argument("--rows", type=Path, required=True, help="JSON array of ordered rows or named objects")
        if mode == "issue":
            sub.add_argument("--create", action="store_true", help="create a new archive exclusively")
            sub.add_argument("--inline-input", action="store_true", help="store raw input; use only with --create")
        if mode == "replay":
            sub.add_argument("receipt")
            sub.add_argument("--row", type=Path, help="original array or named row; mandatory for digest-only archives")
            sub.add_argument("--output", type=Path, help="optional expected output JSON object")
    args = parser.parse_args()
    if args.operation == "export":
        from export_image import export_snapshot

        try:
            receipt = export_snapshot(args.snapshot, args.snapshot_sha256, args.model)
        except ModuleNotFoundError as exc:
            raise ValueError("run export in the CodAdapt 2.3.0 environment without -S") from exc
        print(canonical(receipt).decode("ascii"))
        return
    if args.operation == "issue" and args.inline_input and not args.create:
        parser.error("--inline-input configures new archives only")
    reader = Model
    if getattr(args, "compiled_addresses", False):
        from fast_model import FastModel

        reader = FastModel
    model = reader(args.model, args.sha256)
    columns = model.state["columns"]
    if args.operation == "inspect":
        print(canonical({"sha256": model.digest.hex(), "task": model.state["task"], "columns": columns,
                         "kinds": [s["kind"] for s in model.state["schemas"]], "classes": model.state["classes"],
                         "named_rows": all(type(c) is str for c in columns) and len(set(columns)) == len(columns),
                         "source_snapshot_sha256": model.state.get("source_model_SHA256")}).decode("ascii"))
        return
    rows = None
    if args.operation in ("predict", "issue"):
        rows = read_json(args.rows, 8 << 20)
        if type(rows) is not list:
            raise ValueError("expected a JSON array of rows")
        rows = [ordered_row(row, columns) for row in rows]
        if args.operation == "predict":
            for row in rows:
                print(model.predict(row)[0].decode("ascii"))
            return
    transact(args, model, rows)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, FloatingPointError, OSError) as exc:
        sys.exit(f"Serving refused: {exc}")
