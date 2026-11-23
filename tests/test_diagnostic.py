"""Tests for Rust-style error rendering."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from chronicle.diagnostic import find_token, format_error
from chronicle.errors import ChronicleError
from chronicle.timeline import Timeline, load_file

if TYPE_CHECKING:
    from pathlib import Path

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def get_error(tmp_path: Path, text: str) -> str:
    """Load the text as a file and get the formatted error."""
    path: Path = tmp_path / "test.chr"
    path.write_text(text)
    with pytest.raises(ChronicleError) as info:
        load_file(Timeline(), path)
    return format_error(info.value).replace(str(path), "test.chr")


def test_unexpected_token(tmp_path: Path) -> None:
    """Unexpected token is underlined."""
    assert get_error(
        tmp_path, '2026-01-01\nwatch "Back to the Future" .en extra words\n'
    ) == (
        "error: Unexpected token `extra` in "
        '`"Back to the Future" .en extra words`, values with spaces should '
        "be quoted.\n"
        " --> test.chr:2:32\n"
        "  |\n"
        '2 | watch "Back to the Future" .en extra words\n'
        "  |                                ^^^^^ unexpected token"
    )


def test_continued_record(tmp_path: Path) -> None:
    r"""Error in a record continued with `\` points to the right line."""
    assert get_error(
        tmp_path,
        "2026-01-01\neat banana \\\n    carbs: 34 \\\n    protien: 2\n",
    ) == (
        "error: Unknown key `protien:` for `eat`, did you mean `protein:`?\n"
        " --> test.chr:4:5\n"
        "  |\n"
        "4 |     protien: 2\n"
        "  |     ^^^^^^^^ unknown key"
    )


def test_find_token_prefers_whole_token() -> None:
    """Whole-token match is preferred over a match inside a word."""
    assert find_token(["watch .en en"], "en") == (0, 10)
    assert find_token(["watch .en"], "en") == (0, 7)
    assert find_token(["watch"], "en") is None


def test_error_without_location() -> None:
    """Error without location is a single line."""
    assert format_error(ChronicleError("Bad.")) == "error: Bad."


def test_color() -> None:
    """Colored output uses ANSI escape sequences."""
    assert "\033[" in format_error(ChronicleError("Bad."), color=True)


def test_unknown_type_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Line with unknown event type is skipped with a warning and a hint."""
    path: Path = tmp_path / "test.chr"
    path.write_text('2026-01-01\nwath "Up" .en\nwatch "Up" .en\n')
    timeline: Timeline = Timeline()
    load_file(timeline, path)
    assert len(timeline.events) == 1
    assert capsys.readouterr().err.replace(str(path), "test.chr") == (
        "warning: Unknown event type `wath`.\n"
        " --> test.chr:2:1\n"
        "  |\n"
        '2 | wath "Up" .en\n'
        "  | ^^^^ unknown type\n"
        "  |\n"
        "  = help: did you mean `watch`?\n"
        "\n"
    )


def test_unknown_object_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Line with unknown object is skipped with a warning."""
    path: Path = tmp_path / "test.chr"
    path.write_text("2026-01-01\neat @nobody\n")
    load_file(Timeline(), path)
    assert "2 | eat @nobody\n  |     ^^^^^^^ unknown object" in (
        capsys.readouterr().err
    )


def test_alias_redeclared_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Redeclared alias points to the new and the previous declaration."""
    first: Path = tmp_path / "first.chr"
    first.write_text("alias fr = learn ~language/fr\n")
    second: Path = tmp_path / "second.chr"
    second.write_text("\nalias fr = listen @inner_french\n")
    timeline: Timeline = Timeline()
    load_file(timeline, first)
    load_file(timeline, second)
    assert capsys.readouterr().err.replace(f"{tmp_path}/", "") == (
        "warning: Alias `fr` is redeclared.\n"
        " --> second.chr:2:7\n"
        "  |\n"
        "2 | alias fr = listen @inner_french\n"
        "  |       ^^ redeclared\n"
        "  |\n"
        "  = note: previous value is `learn ~language/fr`, declared at "
        "first.chr:1\n"
        "\n"
    )
