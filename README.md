# HANZIVA RunReceipt

RunReceipt records a local command's exit status and the SHA-256 of the files you declare. Send the JSON receipt with your build, conversion, or export so the recipient can check for changes offline.

RunReceipt 把本地命令的退出状态、输入文件和产物摘要写进 JSON 回执。接收方可以离线核对哪些文件变更、缺失或无法读取。

[Inspect a sample receipt in your browser](https://yhqt-code.github.io/hanziva-bundlediff/?example=1) and compare its declared outputs with a delivery manifest.

## Try the demo

From the repository root, run the [synthetic delivery demo](examples/demo.py) in a POSIX shell with Python 3.11 or later. It runs directly from source.

```sh
demo="$(mktemp -d)/runreceipt"
PYTHONPATH=src python3 examples/demo.py "$demo"
```

```text
Original delivery verified (exit 0).
Same-size edit detected (exit 1). result.txt changed.
```

The demo puts the unchanged input, converter, result and receipt in `delivery/`. It places a separate edited copy in `edited/` and writes two verification results to `verified.json` and `changed.json`. The samples contain synthetic data. The diagnostic JSON includes relative file paths, sizes and hashes.

## Install and use

Install the CLI with Homebrew. [HANZIVA Homebrew tap](https://github.com/YHQT-code/homebrew-hanziva)

```sh
brew install yhqt-code/hanziva/runreceipt
runreceipt --help
```

If you use a Python environment, run `python -m pip install .` from the repository root. The CLI has no runtime dependencies. It is also available as `python -m hanziva_runreceipt`.

This example creates a fresh delivery with an uppercase text conversion. From the repository root, run the commands in a POSIX shell.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/examples"
cp examples/input.txt examples/convert.py "$scratch/examples/"
runreceipt run --root "$scratch" --receipt receipt.json \
  --input examples/input.txt --input examples/convert.py \
  --output result.txt -- python3 examples/convert.py
runreceipt verify --root "$scratch" --receipt receipt.json --json
```

To hand off the example, share `receipt.json` and the declared files with their relative paths intact. The recipient runs the same verification command with `--root` pointing at their copy.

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
