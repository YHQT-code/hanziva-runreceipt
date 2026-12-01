"""Build a synthetic delivery and show how a same-size edit is detected."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


def invoke(root: Path, action: str, *arguments: str, expected: int = 0) -> str:
    result = subprocess.run(
        [
            sys.executable, "-m", "hanziva_runreceipt", action,
            "--root", str(root), "--receipt", "receipt.json", *arguments,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != expected:
        detail = result.stderr.strip() or result.stdout.strip()
        raise SystemExit(f"RunReceipt {action} exited {result.returncode}. {detail}")
    return result.stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for the demo files")
    destination = parser.parse_args().directory.absolute()
    try:
        destination.mkdir()
    except OSError as error:
        parser.error(str(error))

    delivery = destination / "delivery"
    example_files = delivery / "examples"
    example_files.mkdir(parents=True)
    source = Path(__file__).resolve().parent
    for name in ("input.txt", "convert.py"):
        shutil.copyfile(source / name, example_files / name)

    invoke(
        delivery, "run",
        "--input", "examples/input.txt", "--input", "examples/convert.py",
        "--output", "result.txt", "--", sys.executable, "examples/convert.py",
    )
    original_report = invoke(delivery, "verify", "--json")
    (destination / "verified.json").write_text(original_report, encoding="utf-8")
    print("Original delivery verified (exit 0).")

    edited = destination / "edited"
    shutil.copytree(delivery, edited)
    output = edited / "result.txt"
    original = output.read_bytes()
    output.write_bytes(original.replace(b"PEARS,2", b"BEARS,2", 1))

    changed_report = invoke(edited, "verify", "--json", expected=1)
    (destination / "changed.json").write_text(changed_report, encoding="utf-8")
    for finding in json.loads(changed_report)["differences"]:
        print(f"Same-size edit detected (exit 1). {finding['path']} {finding['status']}.")
    print(f"Demo files saved to {destination}")


if __name__ == "__main__":
    main()
