"""Run one command and retain versioned evidence about its files."""

from datetime import UTC, datetime
import json
import re
import subprocess

from .files import ReceiptError, distinct_paths, evidence, file_path, publish, read_file


def _now():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _difference(role, recorded, current):
    difference = {"role": role, "path": recorded["path"]}
    if "problem" in recorded:
        return {**difference, "status": "unavailable", "problem": recorded["problem"]}
    if "problem" in current:
        status = "missing" if current["problem"] == "missing" else "unavailable"
        return {**difference, "status": status, "problem": current["problem"]}
    if recorded["sha256"] != current["sha256"] or recorded["size"] != current["size"]:
        return {
            **difference,
            "status": "changed",
            "expected_sha256": recorded["sha256"],
            "actual_sha256": current["sha256"],
            "expected_size": recorded["size"],
            "actual_size": current["size"],
        }
    return None


def _recheck(root, role, records):
    differences = []
    for record in records:
        current = evidence(root, record["path"]) if "sha256" in record else None
        difference = _difference(role, record, current)
        if difference:
            differences.append(difference)
    return differences


def capture(root, receipt_path, inputs, outputs, command, *, record_argv=False):
    distinct_paths(receipt_path, inputs, outputs)
    if file_path(root, receipt_path, allow_missing=True).exists():
        raise ReceiptError(f"receipt already exists: {receipt_path!r}")
    for path in outputs:
        if file_path(root, path, allow_missing=True).exists():
            raise ReceiptError(f"declared output already exists: {path!r}")

    input_records = [evidence(root, path) for path in inputs]
    for record in input_records:
        if "problem" in record:
            raise ReceiptError(f"cannot read input {record['path']!r}: {record['problem']}")

    data = {
        "schema_version": 1,
        "state": "running",
        "exit_code": None,
        "started_at": _now(),
        "finished_at": None,
        "inputs": input_records,
        "outputs": [{"path": path, "problem": "pending"} for path in outputs],
        "input_changes": [],
    }
    if record_argv:
        data["argv"] = command

    previous = publish(root, receipt_path, data)
    try:
        completed = subprocess.run(command, cwd=root, check=False)
    except OSError as error:
        data["execution_error"] = error.strerror or type(error).__name__
    except KeyboardInterrupt:
        data["execution_error"] = "interrupted"
    else:
        data["exit_code"] = completed.returncode

    data["outputs"] = [evidence(root, path) for path in outputs]
    data["input_changes"] = _recheck(root, "input", input_records)
    data["finished_at"] = _now()
    if data["exit_code"] != 0:
        data["state"] = "failed"
    elif data["input_changes"] or any("problem" in record for record in data["outputs"]):
        data["state"] = "incomplete"
    else:
        data["state"] = "succeeded"
    publish(root, receipt_path, data, previous)
    return data


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReceiptError(f"duplicate JSON key in receipt: {key!r}")
        result[key] = value
    return result


def _valid_timestamp(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_header(data):
    version = data.get("schema_version") if isinstance(data, dict) else None
    if type(version) is not int or version != 1:
        raise ReceiptError("expected receipt schema_version 1")

    state = data.get("state")
    code = data.get("exit_code")
    finished = data.get("finished_at")
    if not _valid_timestamp(data.get("started_at")) or "exit_code" not in data:
        raise ReceiptError("invalid receipt timestamp or exit status")
    if state == "running":
        valid = code is None and "finished_at" in data and finished is None
    elif state in ("succeeded", "incomplete"):
        valid = type(code) is int and code == 0 and _valid_timestamp(finished)
    elif state == "failed":
        valid = (code is None or type(code) is int and code != 0) and _valid_timestamp(finished)
    else:
        valid = False
    if not valid:
        raise ReceiptError("invalid receipt state, exit status, or completion timestamp")


def _check_records(records, *, problems=()):
    if not isinstance(records, list):
        raise ReceiptError("receipt file records must be arrays")
    paths = []
    for record in records:
        if not isinstance(record, dict):
            raise ReceiptError("invalid file record in receipt")
        if set(record) == {"path", "problem"}:
            if record["problem"] not in problems:
                raise ReceiptError("invalid file evidence problem in receipt")
        elif set(record) == {"path", "sha256", "size"}:
            sha = record["sha256"]
            size = record["size"]
            if (
                not isinstance(sha, str)
                or re.fullmatch(r"[0-9a-f]{64}", sha) is None
                or type(size) is not int
                or size < 0
            ):
                raise ReceiptError("invalid file hash or size in receipt")
        else:
            raise ReceiptError("invalid file record in receipt")
        paths.append(record["path"])
    return paths


def _load_json(stream):
    return json.load(stream, object_pairs_hook=_unique_keys)


def verify(root, receipt_path):
    distinct_paths(receipt_path, [], [])
    try:
        data, _ = read_file(root, receipt_path, _load_json)
    except ValueError as error:
        raise ReceiptError(f"cannot read receipt: {error}") from None
    _check_header(data)

    state = data["state"]
    problems = {
        "running": ("pending",),
        "succeeded": (),
        "failed": ("missing", "unreadable"),
        "incomplete": ("missing", "unreadable"),
    }[state]
    inputs = _check_records(data.get("inputs"))
    outputs = _check_records(data.get("outputs"), problems=problems)
    distinct_paths(receipt_path, inputs, outputs)
    input_changes = data.get("input_changes")
    if not isinstance(input_changes, list) or (state == "succeeded" and input_changes):
        raise ReceiptError("invalid input recheck status in receipt")

    differences = _recheck(root, "input", data["inputs"])
    differences.extend(_recheck(root, "output", data["outputs"]))

    return {
        "ok": state == "succeeded" and not differences,
        "state": state,
        "exit_code": data["exit_code"],
        "differences": differences,
    }
