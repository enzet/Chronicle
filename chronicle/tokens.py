r"""Splitting commands into tokens.

Tokens are separated by spaces.  Text in double quotes is a part of one token
even if it contains spaces: `watch "Back to the Future" .en`.  A token that is
entirely quoted is a `Quoted` literal: it is never treated as an argument
prefix or matched against argument patterns.  Inside quotes, `\"` stands for a
quotation mark and `\\` for a backslash.

Quotes inside a token, like `ru"Марина Квасникова"`, only keep the token
together, the token is left as is.

A separate `--` outside quotes starts a comment: the rest of the line is not
split.

A record may span several lines: a line ending with `\` outside quotes and
comments continues on the next line.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from chronicle.errors import ChronicleValueError

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

COMMENT_MARK: str = "--"
"""Token that starts a comment."""

CONTINUATION_MARK: str = "\\"
"""Last character of a line that continues on the next line."""


class Quoted(str):
    """Token that was written in quotes: a literal value."""

    __slots__ = ()


def _read_token(command: str, index: int) -> tuple[str, str, int]:
    """Read token starting at the index.

    :return: raw text of the token, its value inside quotes, and the index
        after the token
    """
    start: int = index
    length: int = len(command)
    raw: str = ""
    in_quotes: bool = False
    quoted_value: str = ""

    while index < length and (in_quotes or command[index] != " "):
        char: str = command[index]
        if in_quotes and char == "\\" and index + 1 < length:
            next_char: str = command[index + 1]
            if next_char in {'"', "\\"}:
                raw += char + next_char
                quoted_value += next_char
                index += 2
                continue
        if char == '"':
            in_quotes = not in_quotes
        elif in_quotes:
            quoted_value += char
        raw += char
        index += 1

    if in_quotes:
        message: str = (
            f"Unterminated quote at position {start + 1} in `{command}`."
        )
        raise ChronicleValueError(
            message, token=raw, label="unterminated quote"
        )

    return raw, quoted_value, index


def split_raw(command: str) -> tuple[list[str], str | None]:
    """Split command into raw tokens and a raw comment.

    Tokens are kept as written, with quotes and escapes.

    :return: raw tokens and the comment starting with `--` (`None` if there
        is no comment)
    """
    tokens: list[str] = []
    index: int = 0

    while index < len(command):
        if command[index] == " ":
            index += 1
            continue
        start: int = index
        raw, _, index = _read_token(command, index)
        if raw == COMMENT_MARK:
            return tokens, command[start:].rstrip()
        tokens.append(raw)

    return tokens, None


def tokenize(command: str) -> tuple[list[str], str | None]:
    """Split command into tokens and a comment.

    :param command: command line without the line break
    :return: tokens and the comment text (`None` if there is no comment)
    """
    tokens: list[str] = []
    index: int = 0
    length: int = len(command)

    while index < length:
        if command[index] == " ":
            index += 1
            continue

        raw, quoted_value, index = _read_token(command, index)

        if raw == COMMENT_MARK:
            return tokens, command[index:].strip() or None

        tokens.append(Quoted(quoted_value) if _is_fully_quoted(raw) else raw)

    return tokens, None


def _is_fully_quoted(raw: str) -> bool:
    """Check whether the whole token is one quoted string."""

    if len(raw) < 2 or raw[0] != '"' or raw[-1] != '"':  # noqa: PLR2004
        return False
    index: int = 1
    while index < len(raw) - 1:
        if raw[index] == "\\" and raw[index + 1] in {'"', "\\"}:
            index += 2
            continue
        if raw[index] == '"':
            return False
        index += 1
    return index == len(raw) - 1


def quote(value: str) -> str:
    """Quote value, escaping quotation marks and backslashes."""

    escaped: str = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def is_plain_token(value: str) -> bool:
    """Check whether value is read back as exactly the same single token."""

    if not value:
        return False
    try:
        tokens, comment = tokenize(value)
    except ChronicleValueError:
        return False
    return (
        comment is None
        and len(tokens) == 1
        and not isinstance(tokens[0], Quoted)
        and tokens[0] == value
    )


def is_continued(line: str) -> bool:
    r"""Check whether the line continues on the next line.

    The line should end with `\` (trailing spaces are allowed) that is not
    inside quotes or a comment.
    """
    stripped: str = line.rstrip()
    if not stripped.endswith(CONTINUATION_MARK):
        return False
    try:
        tokens, comment = tokenize(stripped)
    except ChronicleValueError:
        return False
    return (
        comment is None
        and bool(tokens)
        and not isinstance(tokens[-1], Quoted)
        and tokens[-1].endswith(CONTINUATION_MARK)
    )


def join_lines(
    lines: Iterable[str], source: str = "input"
) -> Iterator[tuple[int, str]]:
    r"""Join lines continued with `\` into records.

    :param lines: lines with or without line breaks
    :param source: name of the input for error messages
    :return: pairs of the 0-based number of the first line of the record and
        the record itself
    """
    parts: list[str] = []
    first: int = 0
    message: str

    for number, raw_line in enumerate(lines):
        line: str = raw_line.rstrip("\r\n")
        if parts and not line.strip():
            message = (
                f"Line {number} of {source} ends with `\\`, but the next line "
                "is empty."
            )
            raise ChronicleValueError(message)
        if not parts:
            first = number
        if is_continued(line):
            parts.append(line.rstrip()[:-1].strip())
            continue
        parts.append(line.strip())
        yield first, " ".join(part for part in parts if part)
        parts = []

    if parts:
        message = (
            f"Line {first + len(parts)} of {source} ends with `\\`, but there "
            "are no more lines."
        )
        raise ChronicleValueError(message)


def join_tokens(tokens: list[str]) -> str:
    """Join tokens back into a command, keeping quoted tokens quoted."""

    return " ".join(
        quote(token) if isinstance(token, Quoted) else token for token in tokens
    )
