# HANZIVA RunReceipt

RunReceipt runs a local command you specify and records the SHA-256 and byte size of the files you declare. A versioned JSON receipt lets you or a teammate check whether those inputs and outputs still match after a build, conversion, or export.

RunReceipt 是本地命令回执工具。指定原始文件和预期产物后，它会生成 JSON 回执，记录命令退出码及文件摘要。交付后可用 `verify` 查看哪些文件已变更、缺失或无法核对。

## Quick start

Use Python 3.11 or later. From the source checkout, preferably in a virtual environment, install the CLI.

```sh
python -m pip install .
```

The example uppercases a synthetic input in a scratch directory. Run these commands from the source checkout in a POSIX shell.

```sh
scratch=$(mktemp -d)
cp -R examples "$scratch/"
runreceipt run --root "$scratch" --receipt receipt.json \
  --input examples/input.txt --output result.txt \
  -- python3 examples/convert.py
runreceipt verify --root "$scratch" --receipt receipt.json
```

Open `result.txt` and `receipt.json` in the scratch directory to see the converted text and its evidence. Append a line to the result and rerun verification to see a `changed` result for `result.txt` and exit code `1`.

```sh
printf '\nchanged\n' >> "$scratch/result.txt"
runreceipt verify --root "$scratch" --receipt receipt.json --json
```

The installed CLI is also available as `python -m hanziva_runreceipt`. Its runtime uses the Python standard library.

## Record and verify a run

- `--root` sets the working directory for the child process and the base for receipt and evidence paths. By default it is the current directory. Use canonical relative paths with `/` separators and no duplicate paths or aliases across the receipt, inputs, and outputs. Symlinks and reparse points in those paths are rejected.
- Repeat `--input` for each required input and `--output` for each expected output. Use fresh paths for the receipt and outputs. Their parent directories must already exist.
- Put the executable and its arguments after `--`. RunReceipt launches that argument list directly and lets the child use the terminal streams. Arguments, environment variables, and streams are omitted from receipts by default. `--record-argv` includes the full argument list, so use it only when the arguments are suitable to share.
- RunReceipt hashes inputs before launching the child. It publishes an atomic `running` receipt, then replaces it atomically with `succeeded`, `failed`, or `incomplete`. The receipt records UTC timestamps and the child exit code when available. Available output hashes and input recheck results remain in the receipt if the command fails or evidence is incomplete. An interrupted run can leave the `running` receipt.
- `verify` rechecks the recorded files under the supplied root and checks the run state. Use `--json` for a machine-readable result. You can move a receipt and its files to another root as long as the recorded relative paths still resolve there.

| Exit code | `run` | `verify` |
| --- | --- | --- |
| `0` | Command succeeded and required evidence was captured | Run succeeded and all recorded evidence matches |
| `1` | Command failed or required evidence is incomplete | Run was unsuccessful or evidence is changed, missing, or unavailable |
| `2` | Invalid invocation, unsafe path, or preflight or receipt error | Invalid invocation, unsafe path, or unusable receipt |

The initial atomic receipt publication requires a filesystem that supports hard links. Use a trusted command in a trusted working tree and avoid concurrent changes to the files being recorded or verified. The command runs with your normal permissions, and its outputs stay on disk after a failure. The receipt provides integrity evidence for the declared files. Authenticating a receipt's origin requires separate evidence.

## Development

Run the source tests from the checkout.

```sh
PYTHONPATH=src python -m unittest discover -s tests
```

RunReceipt is a HANZIVA Labs project distributed under the [MIT License](LICENSE).
