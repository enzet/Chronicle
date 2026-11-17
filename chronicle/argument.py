"""Argument parsing utilities."""

from __future__ import annotations

import copy
import html
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

from chronicle.errors import (
    ChronicleAmbiguousArgumentError,
    ChronicleArgumentError,
)

if TYPE_CHECKING:
    import re
    from collections.abc import Callable, Collection

    from chronicle.event.core import Event
    from chronicle.objects.core import Object, Objects

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)


def default_pretty_printer(value: Any) -> str:
    """Return the value based on its type."""

    if isinstance(value, str):
        return value
    if isinstance(value, (float, int, list)):
        return str(value)
    if isinstance(value, set):
        return "(" + ", ".join(value) + ")"
    return value.to_string()


def default_command_printer(value: Any) -> str:
    """Return the value based on its type."""

    if isinstance(value, str):
        return value
    if isinstance(value, (float, int, list)):
        return str(value)
    if isinstance(value, set):
        return "(" + ", ".join(value) + ")"
    return value.to_command()


def _token_to_html(objects: Objects | None, token: str) -> str:
    """Return HTML for a word, replacing an object identifier with its name.

    Undeclared identifiers are shown without `@` and underscores.
    """
    if not token.startswith("@"):
        return html.escape(token)
    object_id: str = token[1:]
    if objects is not None and (found := objects.objects.get(object_id)):
        return found.to_html(objects)
    return html.escape(object_id.replace("_", " "))


def default_html_printer(objects: Objects | None, value: Any) -> str:
    """Return HTML for the value based on its type."""

    if isinstance(value, str):
        return " ".join(_token_to_html(objects, x) for x in value.split(" "))
    if isinstance(value, bool):
        return html.escape(str(value))
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return ", ".join(default_html_printer(objects, x) for x in value)
    if isinstance(value, (set, frozenset)):
        return " ".join(
            f'<span class="tag">{html.escape(x.replace("_", " "))}</span>'
            for x in sorted(value)
        )
    if callable(getattr(value, "to_html", None)):
        return value.to_html(objects)
    if hasattr(value, "to_string"):
        return html.escape(value.to_string())
    return html.escape(value.to_command())


def default_loader(value: Any, _: Objects) -> Any:
    """Return the value as is."""
    return value


@dataclass
class Argument:
    """Argument."""

    key: str
    """Argument key."""

    description: str | None = None
    """Argument description."""

    loader: Callable[[Any, Objects], Any] | None = default_loader
    """Value loader."""

    prefix: str | None = None
    """Prefix word that starts argument value."""

    patterns: list[re.Pattern] | None = None
    """Value patterns."""

    extractors: list[Callable[[Any], Any]] | None = None
    """Functions that extract values from a pattern matchers."""

    pretty_printer: Callable = default_pretty_printer
    """Pretty printer."""

    command_printer: Callable | None = default_command_printer
    """Command printer."""

    html_printer: Callable = default_html_printer
    """HTML printer."""


class Arguments:
    """Arguments parser."""

    def __init__(self, prefixes: list[str], command: str) -> None:
        self.prefixes: list[str] = prefixes
        self.command: str = command
        self.arguments: list[Argument] = []
        self.main_argument: Argument | None = None
        self.class_argument_names: list[str] = []

    def parse(self, tokens: list[str], objects: Objects) -> dict[str, Any]:
        """Parse arguments from command."""

        # Event may have no arguments.
        if not self.arguments:
            return {}

        # TODO(enzet): rewrite, there should be no more than one main argument
        # without patterns. We should check it here.
        main: Argument | None
        if self.main_argument:
            main = self.main_argument
        else:
            main = self.arguments[0] if not self.arguments[0].patterns else None

        result: dict[str, str] = {}

        current_key: str | None = main.key if main else None
        current_loader: Callable[[Any, Objects], Any] | None = (
            main.loader if main else None
        )
        current_value: str = ""

        def load_current() -> None:
            """Load current argument."""
            if not current_loader:
                message = f"No loader for argument `{current_key}`."
                raise ChronicleArgumentError(message)
            if not current_key:
                message = "No key for argument."
                raise ChronicleArgumentError(message)
            result[current_key] = current_loader(current_value, objects)

        for token in tokens:
            detected: Argument | None = None
            message: str

            for argument in self.arguments:
                if token == argument.prefix:
                    if detected:
                        message = (
                            "Token `{token}` is ambiguous, possible arguments: "
                            f"`{detected.key}`, `{argument.key}`."
                        )
                        raise ChronicleAmbiguousArgumentError(message)
                    if current_value:
                        if not current_key:
                            message = (
                                f"No argument key for value `{current_value}` "
                                f"for tokens `{tokens}`."
                            )
                            raise ChronicleArgumentError(message)
                        load_current()
                        current_value = ""
                    current_key = argument.key
                    current_loader = argument.loader
                    detected = argument

                if not argument.patterns:
                    continue

                for i, pattern in enumerate(argument.patterns):
                    if not (matcher := pattern.fullmatch(token)):
                        continue
                    if current_value:
                        if not current_key:
                            message = (
                                f"No argument key for value `{current_value}` "
                                f"for tokens `{tokens}`."
                            )
                            raise ChronicleArgumentError(message)
                        load_current()
                        current_key = None
                        current_value = ""
                    if detected:
                        message = (
                            f"Token `{token}` is ambiguous, possible "
                            f"argument patterns: `{detected.key}`, "
                            f"`{argument.key}`."
                        )
                        raise ChronicleAmbiguousArgumentError(message)
                    if argument.extractors is not None:
                        result[argument.key] = argument.extractors[i](
                            matcher.group
                        )
                    elif argument.loader is not None:
                        result[argument.key] = argument.loader(
                            matcher.group(1), objects
                        )
                    else:
                        message = f"No loader for argument `{argument.key}`."
                        raise ChronicleArgumentError(message)
                    detected = argument

            if not detected:
                current_value += (" " if current_value else "") + token

        if current_value and current_key:
            load_current()

        return result

    def add(
        self,
        argument: Argument,
        *,
        is_insert: bool = False,
        is_main: bool = False,
    ) -> Self:
        """Add argument to a parser."""

        if is_insert:
            self.arguments.insert(0, argument)
        else:
            self.arguments.append(argument)

        if is_main:
            self.main_argument = argument

        return self

    def __add__(self, other: Self) -> Self:
        for argument in other.arguments:
            self.add(argument)
        return self

    def add_class_argument(
        self,
        name: str,
        class_: type,
        *,
        printer: Callable[[Any], str] | None = None,
        command_printer: Callable[[Any], str] | None = None,
    ) -> Self:
        """Add argument using value class.

        Value class should specify patterns and extractors. E.g. language.

        :param printer: function to convert the argument value to its command
            representation, used for text, command, and HTML output
        :param command_printer: function to convert the argument value to its
            command representation only; by default, `format` static method
            of the value class is used if it exists
        """
        argument: Argument = Argument(name)
        if printer is not None:
            argument.pretty_printer = printer
            argument.command_printer = printer
            argument.html_printer = lambda _, value: html.escape(printer(value))
        if command_printer is None:
            command_printer = getattr(class_, "format", None)
        if command_printer is not None:
            argument.command_printer = command_printer

        assert (
            hasattr(class_, "patterns") and hasattr(class_, "extractors")
        ) or hasattr(class_, "prefix"), (
            f"{class_.__name__} should have patterns, extractors or prefix."
        )

        patterns: Any = getattr(class_, "patterns", None)
        extractors: Any = getattr(class_, "extractors", None)
        prefix: Any = getattr(class_, "prefix", None)
        if patterns is not None:
            argument.patterns = patterns
        if extractors is not None:
            argument.extractors = extractors
        if prefix is not None:
            argument.prefix = prefix
            if not argument.patterns:
                # Prefix-only class: value is a plain number following the
                # prefix token; use the class constructor as loader.
                argument.loader = lambda v, _, cls=class_: cls(float(v))

        # Only add to class_argument_names when the class has its own Vim
        # syntax group (i.e. it has patterns). Prefix-only classes are handled
        # via the {Name}Prefix / {Name}PrefixValue mechanism instead.
        if argument.patterns:
            self.class_argument_names.append(class_.__name__)

        self.arguments.append(argument)

        return self

    def add_object_argument(
        self,
        name: str,
        class_: type[Object],
        *,
        is_insert: bool = False,
        is_main: bool = False,
        prefix: str | None = None,
    ) -> Self:
        """Add argument using object class.

        Value of this argument is a link to an object or a simple description
        of an object.

        :param prefix: prefix word of the argument instead of the default
            prefix of the object class
        """

        def object_loader(value: str, objects: Objects) -> Any:
            """Get an existing object or create a new one."""
            if value.startswith("@"):
                return objects.get_object(value)
            new_object = class_.from_value(value)
            new_object.inline_value = value
            objects.set_object("CHRONICLE_DEFAULT_" + value, new_object)
            return new_object

        def to_command(value: Any) -> str:
            return value.to_reference()

        argument: Argument = Argument(
            name,
            loader=object_loader,
            command_printer=to_command,
            html_printer=lambda objects, value: value.to_argument_html(objects),
            prefix=prefix or class_.prefix,
        )
        if is_insert:
            self.arguments.insert(0, argument)
        else:
            self.arguments.append(argument)

        if is_main:
            self.main_argument = argument

        return self

    def to_string(self, value: Any) -> str:
        """Get text representation of arguments."""

        text: str = self.command
        for argument in self.arguments:
            if hasattr(value, argument.key) and getattr(value, argument.key):
                string: str = argument.pretty_printer(
                    getattr(value, argument.key)
                )
                if string:
                    text += " " + string
        return text

    def to_html(
        self, objects: Objects, value: Any, exclude: Collection[str] = ()
    ) -> str:
        """Get HTML representation of arguments.

        :param exclude: keys of arguments not to show
        """

        text: str = html.escape(self.command)
        for argument in self.arguments:
            if argument.key in exclude:
                continue
            if hasattr(value, argument.key) and getattr(value, argument.key):
                string: str = argument.html_printer(
                    objects, getattr(value, argument.key)
                )
                if string:
                    text += " " + string
        return text

    def get_vim_syntax(self) -> str:
        """Get syntax of arguments in Vim format."""
        return ",".join(self.class_argument_names)

    @staticmethod
    def _value_to_command_string(argument: Argument, v: Any) -> str:
        """Serialize a single argument value to its command string form."""
        if argument.command_printer:
            return argument.command_printer(v)
        if getattr(v, "to_command", None):
            return v.to_command()
        if isinstance(v, float):
            return f"{v:.2f}"
        return str(v)

    def get_main_argument(self) -> Argument | None:
        """Get argument that takes words not matched by other arguments."""

        if self.main_argument:
            return self.main_argument
        if self.arguments and not self.arguments[0].patterns:
            return self.arguments[0]
        return None

    def to_command_parts(self, value: Any) -> list[str]:
        """Get command representation of argument values of an entity.

        The main argument goes first: words after a prefixed argument would be
        parsed as a part of its value.  Values of arguments that have a prefix
        and do not match argument patterns are preceded by the prefix, e.g.
        `using @netflix`.
        """
        main: Argument | None = self.get_main_argument()
        arguments: list[Argument] = [main] if main else []
        arguments += [x for x in self.arguments if x is not main]

        parts: list[str] = []
        for argument in arguments:
            if not hasattr(value, argument.key):
                logger.error("No %s of %s.", argument.key, value)
                continue
            if not getattr(value, argument.key):
                continue
            try:
                string: str = self._value_to_command_string(
                    argument, getattr(value, argument.key)
                )
            except AttributeError:
                logger.exception(
                    "Cannot print command for %s of %s.", argument.key, value
                )
                continue
            if not string:
                continue
            if (
                argument.prefix
                and not string.startswith(argument.prefix + " ")
                and not any(
                    pattern.fullmatch(string)
                    for pattern in argument.patterns or []
                )
            ):
                string = f"{argument.prefix} {string}"
            parts.append(string)
        return parts

    def to_object_command(self, value: Any) -> str:
        """Convert entity with arguments to normalized command."""
        return " ".join(self.to_command_parts(value))

    def to_command(self, event: Event) -> str:
        """Get command representation of event."""
        return " ".join([self.prefixes[0], *self.to_command_parts(event)])

    def replace(self, prefixes: list[str], command: str) -> Arguments:
        new_arguments = copy.deepcopy(self)
        new_arguments.prefixes = prefixes
        new_arguments.command = command
        return new_arguments
