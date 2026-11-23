r"""Formatting Chronicle files: wrapping long records with `\`.

Formatting works with the text of records, not with parsed events, so values
are never rewritten: only spaces and line breaks between tokens change.

A record longer than the maximum line length is split into several lines
ending with `\`.  The beginning of the first line (task markers and time) is
kept as is, so aligned columns stay aligned.  Continuation lines are indented
by four spaces relative to the event type.  A prefix is never separated from
its value, and a comment always stays at the end of the record.  A wrapped
record that fits into one line is joined back.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from chronicle.errors import ChronicleValueError
from chronicle.keys import is_key_token
from chronicle.tokens import (
    CONTINUATION_MARK,
    is_continued,
    join_lines,
    split_raw,
    tokenize,
)
from chronicle.value import RECURRENCE_PREFIX

if TYPE_CHECKING:
    from pathlib import Path

    from chronicle.argument import Arguments

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)

CONTINUATION_INDENT: int = 4
"""Indentation of continuation lines relative to the event type."""

LINE_START: re.Pattern = re.compile(
    r"\s*(?:(?:\[[ x]\]|>>>|<!>|<\.>"
    r"|\d[\d:T.-]*(?:/[\d:T.-]*)?|/\d[\d:T.-]*)\s+)*"
)
"""Task markers and time before the event type, e.g. `[x] 10:00/11:00 `."""


def get_prefixes() -> set[str]:
    """Get prefixes of all arguments of known events and objects."""

    from chronicle.timeline import Timeline

    timeline: Timeline = Timeline()
    arguments: list[Arguments] = [
        x.arguments for x in timeline.prefix_to_class.values()
    ] + [x.arguments for x in timeline.objects.prefix_to_class.values()]
    return {
        prefix
        for x in arguments
        for argument in x.arguments
        for prefix in argument.get_prefixes()
    } | {RECURRENCE_PREFIX}


def _get_units(tokens: list[str], prefixes: set[str]) -> list[str]:
    """Group tokens into units that are never split: a prefix with its value."""

    units: list[str] = []
    index: int = 0
    while index < len(tokens):
        token: str = tokens[index]
        is_prefix: bool = token in prefixes or is_key_token(token)
        if is_prefix and index + 1 < len(tokens):
            units.append(f"{tokens[index]} {tokens[index + 1]}")
            index += 2
        else:
            units.append(tokens[index])
            index += 1
    return units


def _join(lines: list[str]) -> str:
    """Join lines of one record into one line, keeping the first line start."""

    parts: list[str] = []
    for index, line in enumerate(lines):
        text: str = line.rstrip()
        if index < len(lines) - 1:
            text = text.removesuffix(CONTINUATION_MARK).rstrip()
        parts.append(text if index == 0 else text.strip())
    return " ".join(part for part in parts if part)


def format_record(
    lines: list[str], line_length: int, prefixes: set[str]
) -> list[str]:
    r"""Format one record.

    :param lines: lines of the record without line breaks; all lines but the
        last one end with `\`
    :param line_length: maximum line length, 0 for no limit
    :param prefixes: argument prefixes that should stay with their values
    :return: new lines of the record without line breaks
    """
    if len(lines) == 1 and (
        not line_length or len(lines[0].rstrip()) <= line_length
    ):
        return lines

    joined: str = _join(lines)
    start: int = LINE_START.match(joined).end()  # type: ignore[union-attr]
    head: str = joined[:start]
    tokens, comment = split_raw(joined[start:])
    if not tokens:
        return [joined]

    units: list[str] = _get_units(tokens, prefixes)
    pieces: list[str] = units[1:] + ([comment] if comment else [])
    single: str = " ".join([head + units[0], *pieces])
    if not line_length or len(single) <= line_length:
        return [single]

    indent: str = " " * (len(head) + CONTINUATION_INDENT)
    result: list[str] = []
    line: str = head + units[0]
    for index, piece in enumerate(pieces):
        # Every line but the last one should have space for ` \`.
        is_last: bool = index == len(pieces) - 1
        limit: int = line_length if is_last else line_length - 2
        # Breaking the line is useless if the piece is not moved left, e.g. a
        # long title after the event type.
        if len(line) + 1 + len(piece) <= limit or len(line) < len(indent):
            line += " " + piece
        else:
            result.append(f"{line} {CONTINUATION_MARK}")
            line = indent + piece
    result.append(line)
    return result


def _split_line_break(line: str) -> tuple[str, str]:
    r"""Split line into text and line break (`\n`, `\r\n`, or nothing)."""
    text: str = line.rstrip("\r\n")
    return text, line[len(text) :]


def _record_tokens(lines: list[str]) -> tuple[list[str], str | None]:
    """Get tokens of a record the same way the parser does."""
    return tokenize(next(join_lines(lines))[1])


def format_text(text: str, line_length: int, prefixes: set[str]) -> str:
    r"""Format text of a Chronicle file.

    Comments, lines that cannot be tokenized, and records with `\` before an
    empty line or the end of file are kept as is.
    """
    lines: list[str] = text.splitlines(keepends=True)
    result: list[str] = []
    index: int = 0

    while index < len(lines):
        group: list[str] = [lines[index]]
        while (
            is_continued(_split_line_break(group[-1])[0])
            and index + len(group) < len(lines)
            and lines[index + len(group)].strip()
        ):
            group.append(lines[index + len(group)])
        index += len(group)

        texts: list[str] = [_split_line_break(line)[0] for line in group]
        if texts[0].lstrip().startswith("--") or is_continued(texts[-1]):
            result.extend(group)
            continue

        try:
            new_texts: list[str] = format_record(texts, line_length, prefixes)
            is_same: bool = _record_tokens(new_texts) == _record_tokens(texts)
        except ChronicleValueError:
            result.extend(group)
            continue

        if new_texts == texts:
            result.extend(group)
            continue
        if not is_same:
            logger.warning("Cannot format record `%s`.", _join(texts))
            result.extend(group)
            continue

        line_break: str = _split_line_break(group[0])[1] or "\n"
        last_line_break: str = _split_line_break(group[-1])[1]
        result.extend(line + line_break for line in new_texts[:-1])
        result.append(new_texts[-1] + last_line_break)

    return "".join(result)


def format_files(paths: list[Path], line_length: int, *, check: bool) -> int:
    """Format Chronicle files in place.

    :param paths: files to format
    :param line_length: maximum line length, 0 for no limit
    :param check: do not write files, only report files that would change
    :return: exit code: 1 if `check` is set and some file would change
    """
    prefixes: set[str] = get_prefixes()
    changed: int = 0

    for path in paths:
        with path.open(encoding="utf-8", newline="") as input_file:
            text: str = input_file.read()
        formatted: str = format_text(text, line_length, prefixes)
        if formatted == text:
            continue
        changed += 1
        if check:
            print(f"Would reformat `{path}`.")
        else:
            with path.open("w", encoding="utf-8", newline="") as output_file:
                output_file.write(formatted)
            print(f"Reformatted `{path}`.")

    verb: str = "would be reformatted" if check else "reformatted"
    print(f"{changed} of {len(paths)} files {verb}.")
    return 1 if check and changed else 0
