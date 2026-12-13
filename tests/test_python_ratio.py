"""Tests for the source-language ratio measurement utility."""

from pathlib import Path

from scripts.check_python_ratio import count_nonempty_lines, measure_python_ratio


def test_count_nonempty_lines_ignores_blank_lines(tmp_path: Path) -> None:
    source = tmp_path / "example.py"
    source.write_text("value = 1\n\n# comment\n", encoding="utf-8")

    assert count_nonempty_lines(source) == 2


def test_measure_python_ratio_counts_source_files(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "module.py").write_text("value = 1\n", encoding="utf-8")
    (tmp_path / "app" / "styles.css").write_text("body {}\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "dependency.py").write_text("external = True\n", encoding="utf-8")

    python_lines, total_lines = measure_python_ratio(tmp_path)

    assert (python_lines, total_lines) == (1, 2)
