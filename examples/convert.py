"""Convert the example input to uppercase text in the current directory."""

from pathlib import Path


def main() -> None:
    source = Path("examples/input.txt")
    result = Path("result.txt")
    content = source.read_text(encoding="utf-8")
    with result.open("x", encoding="utf-8", newline="\n") as output:
        output.write(content.upper())


if __name__ == "__main__":
    main()
