r"""Tests for formatting Chronicle files: wrapping long records with `\`."""

from pathlib import Path

import pytest

from chronicle.fmt import format_files, format_text, get_prefixes

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

PREFIXES: set[str] = get_prefixes()

EAT: str = (
    "[x] 18:37/18:48 eat buckwheat 200kcal liquid: 100 carbs: 25 protein: 10 "
    "fat: 6 fiber: 4 mg: 50\n"
)


def fmt(text: str, line_length: int = 50) -> str:
    """Format text with argument prefixes of known events."""
    return format_text(text, line_length, PREFIXES)


def test_short_record_is_kept() -> None:
    """Record that fits into the line is kept as is, even its spaces."""
    text: str = "2026-01-01\n\n    10:00/11:00 walk  2km  \n"
    assert fmt(text) == text


def test_long_record_is_wrapped() -> None:
    """Long record is wrapped, continuation is indented after the event."""
    assert fmt(EAT) == (
        "[x] 18:37/18:48 eat buckwheat 200kcal \\\n"
        "                    liquid: 100 carbs: 25 \\\n"
        "                    protein: 10 fat: 6 fiber: 4 \\\n"
        "                    mg: 50\n"
    )


def test_lines_are_not_longer_than_limit() -> None:
    """All lines fit into the limit when tokens are short enough."""
    for line in fmt(EAT, 40).splitlines():
        assert len(line) <= 40  # noqa: PLR2004


def test_prefix_stays_with_value() -> None:
    """Prefix and its value are never on different lines."""
    for line in fmt(EAT, 30).splitlines():
        assert not line.rstrip(" \\").endswith(":")


def test_wrapped_record_is_joined() -> None:
    """Wrapped record that fits into the line is joined back."""
    text: str = "eat banana \\\n    carbs: 34 \\\n    protein: 2\n"
    assert fmt(text) == "eat banana carbs: 34 protein: 2\n"


def test_no_limit_joins_records() -> None:
    """Line length 0 joins all wrapped records into one line."""
    assert fmt(fmt(EAT), 0) == EAT


def test_formatting_is_idempotent() -> None:
    """Formatting formatted text does not change it."""
    assert fmt(fmt(EAT)) == fmt(EAT)


def test_comment_stays_at_the_end() -> None:
    """Comment is the last part of the wrapped record."""
    text: str = "walk with @alice using @strava 5km 30:00 -- nice weather\n"
    assert fmt(text, 40) == (
        "walk with @alice using @strava 5km \\\n    30:00 -- nice weather\n"
    )


def test_long_title_is_not_moved() -> None:
    """Breaking the line after the event type is useless for a long title."""
    text: str = 'eat "salad with tomato, cucumber, olive oil" 450kcal\n'
    assert fmt(text, 30) == (
        'eat "salad with tomato, cucumber, olive oil" \\\n    450kcal\n'
    )


def test_object_declaration() -> None:
    """Object declaration is wrapped with the default indentation."""
    text: str = "person @alice = Alice telegram: alice whatsapp: 123\n"
    assert fmt(text, 40) == (
        "person @alice = Alice telegram: alice \\\n    whatsapp: 123\n"
    )


@pytest.mark.parametrize(
    "text",
    [
        "-- " + "long comment " * 10 + "\n",
        "eat banana carbs: 34 protein: 2 fiber: 3 fat: 1 sugar: 18 \\\n\n",
        'eat "unterminated quote carbs: 34 protein: 2 fiber: 3 fat: 1\n',
    ],
)
def test_lines_are_kept(text: str) -> None:
    r"""Comments, dangling `\`, and broken lines are kept as is."""
    assert fmt(text, 30) == text


def test_line_breaks_are_kept() -> None:
    """Windows line breaks are used for the new lines too."""
    text: str = EAT.replace("\n", "\r\n") + "walk\r\n"
    formatted: str = fmt(text)
    assert formatted.count("\r\n") == len(formatted.splitlines())
    assert formatted.endswith("walk\r\n")


def test_format_files(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """Files are rewritten in place, check mode only reports."""
    path: Path = tmp_path / "test.chr"
    path.write_text(EAT)

    assert format_files([path], 50, check=True) == 1
    assert path.read_text() == EAT

    assert format_files([path], 50, check=False) == 0
    assert path.read_text() == fmt(EAT)

    assert format_files([path], 50, check=True) == 0
    assert "0 of 1 files would be reformatted." in capsys.readouterr().out
