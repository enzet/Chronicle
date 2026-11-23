"""TextMate grammar generation for Chronicle files.

The grammar is used by the VS Code extension in `syntax/vscode`.  Like
the Vim syntax file, it is generated from event and object classes, so that
argument patterns and prefixes stay in sync with the parser.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from chronicle.argument import Arguments
    from chronicle.event.core import Event
    from chronicle.objects.core import Object

    EntityClass = type[Event | Object]

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

SCOPE_NAME: str = "source.chronicle"

TIME_PATTERN: str = r"(?:[0-9][0-9:T.-]*(?:/[0-9:T.-]*)?|/[0-9][0-9:T.-]*)"
"""Time token: moment or interval with optional start or end."""

WORD_START: str = r"(?<!\S)"
WORD_END: str = r"(?!\S)"

QUOTED_PATTERN: str = r'"(?:[^"\\]|\\.)*"'

RECORD_END: str = r"(?<![\\\s])(?=\s*$)"
r"""End of a record: end of line, unless its last non-space character is `\`.

Oniguruma look-behinds should have fixed length, so the end is the position
followed only by spaces and preceded by neither a space nor `\`.
"""

EVENT_LINE_START: str = (
    r"^\s*"
    r"(?:(>>>)\s+)?"
    r"(?:(\[(?: |x|×|-|/)\])\s+)?"
    r"(?:(<[!.*]>)\s+)?"
    rf"(?:({TIME_PATTERN})\s+)?"
)
"""Everything that may precede the event type: plan and task markers, time."""

EVENT_LINE_CAPTURES: dict[str, dict[str, str]] = {
    "1": {"name": "keyword.control.scheduled.chronicle"},
    "2": {"name": "markup.list.task.chronicle"},
    "3": {"name": "markup.bold.priority.chronicle"},
    "4": {"name": "constant.numeric.time.chronicle"},
    "5": {"name": "keyword.other.event.chronicle"},
}


def python_pattern_to_textmate(pattern: str) -> str:
    """Convert Python regular expression into Oniguruma one.

    Named groups are replaced with plain groups, line anchors are removed
    because the pattern is matched against one token inside a line.
    """
    pattern = re.sub(r"\(\?P<[^>]*>", "(", pattern)
    pattern = pattern.removeprefix("^")
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1]
    return pattern


def _alternation(words: list[str]) -> str:
    """Create alternation of literal words, longest first."""
    return "|".join(re.escape(x) for x in sorted(words, key=lambda x: -len(x)))


def get_arguments_patterns(arguments: Arguments) -> list[dict[str, Any]]:
    """Get TextMate patterns for arguments of an event or object."""

    patterns: list[dict[str, Any]] = [
        {"include": "#comment"},
        {"include": "#string"},
    ]
    prefixes: list[str] = sorted(
        {prefix for x in arguments.arguments for prefix in x.get_prefixes()}
    )
    if prefixes:
        patterns.append(
            {
                "match": (
                    rf"{WORD_START}({_alternation(prefixes)}){WORD_END}"
                    rf"(?:\s+({QUOTED_PATTERN}|\S+))?"
                ),
                "captures": {
                    "1": {"name": "storage.modifier.prefix.chronicle"},
                    "2": {"name": "variable.parameter.chronicle"},
                },
            }
        )
    seen: set[str] = set()
    for argument in arguments.arguments:
        for pattern in argument.patterns or []:
            text: str = python_pattern_to_textmate(pattern.pattern)
            if text in seen:
                continue
            seen.add(text)
            patterns.append(
                {
                    "match": rf"{WORD_START}(?:{text}){WORD_END}",
                    "name": "constant.other.value.chronicle",
                }
            )
    patterns.append({"include": "#common"})
    return patterns


def _group_by_arguments(
    prefix_to_class: Mapping[str, EntityClass],
) -> list[tuple[list[str], list[dict[str, Any]]]]:
    """Group command prefixes by patterns of their arguments.

    Many classes share the same arguments, so one rule per distinct set of
    argument patterns keeps the grammar small.
    """
    groups: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
    for prefix, class_ in prefix_to_class.items():
        arguments_patterns = get_arguments_patterns(class_.arguments)
        serialized: str = json.dumps(arguments_patterns, sort_keys=True)
        groups.setdefault(serialized, ([], arguments_patterns))[0].append(
            prefix
        )
    return list(groups.values())


def get_textmate_grammar(
    event_classes: Mapping[str, type[Event]],
    object_classes: Mapping[str, type[Object]],
) -> dict[str, Any]:
    """Get TextMate grammar for Chronicle files.

    :param event_classes: mapping from command prefixes to event classes
    :param object_classes: mapping from command prefixes to object classes
    """
    repository: dict[str, Any] = {
        "comment": {
            "match": rf"{WORD_START}--{WORD_END}.*$",
            "name": "comment.line.double-dash.chronicle",
        },
        "string": {
            "begin": '"',
            "end": '"',
            "name": "string.quoted.double.chronicle",
            "patterns": [
                {
                    "match": r'\\["\\]',
                    "name": "constant.character.escape.chronicle",
                }
            ],
        },
        "common": {
            "patterns": [
                {
                    "match": r"\\\s*$",
                    "name": "punctuation.separator.continuation.chronicle",
                },
                {
                    # Recurrence and user-defined keys of any event.
                    "match": (
                        rf"{WORD_START}([a-z_][a-z0-9_]*:){WORD_END}"
                        rf"(?:\s+({QUOTED_PATTERN}|\S+))?"
                    ),
                    "captures": {
                        "1": {"name": "storage.modifier.prefix.chronicle"},
                        "2": {"name": "variable.parameter.chronicle"},
                    },
                },
                {
                    "match": r"https?://\S+",
                    "name": "markup.underline.link.chronicle",
                },
                {
                    "match": rf"{WORD_START}@[A-Za-z0-9_]+",
                    "name": "variable.other.reference.chronicle",
                },
                {
                    "match": rf"{WORD_START}:[A-Za-z0-9_]+{WORD_END}",
                    "name": "entity.name.function.alias.chronicle",
                },
            ]
        },
    }
    patterns: list[dict[str, Any]] = [
        {"include": "#comment"},
        {
            "match": (
                r"^\s*(\d{4}-\d{2}-\d{2})(?:\s+(Mo|Tu|We|Th|Fr|Sa|Su))?\s*$"
            ),
            "captures": {
                "1": {"name": "markup.heading.date.chronicle"},
                "2": {"name": "markup.heading.weekday.chronicle"},
            },
        },
        {
            "begin": r"^\s*(key)\s+(\S+)\s+(=)(?=\s|$)",
            "end": RECORD_END,
            "beginCaptures": {
                "1": {"name": "keyword.other.key.chronicle"},
                "2": {"name": "entity.name.function.key.chronicle"},
                "3": {"name": "keyword.operator.assignment.chronicle"},
            },
            "patterns": [{"include": "#comment"}],
        },
        {
            "begin": r"^\s*(alias)\s+(\S+)\s+(=)(?=\s|$)",
            "end": RECORD_END,
            "beginCaptures": {
                "1": {"name": "keyword.other.alias.chronicle"},
                "2": {"name": "entity.name.function.alias.chronicle"},
                "3": {"name": "keyword.operator.assignment.chronicle"},
            },
            "patterns": [
                {"include": "#comment"},
                {"include": "#string"},
                {"include": "#common"},
            ],
        },
    ]

    for index, (prefixes, arguments_patterns) in enumerate(
        _group_by_arguments(object_classes)
    ):
        key: str = f"objects-{index}"
        repository[key] = {
            "begin": (
                rf"^\s*({_alternation(prefixes)})\s+(@?[A-Za-z0-9_]+)"
                r"\s+(=)(?=\s|$)"
            ),
            "end": RECORD_END,
            "beginCaptures": {
                "1": {"name": "storage.type.object.chronicle"},
                "2": {"name": "entity.name.object.chronicle"},
                "3": {"name": "keyword.operator.assignment.chronicle"},
            },
            "patterns": arguments_patterns,
        }
        patterns.append({"include": f"#{key}"})

    for index, (prefixes, arguments_patterns) in enumerate(
        _group_by_arguments(event_classes)
    ):
        key = f"events-{index}"
        repository[key] = {
            "begin": (
                EVENT_LINE_START + rf"({_alternation(prefixes)}){WORD_END}"
            ),
            "end": RECORD_END,
            "beginCaptures": EVENT_LINE_CAPTURES,
            "patterns": arguments_patterns,
        }
        patterns.append({"include": f"#{key}"})

    # Lines with unknown event types: highlight markers and time only.
    patterns.append(
        {
            "begin": EVENT_LINE_START + r"(?=\S)",
            "end": RECORD_END,
            "beginCaptures": EVENT_LINE_CAPTURES,
            "patterns": [
                {"include": "#comment"},
                {"include": "#string"},
                {"include": "#common"},
            ],
        }
    )

    return {
        "$schema": (
            "https://raw.githubusercontent.com/martinring/tmlanguage/"
            "master/tmlanguage.json"
        ),
        "name": "Chronicle",
        "scopeName": SCOPE_NAME,
        "comment": "Generated by Chronicle, do not edit.",
        "patterns": patterns,
        "repository": repository,
    }
