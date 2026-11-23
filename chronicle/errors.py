"""Chronicle-specific errors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

    from chronicle.event.core import Event


@dataclass(frozen=True)
class SourceLocation:
    """Location of a record in a Chronicle file."""

    path: Path
    """Path to the file."""

    line_number: int
    """0-based number of the first source line of the record."""

    lines: list[str] = field(compare=False, repr=False)
    """All lines of the file (shared between records of the file)."""

    def __str__(self) -> str:
        return f"{self.path}:{self.line_number + 1}"

    def apply(self, error: ChronicleError) -> None:
        """Store the location in the error to show the source of the record."""
        from chronicle.tokens import is_continued

        end: int = self.line_number
        while end < len(self.lines) - 1 and is_continued(self.lines[end]):
            end += 1
        error.path = self.path
        error.line_number = self.line_number
        error.source = self.lines[self.line_number : end + 1]


class ChronicleError(Exception):
    """Chronicle error that should be handled.

    The error may point to the offending part of the source: `token` is the
    text that caused the error (e.g. an unknown prefix), and `label` is a short
    note shown under it.  The location (`path`, `line_number`, `source`) is
    added by the code that reads the file.
    """

    def __init__(
        self,
        message: str,
        *,
        token: str | None = None,
        label: str | None = None,
        help_: str | None = None,
        note: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message: str = message
        self.token: str | None = token
        self.label: str | None = label

        self.help: str | None = help_
        """Hint on how to fix the error, e.g. a close correct word."""

        self.note: str | None = note
        """Additional context, e.g. where the previous declaration is."""

        self.path: Path | None = None
        """Path to the file with the error."""

        self.line_number: int | None = None
        """0-based number of the first source line of the record."""

        self.source: list[str] | None = None
        """Source lines of the record (several if continued with `\\`)."""


class ChronicleSummaryError(ChronicleError):
    """There is no enough data in the timeline to create a summary."""

    def __init__(self, message: str, event: Event | None = None) -> None:
        super().__init__(message)
        self.event = event


class ChronicleArgumentError(ChronicleError):
    """Exception raised for argument errors."""


class ChronicleAmbiguousArgumentError(ChronicleArgumentError):
    """Exception raised for ambiguous argument."""


class ChronicleObjectNotFoundError(ChronicleError):
    """Exception raised for object not found."""

    def __init__(self, object_id: str) -> None:
        super().__init__(
            f"Object `@{object_id}` is not found.",
            token=f"@{object_id}",
            label="unknown object",
        )
        self.object_id = object_id


class ChronicleObjectTypeError(ChronicleError):
    """Exception raised for object with wrong type."""

    def __init__(
        self, object_id: str, actual_type: type, expected_type: type
    ) -> None:
        super().__init__(
            f"Object with id `{object_id}` is of type `{actual_type.__name__}`,"
            f" expected `{expected_type.__name__}`",
            token=f"@{object_id}",
            label=f"expected `{expected_type.__name__}`",
        )
        self.object_id = object_id
        self.actual_type = actual_type
        self.expected_type = expected_type


class ChronicleModelError(ChronicleError):
    """Internal error in Chronicle model."""


class ChronicleValueError(ChronicleError):
    """Exception raised for value errors."""

    def __init__(
        self,
        message: str,
        element: Any | None = None,
        *,
        token: str | None = None,
        label: str | None = None,
    ) -> None:
        super().__init__(message, token=token, label=label)
        self.element = element


class ChronicleUnknownTypeError(ChronicleValueError):
    """Exception raised for unknown type."""

    def __init__(
        self, message: str, type_: str, help_: str | None = None
    ) -> None:
        super().__init__(message, token=type_, label="unknown type")
        self.help = help_
        self.type_: str = type_


class ChronicleParseError(ChronicleValueError):
    """Exception raised for parse errors."""
