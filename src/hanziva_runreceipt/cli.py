"""Command-line entry point for RunReceipt."""

import argparse
import json
from pathlib import Path
import sys

from .files import ReceiptError
from .receipt import capture, verify


def _parser():
    parser = argparse.ArgumentParser(
        prog="runreceipt",
        description="Record and verify SHA-256 evidence for one local command.",
        allow_abbrev=False,
    )
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="run a command and record files", allow_abbrev=False)
    check = actions.add_parser("verify", help="verify a recorded run", allow_abbrev=False)
    for action in (run, check):
        action.add_argument("--root", default=".", type=Path, help="working directory (default: .)")
        action.add_argument("--receipt", required=True, help="receipt path relative to root")
    run.add_argument("--input", action="append", default=[], help="required input path (repeatable)")
    run.add_argument("--output", action="append", default=[], help="expected output path (repeatable)")
    run.add_argument("--record-argv", action="store_true", help="include arguments in the receipt")
    run.add_argument("command", nargs=argparse.REMAINDER, help="-- EXECUTABLE [ARG ...]")
    check.add_argument("--json", action="store_true", help="write a JSON verification result")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    if args.action == "run" and (len(args.command) < 2 or args.command[0] != "--"):
        parser.error("run requires -- followed by an executable and any arguments")

    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ReceiptError("root must be a directory")
        if args.action == "run":
            data = capture(
                root,
                args.receipt,
                args.input,
                args.output,
                args.command[1:],
                record_argv=args.record_argv,
            )
        else:
            data = verify(root, args.receipt)
    except (OSError, ReceiptError, RuntimeError) as error:
        print(f"runreceipt: {error}", file=sys.stderr)
        return 2

    if args.action == "run":
        print(f"{data['state']}: {args.receipt}", file=sys.stderr)
        if "execution_error" in data:
            print(f"command: {data['execution_error']}", file=sys.stderr)
        elif data["exit_code"] != 0:
            print(f"command exit status: {data['exit_code']}", file=sys.stderr)
        for item in data["input_changes"]:
            print(f"input {item['status']}: {item['path']}", file=sys.stderr)
        for record in data["outputs"]:
            if "problem" in record:
                print(f"output {record['problem']}: {record['path']}", file=sys.stderr)
        return 0 if data["state"] == "succeeded" else 1

    if args.json:
        print(json.dumps(data, ensure_ascii=True, indent=2))
    else:
        print(f"{'verified' if data['ok'] else 'verification failed'}: {args.receipt}")
        print(f"recorded run state: {data['state']}")
        for item in data["differences"]:
            print(f"{item['role']} {item['status']}: {item['path']}")
    return 0 if data["ok"] else 1
