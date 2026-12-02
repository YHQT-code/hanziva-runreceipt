# Contributing

Requirements: Python 3.11+ (standard library only).

## Run checks locally

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Guidelines

- Keep changes focused and add regression coverage for behavior, boundary, or integrity fixes.
- Use synthetic or anonymized fixtures in tests and issue reports—never commit private or customer data.
- Describe the exact local commands and environment you ran in your pull request.
- See the [HANZIVA Labs Portfolio & Governance](https://github.com/YHQT-code/hanziva-labs/blob/main/PORTFOLIO.md) for tiering and release conventions.
