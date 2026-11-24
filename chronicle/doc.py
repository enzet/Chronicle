"""Reference documentation generation in Moire format.

Documentation of events, objects, and their arguments is generated from the
argument parsers and docstrings of event and object classes, so that it stays
in sync with the code.  Descriptions of arguments are taken from attribute
docstrings, the string literals that follow class attribute declarations:

```python
audio: Audio | None = None
\"\"\"What was listened to: a podcast, an audiobook, or other audio.\"\"\"
```

Such docstrings are not available at runtime, so they are read from the
source code of the classes.
"""

from __future__ import annotations

import ast
import inspect
import itertools
import re
import textwrap
from functools import cache
from typing import TYPE_CHECKING

from chronicle.objects.core import Object

if TYPE_CHECKING:
    from collections.abc import Iterable

    from chronicle.argument import Argument, Arguments
    from chronicle.event.core import Event

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

MOIRE_SPECIAL_CHARACTERS: re.Pattern = re.compile(r"([\\{}\[\]])")
"""Characters that should be escaped with a backslash in Moire text."""

INLINE_CODE_PATTERN: re.Pattern = re.compile(r"`([^`]+)`")
"""Inline code in docstrings, e.g. `listen @inner_french`."""

EXAMPLES_PATTERN: re.Pattern = re.compile(r"e\.g\.((?:[^.`]|`[^`]*`)*)")
"""Examples in docstrings: inline code after `e.g.` up to the end of the
sentence."""


def escape(text: str) -> str:
    """Escape special Moire characters in plain text."""
    return MOIRE_SPECIAL_CHARACTERS.sub(r"\\\1", text)


def code(text: str) -> str:
    """Get Moire inline code."""
    return f"\\c {{{escape(text)}}}"


def docstring_to_moire(text: str) -> str:
    """Convert a paragraph of a docstring into Moire text.

    Lines are joined, and text between backticks becomes inline code.
    """
    text = " ".join(text.split())
    result: str = ""
    position: int = 0
    for match in INLINE_CODE_PATTERN.finditer(text):
        result += escape(text[position : match.start()]) + code(match.group(1))
        position = match.end()
    return result + escape(text[position:])


def get_class_docstring(class_: type) -> str | None:
    """Get docstring written in the class itself.

    Data classes without docstrings get a generated one with their signature,
    e.g. `Event(time, source)`, that is not a description.  Docstrings of base
    classes are not inherited.
    """
    docstring: str | None = class_.__dict__.get("__doc__")
    if not docstring or docstring.startswith(class_.__name__ + "("):
        return None
    return docstring


def get_docstring_examples(docstrings: Iterable[str | None]) -> list[str]:
    """Get examples from docstrings: inline code after `e.g.`."""
    examples: list[str] = []
    for docstring in docstrings:
        for match in EXAMPLES_PATTERN.finditer(docstring or ""):
            examples += INLINE_CODE_PATTERN.findall(match.group(1))
    return list(dict.fromkeys(examples))


def get_examples(class_: type) -> list[str]:
    """Get examples of command representation of values of a value class.

    Examples are taken from docstrings of the class and of its `format` and
    `to_command` methods.
    """
    return get_docstring_examples(
        [
            get_class_docstring(class_),
            getattr(getattr(class_, "format", None), "__doc__", None),
            getattr(getattr(class_, "to_command", None), "__doc__", None),
        ]
    )


def get_paragraphs(docstring: str | None) -> list[str]:
    """Split a docstring into paragraphs, without Sphinx field lists.

    Paragraphs starting with `:param`, `:return`, etc. and `TODO` notes are
    dropped: they are meant for developers, not for users.
    """
    if not docstring:
        return []
    paragraphs: list[str] = []
    for paragraph in inspect.cleandoc(docstring).split("\n\n"):
        stripped: str = paragraph.strip()
        if not stripped or stripped.startswith((":", "TODO")):
            continue
        paragraphs.append(stripped)
    return paragraphs


def get_summary(docstring: str | None) -> str | None:
    """Get the first paragraph of a docstring."""
    paragraphs: list[str] = get_paragraphs(docstring)
    return paragraphs[0] if paragraphs else None


@cache
def _get_own_attribute_docstrings(class_: type) -> dict[str, str]:
    """Get docstrings of attributes declared in the class body itself."""

    try:
        source: str = textwrap.dedent(inspect.getsource(class_))
    except (OSError, TypeError):
        return {}

    tree: ast.Module = ast.parse(source)
    if not tree.body or not isinstance(tree.body[0], ast.ClassDef):
        return {}

    result: dict[str, str] = {}
    body: list[ast.stmt] = tree.body[0].body
    for statement, next_statement in itertools.pairwise(body):
        if not (
            isinstance(next_statement, ast.Expr)
            and isinstance(next_statement.value, ast.Constant)
            and isinstance(next_statement.value.value, str)
        ):
            continue
        target: ast.expr | None = None
        if isinstance(statement, ast.AnnAssign):
            target = statement.target
        elif isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
        if isinstance(target, ast.Name):
            result[target.id] = next_statement.value.value
    return result


def get_attribute_docstrings(class_: type) -> dict[str, str]:
    """Get docstrings of class attributes, including inherited ones."""

    result: dict[str, str] = {}
    for base in reversed(class_.__mro__):
        result |= _get_own_attribute_docstrings(base)
    return result


def get_event_label(event_class: type[Event]) -> str:
    """Get Moire label of an event section."""
    return "event-" + event_class.arguments.prefixes[0]


def get_object_label(object_class: type[Object]) -> str:
    """Get Moire label of an object section."""
    return "object-" + object_class.arguments.prefixes[0]


class DocumentationGenerator:
    """Generator of reference documentation for events and objects."""

    def __init__(
        self,
        event_classes: Iterable[type[Event]],
        object_classes: Iterable[type[Object]],
    ) -> None:
        """Initialize generator.

        Classes without command prefixes cannot be used in Chronicle files
        directly, so they are not documented.

        :param event_classes: event classes, may contain duplicates
        :param object_classes: object classes, may contain duplicates
        """
        self.event_classes: list[type[Event]] = sorted(
            (x for x in dict.fromkeys(event_classes) if x.arguments.prefixes),
            key=lambda x: x.arguments.prefixes[0],
        )
        self.object_classes: list[type[Object]] = sorted(
            (x for x in dict.fromkeys(object_classes) if x.arguments.prefixes),
            key=lambda x: x.arguments.prefixes[0],
        )
        self.documented_objects: set[type[Object]] = set(self.object_classes)

    def get_type_reference(self, class_: type[Object]) -> str:
        """Get reference to an object type, a link if it is documented."""

        if class_ in self.documented_objects:
            return (
                f"\\ref {{#{get_object_label(class_)}}} "
                f"{{{escape(class_.arguments.prefixes[0])}}}"
            )
        # Abstract object type, e.g. `Audio`: list documented subtypes.
        subtypes: list[str] = [
            self.get_type_reference(x)
            for x in self.object_classes
            if issubclass(x, class_)
        ]
        name: str = escape(class_.__name__.lower())
        if subtypes:
            return f"{name} ({', '.join(subtypes)})"
        return name

    def get_argument_form(
        self, argument: Argument, docstrings: dict[str, str]
    ) -> str:
        """Get Moire description of how the argument value is written.

        Values matched by patterns are shown by examples from docstrings of
        the value class or of the class attribute, or by the patterns
        themselves if there are no examples.
        """
        value_class: type | None = argument.value_class
        prefixes: list[str] = argument.get_prefixes()
        prefix_text: str = ", ".join(code(x) for x in prefixes)

        if isinstance(value_class, type) and issubclass(value_class, Object):
            # Arguments with patterns accept only references, other ones also
            # accept a simple description of an object.
            value: str = (
                code("@<id>")
                + (", " if argument.patterns else " or text, ")
                + self.get_type_reference(value_class)
            )
            return f"{prefix_text} followed by {value}" if prefixes else value

        if not argument.patterns:
            return f"{prefix_text} followed by a value" if prefixes else "text"

        examples: list[str] = (
            get_examples(value_class) if value_class is not None else []
        ) or get_docstring_examples([docstrings.get(argument.key)])
        if argument.key == "color":
            value = "color name"
        elif examples:
            value = "e.g. " + ", ".join(code(x) for x in examples)
        else:
            value = ", ".join(code(x.pattern) for x in argument.patterns)

        if prefixes and not any(
            x.startswith(tuple(prefixes)) for x in examples
        ):
            value += f", or {prefix_text} followed by a value"
        return value

    @staticmethod
    def get_argument_description(
        argument: Argument, docstrings: dict[str, str]
    ) -> str:
        """Get Moire description of an argument.

        The description is taken from the argument itself, from the docstring
        of the class attribute with the same name, or from the docstring of
        the value class, in this order.
        """
        text: str | None = argument.description or get_summary(
            docstrings.get(argument.key)
        )
        if not text and argument.value_class is not None:
            text = get_summary(get_class_docstring(argument.value_class))
        return docstring_to_moire(text) if text else ""

    def get_arguments_table(self, arguments: Arguments, class_: type) -> str:
        """Get Moire table of arguments of an event or an object."""

        if not arguments.arguments:
            return "No arguments.\n"

        docstrings: dict[str, str] = get_attribute_docstrings(class_)
        main: Argument | None = arguments.get_main_argument()
        rows: list[str] = ["    {{Argument} {Written as} {Description}}"]
        for argument in arguments.arguments:
            name: str = code(argument.key.removesuffix("_"))
            if argument is main:
                name += " (main)"
            rows.append(
                f"    {{{{{name}}} "
                f"{{{self.get_argument_form(argument, docstrings)}}} "
                f"{{{self.get_argument_description(argument, docstrings)}}}}}"
            )

        return "\\table\n" + "\n".join(rows) + "\n"

    @staticmethod
    def get_description(class_: type) -> str:
        """Get Moire paragraphs from a class docstring."""
        return "\n\n".join(
            docstring_to_moire(x)
            for x in get_paragraphs(get_class_docstring(class_))
        )

    def get_event_section(self, event_class: type[Event]) -> str:
        """Get Moire section documenting an event."""

        prefixes: list[str] = event_class.arguments.prefixes
        text: str = (
            f"\\3 {{{escape(prefixes[0])}}} {{{get_event_label(event_class)}}}"
            "\n\n"
        )
        if description := self.get_description(event_class):
            text += description + "\n\n"
        if len(prefixes) > 1:
            text += (
                "Also written as "
                + ", ".join(code(x) for x in prefixes[1:])
                + ".\n\n"
            )
        return text + self.get_arguments_table(
            event_class.arguments, event_class
        )

    def get_object_section(self, object_class: type[Object]) -> str:
        """Get Moire section documenting an object type."""

        prefixes: list[str] = object_class.arguments.prefixes
        text: str = (
            f"\\3 {{{escape(prefixes[0])}}} "
            f"{{{get_object_label(object_class)}}}\n\n"
        )
        if description := self.get_description(object_class):
            text += description + "\n\n"

        text += (
            "Declaration: "
            + code(f"{prefixes[0]} @<id> = <arguments>")
            + ".\n\n"
        )
        if len(prefixes) > 1:
            text += (
                "Also declared as "
                + ", ".join(code(x) for x in prefixes[1:])
                + ".\n\n"
            )

        parent: type = object_class.__mro__[1]
        if issubclass(parent, Object) and parent is not Object:
            text += f"Kind of {self.get_type_reference(parent)}.\n\n"

        if object_class.prefix:
            text += (
                "As an event argument, it is written after "
                + code(object_class.prefix)
                + ", e.g. "
                + code(f"{object_class.prefix} @<id>")
                + ".\n\n"
            )

        return text + self.get_arguments_table(
            object_class.arguments, object_class
        )

    def generate(self) -> str:
        """Get the whole reference documentation in Moire format."""

        text: str = (
            "\\1 {Chronicle reference} {reference}\n\n"
            "This file is generated from the source code by "
            + code("chronicle doc")
            + ", do not edit it manually.\n\n"
            "Arguments of events and objects may go in any order: they are "
            "recognized by their prefixes or by the form of their values.  "
            "The main argument takes a value that is not recognized as any "
            "other argument.  Values with spaces should be quoted.\n\n"
            "\\2 {Events} {events}\n\n"
        )
        text += "\n\n".join(
            self.get_event_section(x) for x in self.event_classes
        )
        text += "\n\\2 {Objects} {objects}\n\n"
        text += "\n\n".join(
            self.get_object_section(x) for x in self.object_classes
        )
        return text
