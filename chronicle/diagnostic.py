"""Rust-style rendering of Chronicle errors.

An error with a known location is shown with the source line and the
offending token underlined with `^`:

    warning: Unknown event type `wath`.
      --> data/2026.chr:12:7
       |
    12 | 10:00 wath "Back to the Future" .en
       |       ^^^^ unknown type
       |
       = help: did you mean `watch`?

Errors stop loading, warnings (e.g. a line with an unknown event type) only
skip the line.

Colors are used only when the output is a terminal and `NO_COLOR` is not set.
"""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, TextIO

from chronicle.errors import ChronicleError

if TYPE_CHECKING:
    from pathlib import Path

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

RESET: str = "\033[0m"
BOLD: str = "\033[1m"
RED: str = "\033[1;31m"
BLUE: str = "\033[1;34m"
YELLOW: str = "\033[1;33m"

SEVERITY_STYLES: dict[str, str] = {"error": RED, "warning": YELLOW}


def use_color(stream: TextIO) -> bool:
    """Check whether colors should be used for the stream."""

    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return hasattr(stream, "isatty") and stream.isatty()


def get_root(error: ChronicleError) -> ChronicleError:
    """Get the original error that caused this one.

    Errors are often re-raised with more context in the message.  When the
    source line is shown, that context is redundant, so the deepest Chronicle
    error with a token (or simply the deepest one) is used.
    """
    chain: list[ChronicleError] = [error]
    cause: BaseException | None = error.__cause__
    while isinstance(cause, ChronicleError):
        chain.append(cause)
        cause = cause.__cause__

    for item in reversed(chain):
        if item.token:
            return item
    return chain[-1]


def find_token(lines: list[str], token: str) -> tuple[int, int] | None:
    """Find the token in source lines.

    A whole-token match (surrounded by spaces or line ends) is preferred over
    a match inside a longer word.

    :return: index of the line and 0-based column, or `None` if not found
    """
    for whole in (True, False):
        for index, line in enumerate(lines):
            start: int = line.find(token)
            while start != -1:
                end: int = start + len(token)
                if not whole or (
                    (start == 0 or line[start - 1].isspace())
                    and (end == len(line) or line[end].isspace())
                ):
                    return index, start
                start = line.find(token, start + 1)
    return None


def format_error(
    error: ChronicleError, *, color: bool = False, severity: str = "error"
) -> str:
    """Format the error in Rust style.

    :param severity: `error` or `warning`
    """

    def paint(text: str, style: str) -> str:
        return f"{style}{text}{RESET}" if color else text

    location_error: ChronicleError = error
    root: ChronicleError = get_root(error)
    message: str = root.message if location_error.source else error.message

    style: str = SEVERITY_STYLES[severity]
    result: list[str] = [paint(severity, style) + paint(f": {message}", BOLD)]
    footers: list[tuple[str, str]] = [
        (kind, text)
        for kind, text in (("note", root.note), ("help", root.help))
        if text
    ]

    def add_footers(indent: str) -> None:
        for kind, text in footers:
            result.append(
                indent + paint("= ", BLUE) + paint(kind, BOLD) + f": {text}"
            )

    path: Path | None = location_error.path
    source: list[str] | None = location_error.source
    line_number: int | None = location_error.line_number

    if path is None or source is None or line_number is None:
        add_footers("  ")
        return "\n".join(result)

    position: tuple[int, int] | None = (
        find_token(source, root.token) if root.token else None
    )
    shown: list[int] = [position[0]] if position else list(range(len(source)))
    last_number: int = line_number + max(shown) + 1
    width: int = len(str(last_number))
    gutter: str = paint(" " * width + " |", BLUE)

    location: str = (
        f"{path}:{line_number + (position[0] if position else 0) + 1}"
    )
    if position:
        location += f":{position[1] + 1}"
    result.append(" " * width + paint("--> ", BLUE) + location)
    result.append(gutter)

    for index in shown:
        number: str = str(line_number + index + 1).rjust(width)
        result.append(paint(f"{number} |", BLUE) + " " + source[index])

    if position and root.token:
        marker: str = " " * position[1] + "^" * len(root.token)
        if root.label:
            marker += " " + root.label
        result.append(gutter + " " + paint(marker, style))

    if footers:
        result.append(gutter)
        add_footers(" " * (width + 1))

    return "\n".join(result)


def print_error(
    error: ChronicleError,
    stream: TextIO | None = None,
    severity: str = "error",
) -> None:
    """Print the error in Rust style, with colors for terminals."""

    output: TextIO = stream or sys.stderr
    output.write(
        format_error(error, color=use_color(output), severity=severity) + "\n\n"
    )
