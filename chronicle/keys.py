"""User-defined keys of events and objects.

Events and objects have built-in arguments, e.g. `carbs:` of `eat`.  Other
`key: value` pairs should be declared first:

    key mood = integer for feel, sleep
    key size = text for clothes, shoes
    key mentor = @person for learn
    key note = text for any

Values of declared keys are stored in the `fields` dictionary of the event or
object.  An undeclared key is an error, so typos are not silently accepted.

If Chronicle gets a built-in argument with the same key, the declaration still
wins (with a warning), so the meaning of the data never changes after an
update.
"""

from __future__ import annotations

import difflib
import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from chronicle.errors import ChronicleArgumentError, ChronicleValueError
from chronicle.time import Moment, Timedelta
from chronicle.tokens import Quoted, is_plain_token, quote

if TYPE_CHECKING:
    from collections.abc import Collection

    from chronicle.objects.core import Objects

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)

KEY_DECLARATION: str = "key"
"""First word of a key declaration."""

ANY: str = "any"
"""Scope of a key that may be used with any event or object."""

KEY_PATTERN: re.Pattern = re.compile(r"[a-z_][a-z0-9_]*")
"""Name of a key, without the colon."""

KEY_TOKEN_PATTERN: re.Pattern = re.compile(r"[a-z_][a-z0-9_]*:")
"""Token that starts a `key: value` pair."""

TYPES: list[str] = ["text", "number", "integer", "date", "duration"]
"""Value types, besides object references like `@person`."""

RESERVED: set[str] = {"every"}
"""Keys of any event that cannot be declared."""


def is_key_token(token: str) -> bool:
    """Check whether the token starts a `key: value` pair."""
    return not isinstance(token, Quoted) and bool(
        KEY_TOKEN_PATTERN.fullmatch(token)
    )


def format_value(value: Any) -> str:
    """Get command representation of a value of a declared key."""

    from chronicle.objects.core import Object

    if isinstance(value, str):
        return value if is_plain_token(value) else quote(value)
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Moment):
        return value.to_pseudo_edtf()
    if isinstance(value, Timedelta):
        return value.to_command()
    if isinstance(value, Object):
        return value.to_reference()
    return str(value)


@dataclass
class KeyDefinition:
    """Declaration of a user-defined key."""

    name: str
    """Key without the colon, e.g. `mood`."""

    type_: str
    """Value type: `text`, `number`, `integer`, `date`, `duration`, or an
    object type with `@`, e.g. `@person`."""

    classes: tuple[type, ...] | None
    """Event or object classes the key may be used with, `None` for any."""

    scope: tuple[str, ...] = (ANY,)
    """Event or object types as written in the declaration."""

    def to_command(self) -> str:
        """Get declaration command, e.g. `key mood = integer for feel`."""
        return (
            f"{KEY_DECLARATION} {self.name} = {self.type_} "
            f"for {', '.join(self.scope)}"
        )

    def is_applicable(self, class_: type) -> bool:
        """Check whether the key may be used with the event or object class."""
        return self.classes is None or issubclass(class_, self.classes)

    def load(self, value: str, objects: Objects) -> Any:
        """Parse the value of the key."""

        message: str
        try:
            if self.type_ == "text":
                return str(value)
            if self.type_ == "number":
                return float(value)
            if self.type_ == "integer":
                return int(value)
            if self.type_ == "date":
                return Moment.from_string(value)
            if self.type_ == "duration":
                return Timedelta.from_code(value)
        except ValueError as error:
            message = (
                f"Value `{value}` of key `{self.name}:` should be {self.type_}."
            )
            raise ChronicleArgumentError(
                message, token=value, label=f"expected {self.type_}"
            ) from error

        # Reference to an object, e.g. `@person`.
        if not value.startswith("@"):
            message = (
                f"Value `{value}` of key `{self.name}:` should be a reference "
                f"to {self.type_.removeprefix('@')} object, e.g. `@id`."
            )
            raise ChronicleArgumentError(
                message, token=value, label="expected `@id`"
            )
        object_ = objects.get_object(value)
        object_class: type = objects.prefix_to_class[
            self.type_.removeprefix("@")
        ]
        if not isinstance(object_, object_class):
            message = (
                f"Object `{value}` of key `{self.name}:` should be "
                f"{self.type_.removeprefix('@')}."
            )
            raise ChronicleArgumentError(
                message,
                token=value,
                label=f"expected {self.type_.removeprefix('@')}",
            )
        return object_


class Keys:
    """Declarations of user-defined keys."""

    def __init__(self) -> None:
        self.definitions: list[KeyDefinition] = []

    def get(self, name: str, class_: type) -> KeyDefinition | None:
        """Get declaration of the key applicable to the class."""
        for definition in self.definitions:
            if definition.name == name and definition.is_applicable(class_):
                return definition
        return None

    def get_names(self, class_: type) -> list[str]:
        """Get names of all keys applicable to the class."""
        return [x.name for x in self.definitions if x.is_applicable(class_)]

    def declare(
        self,
        tokens: list[str],
        type_classes: dict[str, type],
        object_classes: Collection[str],
    ) -> KeyDefinition:
        """Declare a key: `key <name> = <type> for <types>`.

        :param tokens: tokens of the declaration
        :param type_classes: event and object classes by their command words
        :param object_classes: command words of object classes, for reference
            types
        """
        message: str
        usage: str = "`key <name> = <type> for <event or object types>`"

        if (
            len(tokens) < 6  # noqa: PLR2004
            or tokens[0] != KEY_DECLARATION
            or tokens[2] != "="
            or tokens[4] != "for"
        ):
            message = f"Key declaration should look like {usage}."
            raise ChronicleValueError(message)

        name: str = tokens[1]
        type_: str = tokens[3]
        if not KEY_PATTERN.fullmatch(name):
            message = (
                f"Key `{name}` should contain only lowercase Latin letters, "
                "digits, and underscores."
            )
            raise ChronicleValueError(message)
        if name in RESERVED:
            message = f"Key `{name}:` is reserved."
            raise ChronicleValueError(message)
        if type_ not in TYPES and not (
            type_.startswith("@") and type_[1:] in object_classes
        ):
            message = (
                f"Unknown type `{type_}` of key `{name}`, should be one of "
                f"{', '.join(TYPES)}, or `@<object type>`."
            )
            raise ChronicleValueError(message)

        scope: list[str] = [
            x.strip() for x in " ".join(tokens[5:]).split(",") if x.strip()
        ]
        classes: tuple[type, ...] | None = None
        if scope != [ANY]:
            unknown: list[str] = [x for x in scope if x not in type_classes]
            if unknown or not scope:
                message = (
                    f"Unknown event or object types in declaration of key "
                    f"`{name}`: {', '.join(f'`{x}`' for x in unknown)}."
                )
                raise ChronicleValueError(message)
            classes = tuple(type_classes[x] for x in scope)

        definition: KeyDefinition = KeyDefinition(
            name, type_, classes, tuple(scope)
        )
        for other in self.definitions:
            if other.name == name and (
                other.classes is None
                or classes is None
                or any(issubclass(x, other.classes) for x in classes)
                or any(issubclass(x, classes) for x in other.classes)
            ):
                message = f"Key `{name}:` is already declared for these types."
                raise ChronicleValueError(message)

        for class_ in classes or set(type_classes.values()):
            if f"{name}:" in get_prefixes(class_):
                logger.warning(
                    "Declared key `%s:` shadows the built-in argument of "
                    "`%s`: the declaration is used.  Remove the declaration "
                    "to use the built-in argument.",
                    name,
                    class_.__name__,
                )

        self.definitions.append(definition)
        return definition


def get_prefixes(class_: type) -> set[str]:
    """Get prefixes of built-in arguments of an event or object class."""
    return {
        prefix
        for x in class_.arguments.arguments  # type: ignore[attr-defined]
        for prefix in x.get_prefixes()
    }


def extract_fields(
    tokens: list[str], class_: type, type_name: str, objects: Objects
) -> tuple[dict[str, Any], list[str]]:
    """Extract values of declared keys from arguments.

    Declared keys win over built-in arguments.  A `key:` token that is neither
    declared nor built-in is an error.

    :param tokens: arguments of the event or object
    :param class_: event or object class
    :param type_name: command word of the event or object, for messages
    :param objects: objects with key declarations
    :return: values of declared keys and the rest of the arguments
    """
    prefixes: set[str] = get_prefixes(class_)
    fields: dict[str, Any] = {}
    rest: list[str] = []
    message: str
    index: int = 0

    while index < len(tokens):
        token: str = tokens[index]
        if isinstance(token, Quoted):
            rest.append(token)
            index += 1
            continue

        name: str = token.removesuffix(":")
        definition: KeyDefinition | None = (
            objects.keys.get(name, class_) if is_key_token(token) else None
        )
        if definition:
            if index + 1 >= len(tokens):
                message = f"No value after `{token}`."
                raise ChronicleArgumentError(
                    message, token=token, label="expected value"
                )
            if name in fields:
                message = f"Key `{token}` is used twice."
                raise ChronicleArgumentError(
                    message, token=token, label="used twice"
                )
            fields[name] = definition.load(str(tokens[index + 1]), objects)
            index += 2
            continue

        if token in prefixes:
            # Built-in argument: keep the prefix and its value.
            rest.extend(tokens[index : index + 2])
            index += 2
            continue

        if is_key_token(token):
            candidates: list[str] = [
                *[x for x in prefixes if x.endswith(":")],
                *[f"{x}:" for x in objects.keys.get_names(class_)],
            ]
            message = f"Unknown key `{token}` for `{type_name}`"
            if close := difflib.get_close_matches(token, candidates, n=1):
                message += f", did you mean `{close[0]}`?"
            else:
                message += (
                    f".  New keys should be declared: "
                    f"`key {name} = <type> for {type_name}`."
                )
            raise ChronicleArgumentError(
                message, token=token, label="unknown key"
            )

        rest.append(token)
        index += 1

    return fields, rest
