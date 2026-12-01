import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "src"


class RunReceiptCLITests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name) / "project"
        self.root.mkdir()
        self.receipt = self.root / "receipt.json"

    def cli(self, action, *args, receipt="receipt.json", expected=0):
        result = subprocess.run(
            [
                sys.executable, "-m", "hanziva_runreceipt", action,
                "--root", str(self.root), "--receipt", receipt, *args,
            ],
            env={**os.environ, "PYTHONPATH": str(SOURCE)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def read_receipt(self):
        return json.loads(self.receipt.read_text(encoding="utf-8"))

    def verification(self, expected=0):
        return json.loads(self.cli("verify", "--json", expected=expected).stdout)

    def test_hashes_declared_files_and_detects_later_changes(self):
        source = self.root / "input.txt"
        source.write_bytes(b"alpha")
        output = self.root / "result file.txt"
        self.cli(
            "run", "--input", source.name, "--output", output.name, "--",
            sys.executable, "-c",
            "from pathlib import Path; import sys; "
            "Path(sys.argv[2]).write_bytes(Path(sys.argv[1]).read_bytes().upper())",
            source.name, output.name,
        )

        receipt = self.read_receipt()
        self.assertEqual(receipt["schema_version"], 1)
        self.assertEqual(receipt["state"], "succeeded")
        self.assertEqual(receipt["exit_code"], 0)
        self.assertTrue(receipt["started_at"])
        self.assertTrue(receipt["finished_at"])
        for key, path, content in (
            ("inputs", source, b"alpha"), ("outputs", output, b"ALPHA")
        ):
            record, = receipt[key]
            self.assertEqual(record["path"], path.name)
            self.assertEqual(record["size"], len(content))
            self.assertEqual(record["sha256"], hashlib.sha256(content).hexdigest())
        self.assertNotIn("argv", receipt)
        self.assertTrue(self.verification()["ok"])

        source.write_bytes(b"omega")
        output.unlink()
        report = self.verification(expected=1)
        self.assertFalse(report["ok"])
        self.assertEqual(
            {(item["path"], item["status"]) for item in report["differences"]},
            {(source.name, "changed"), (output.name, "missing")},
        )

    def test_passes_literal_arguments_and_records_them_only_when_requested(self):
        literal = "two words; $(literal)"
        command = [
            sys.executable, "-c",
            "import sys; from pathlib import Path; "
            "Path('literal.txt').write_text(sys.argv[1], encoding='utf-8')",
            literal,
        ]
        self.cli("run", "--record-argv", "--output", "literal.txt", "--", *command)
        self.assertEqual(
            (self.root / "literal.txt").read_text(encoding="utf-8"), literal
        )
        self.assertEqual(self.read_receipt()["argv"], command)

    def test_failed_and_incomplete_runs_are_not_reported_as_verified(self):
        self.cli(
            "run", "--output", "partial.txt", "--", sys.executable, "-c",
            "from pathlib import Path; Path('partial.txt').write_bytes(b'partial'); "
            "raise SystemExit(7)",
            expected=1,
        )
        receipt = self.read_receipt()
        self.assertEqual(receipt["state"], "failed")
        self.assertEqual(receipt["exit_code"], 7)
        self.assertEqual(receipt["outputs"][0]["size"], len(b"partial"))
        self.assertFalse(self.verification(expected=1)["ok"])

        self.receipt.unlink()
        self.cli(
            "run", "--output", "absent.txt", "--", sys.executable, "-c", "pass",
            expected=1,
        )
        receipt = self.read_receipt()
        self.assertEqual(receipt["state"], "incomplete")
        self.assertEqual(receipt["exit_code"], 0)
        missing, = receipt["outputs"]
        self.assertEqual(missing["path"], "absent.txt")
        self.assertIn("problem", missing)
        self.assertFalse(self.verification(expected=1)["ok"])

    def test_child_input_changes_make_the_receipt_incomplete(self):
        source = self.root / "input.txt"
        source.write_bytes(b"before")
        self.cli(
            "run", "--input", source.name, "--", sys.executable, "-c",
            "from pathlib import Path; Path('input.txt').write_bytes(b'after!')",
            expected=1,
        )
        receipt = self.read_receipt()
        self.assertEqual(receipt["state"], "incomplete")
        self.assertEqual(receipt["exit_code"], 0)
        self.assertEqual(
            receipt["inputs"][0]["sha256"], hashlib.sha256(b"before").hexdigest()
        )
        self.assertFalse(self.verification(expected=1)["ok"])

    def test_preflight_preserves_existing_outputs_and_receipts(self):
        marker = self.root / "execution-marker"
        command = [
            sys.executable, "-c",
            "from pathlib import Path; Path('execution-marker').touch()",
        ]
        output = self.root / "prior.txt"
        output.write_bytes(b"prior run")
        self.cli("run", "--output", output.name, "--", *command, expected=2)
        self.assertFalse(marker.exists())
        self.assertFalse(self.receipt.exists())
        self.assertEqual(output.read_bytes(), b"prior run")

        self.receipt.write_bytes(b"existing receipt")
        self.cli("run", "--output", "fresh.txt", "--", *command, expected=2)
        self.assertFalse(marker.exists())
        self.assertEqual(self.receipt.read_bytes(), b"existing receipt")

    def test_rejects_unsafe_paths_in_a_tampered_receipt(self):
        source = self.root / "input.txt"
        source.write_bytes(b"example")
        self.cli("run", "--input", source.name, "--", sys.executable, "-c", "pass")

        (self.root.parent / "same-content.txt").write_bytes(source.read_bytes())
        receipt = self.read_receipt()
        for unsafe in ("../same-content.txt", "C:/input.txt", "CONOUT$.txt", "\ud800"):
            with self.subTest(path=unsafe):
                receipt["inputs"][0]["path"] = unsafe
                self.receipt.write_text(json.dumps(receipt), encoding="utf-8")
                self.cli("verify", "--json", expected=2)

    def test_verification_does_not_follow_an_exchanged_input_symlink(self):
        outside = self.root.parent / "outside.txt"
        outside.write_bytes(b"unchanged bytes")
        source = self.root / "input.txt"
        source.write_bytes(outside.read_bytes())
        self.cli("run", "--input", source.name, "--", sys.executable, "-c", "pass")
        source.unlink()
        try:
            source.symlink_to(outside)
        except (NotImplementedError, OSError) as error:
            self.skipTest(f"symlink creation unavailable: {error}")

        report = self.verification(expected=1)
        difference, = report["differences"]
        self.assertEqual(difference["status"], "unavailable")
        self.assertEqual(difference["path"], source.name)

    def test_finalization_preserves_a_replacement_receipt(self):
        self.cli(
            "run", "--", sys.executable, "-c",
            "from pathlib import Path; "
            "replacement = Path('replacement.json'); "
            "replacement.write_bytes(b'replacement'); replacement.replace('receipt.json')",
            expected=2,
        )
        self.assertEqual(self.receipt.read_bytes(), b"replacement")


if __name__ == "__main__":
    unittest.main()
