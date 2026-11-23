"""Vim syntax generation for Chronicle files.

The syntax file is the static header `syntax/chronicle_header.vim` followed by
rules generated from event and object classes, so that argument patterns and
prefixes stay in sync with the parser.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from chronicle.argument import Arguments
    from chronicle.event.core import Event
    from chronicle.objects.core import Object

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

WORD_START: str = r"%(\S)@<!"
"""Very magic look-behind: nothing but whitespace before the token."""

WORD_END: str = r"%(\S)@!"
"""Very magic look-ahead: nothing but whitespace after the token."""

QUOTED_PATTERN: str = r'"%([^"\\]|\\.)*"'

COMMON_CONTAINS: str = (
    "chronicleString,chronicleVariable,chronicleTask,chronicleTag,"
    "chronicleLink,chronicleComment,chronicleContinuation,chronicleKey"
)
"""Groups that may appear in any event or object line."""

RECORD_END: str = r"/\v%(\\\s*)@<!$/"
r"""End of a record: end of line not preceded by `\` (line continuation)."""

COLORS: dict[str, str] = {
    "black": "Black",
    "blue": "Blue",
    "darkblue": "DarkBlue",
    "darkgray": "DarkGray",
    "darkgreen": "DarkGreen",
    "darkgrey": "DarkGray",
    "darkred": "DarkRed",
    "gray": "Gray",
    "green": "Green",
    "grey": "Gray",
    "lightblue": "LightBlue",
    "lightgray": "LightGray",
    "lightgreen": "LightGreen",
    "lightgrey": "LightGray",
    "lightred": "LightRed",
    "red": "Red",
    "rose": "Rose",
    "white": "White",
    "yellow": "Yellow",
}
"""Color words of objects and their `chronicleEventValue*` groups."""


def python_pattern_to_vim(pattern: str) -> str:
    r"""Convert Python regular expression into a Vim very magic (`\v`) one."""

    # Named groups become plain groups.
    pattern = re.sub(r"\?P<[^>]*>", "", pattern)
    # Line anchors are removed: patterns are matched inside a line.
    pattern = pattern.removeprefix("^")
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1]
    # Characters that are special in very magic mode but not in Python.
    pattern = re.sub(r"(?<!\\)([/%@=<>~&])", r"\\\1", pattern)
    # All groups are non-capturing: Vim allows only 9 capturing groups.
    return re.sub(r"(?<!\\)\((?:\?:)?", "%(", pattern)


def _prefix_alternation(prefixes: Iterable[str]) -> str:
    """Create very magic alternation of command prefixes, longest first."""
    words: list[str] = sorted(prefixes, key=lambda x: (-len(x), x))
    for word in words:
        if not re.fullmatch(r"[\w:]+", word):
            message: str = f"Unsupported prefix `{word}`."
            raise ValueError(message)
    if len(words) == 1:
        return words[0]
    return "%(" + "|".join(words) + ")"


def get_arguments_syntax(
    name: str, arguments: Arguments, prefix_value_group: str
) -> tuple[str, str]:
    """Get Vim syntax for arguments of an event or object.

    :param name: name prefix of syntax groups
    :param arguments: arguments of an event or object class
    :param prefix_value_group: highlight group for values after prefixes
    :return: syntax definitions and comma-separated groups to contain
    """
    syntax: str = f"highlight link {name}Arguments chronicleEventValue\n"
    contains: str = f"{name}Arguments"

    prefixes: list[str] = sorted(
        {prefix for x in arguments.arguments for prefix in x.get_prefixes()}
    )
    if prefixes:
        syntax += (
            f"highlight link {name}Prefix Prefix\n"
            f"highlight link {name}PrefixValue {prefix_value_group}\n"
            f"syntax match {name}PrefixValue"
            f" /\\v{QUOTED_PATTERN}|\\S+/ contained\n"
            f"syntax match {name}Prefix"
            f" /\\v{WORD_START}{_prefix_alternation(prefixes)}{WORD_END}/"
            f" contained nextgroup={name}PrefixValue skipwhite\n"
        )
        contains += f",{name}Prefix"

    seen: set[str] = set()
    for argument in arguments.arguments:
        for pattern in argument.patterns or []:
            text: str = python_pattern_to_vim(pattern.pattern)
            if text in seen:
                continue
            seen.add(text)
            syntax += (
                f"syntax match {name}Arguments"
                f" /\\v{WORD_START}%({text}){WORD_END}/ contained\n"
            )

    return syntax, contains


def get_event_syntax(class_: type[Event]) -> str:
    """Get Vim syntax definition of an event class.

    The event type should be a whole word, so that a type inside another word,
    like `read` in `bread`, is not highlighted.  Vim word boundaries `<` and
    `>` are used instead of look-arounds: patterns starting with a literal
    word are much faster, and there are hundreds of event types.
    """
    name: str = class_.__name__.removesuffix("Event")
    syntax, contains = get_arguments_syntax(
        name, class_.arguments, "chroniclePrefixValue"
    )
    syntax += (
        f"syntax region {name}Line matchgroup=TypeFormat"
        f" start=/\\v<{_prefix_alternation(class_.arguments.prefixes)}>/"
        f" end={RECORD_END} contains={contains},{COMMON_CONTAINS}\n"
    )
    return syntax


def get_object_syntax(class_: type[Object]) -> str:
    """Get Vim syntax definition of an object class.

    Object declaration looks like `book @dune = "Dune"`.  Groups have the
    `Object` suffix not to mix with events of the same name, like `watch`.
    """
    name: str = class_.__name__ + "Object"
    syntax, contains = get_arguments_syntax(
        name, class_.arguments, "chronicleEventValue"
    )
    syntax += (
        f"syntax region {name}Line matchgroup=TypeFormat"
        f" start=/\\v^\\s*\\zs{_prefix_alternation(class_.arguments.prefixes)}"
        r"\ze\s+\@?\w+\s+\=%(\s|$)/"
        f" end={RECORD_END}"
        f" contains={contains},@chronicleColors,{COMMON_CONTAINS}\n"
    )
    return syntax


def get_colors_syntax() -> str:
    """Get Vim syntax for color words of objects.

    Color words are defined after argument patterns: when several items match
    at the same position, Vim uses the last defined one.
    """
    syntax: str = ""
    for word, color in COLORS.items():
        group: str = f"chronicleColor{color}"
        syntax += (
            f"highlight default link {group} chronicleEventValue{color}\n"
            f"syntax match {group} /\\v{WORD_START}{word}{WORD_END}/"
            " contained\n"
            f"syntax cluster chronicleColors add={group}\n"
        )
    return syntax


def get_vim_syntax(
    header: str,
    event_classes: Iterable[type[Event]],
    object_classes: Iterable[type[Object]],
) -> str:
    """Get the whole Vim syntax file.

    Object rules go after event rules: an object declaration like
    `watch @id = ...` should not be highlighted as a `watch` event.

    :param header: static part of the syntax file
    :param event_classes: event classes, may contain duplicates
    :param object_classes: object classes, may contain duplicates
    """
    syntax: str = header
    for event_class in dict.fromkeys(event_classes):
        syntax += "\n" + get_event_syntax(event_class)
    for object_class in dict.fromkeys(object_classes):
        syntax += "\n" + get_object_syntax(object_class)
    syntax += "\n" + get_colors_syntax()
    syntax += '\nlet b:current_syntax = "chronicle"\n'
    return syntax
