"""Measure Python source lines as a share of project source lines."""

import sys
from collections.abc import Iterator
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MINIMUM_RATIO = 0.90
SOURCE_SUFFIXES = {
    ".bat",
    ".css",
    ".html",
    ".js",
    ".jsx",
    ".ps1",
    ".py",
    ".scss",
    ".sh",
    ".sql",
    ".ts",
    ".tsx",
}
EXCLUDED_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "external",
    "generated",
    "node_modules",
    "raw",
    "third_party",
    "vendor",
    "venv",
}


def count_nonempty_lines(path: Path) -> int:
    """Count non-blank source lines in a text file."""
    with path.open(encoding="utf-8") as source_file:
        return sum(bool(line.strip()) for line in source_file)


def iter_source_files(root: Path) -> Iterator[Path]:
    """Yield source files while skipping generated, vendored, and raw data folders."""
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        if EXCLUDED_DIRECTORIES.intersection(path.relative_to(root).parts):
            continue
        yield path


def measure_python_ratio(root: Path) -> tuple[int, int]:
    """Return Python source lines and total source lines under a project root."""
    python_lines = 0
    total_lines = 0
    for path in iter_source_files(root):
        source_lines = count_nonempty_lines(path)
        total_lines += source_lines
        if path.suffix.lower() == ".py":
            python_lines += source_lines
    return python_lines, total_lines


def main() -> int:
    python_lines, total_lines = measure_python_ratio(PROJECT_ROOT)
    if total_lines == 0:
        print("No project source lines found; unable to measure the Python ratio.")
        return 1

    ratio = python_lines / total_lines
    result = "PASS" if ratio >= MINIMUM_RATIO else "FAIL"
    print(
        f"Team-authored Python source: {python_lines}/{total_lines} lines "
        f"({ratio:.1%}); minimum: {MINIMUM_RATIO:.0%} [{result}]"
    )
    return 0 if ratio >= MINIMUM_RATIO else 1


if __name__ == "__main__":
    sys.exit(main())
