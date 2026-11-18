"""Test only creating and using arguments.

Arguments from existing events and objects should be tested in other test files.
"""

import re

import pytest

from chronicle.argument import Argument, Arguments
from chronicle.errors import ChronicleArgumentError
from chronicle.objects.core import Objects
from chronicle.tokens import tokenize
from chronicle.value import Language

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def test_main_argument() -> None:
    """Test main argument."""

    parser: Arguments = Arguments(["do"], "do").add(Argument("argument"))
    assert parser.parse(["work"], Objects()) == {"argument": "work"}


def test_argument_with_pattern() -> None:
    """Test argument with pattern and default extractor."""

    parser: Arguments = (
        Arguments(["do"], "do")
        .add(Argument("activity"))
        .add(
            Argument(
                "language",
                patterns=[re.compile("_(..)")],
                extractors=[lambda groups: Language(groups(1))],
            )
        )
    )
    assert parser.parse(["work", "_en"], Objects()) == {
        "activity": "work",
        "language": Language("en"),
    }


def test_argument_with_pattern_and_extractor() -> None:
    """Test argument with pattern and custom extractor."""

    parser: Arguments = (
        Arguments(["do"], "do")
        .add(Argument("activity"))
        .add(
            Argument(
                "language",
                patterns=[re.compile("_(..)")],
                extractors=[lambda groups: Language(groups(1))],
            )
        )
    )
    assert parser.parse(["work", "_en"], Objects()) == {
        "activity": "work",
        "language": Language("en"),
    }


def get_parser() -> Arguments:
    """Get parser with main, pattern, and prefixed arguments."""
    return (
        Arguments(["eat"], "eat")
        .add(Argument("dish"))
        .add(
            Argument(
                "mass",
                patterns=[re.compile(r"(\d+)g")],
                extractors=[lambda groups: int(groups(1))],
            )
        )
        .add(Argument("place", prefix="at"))
    )


def test_quoted_main_argument() -> None:
    """Test that quoted main argument is not matched by patterns."""
    tokens, _ = tokenize('"250g of pasta" 250g at home')
    assert get_parser().parse(tokens, Objects()) == {
        "dish": "250g of pasta",
        "mass": 250,
        "place": "home",
    }


def test_quoted_prefix_word() -> None:
    """Test that quoted prefix word is a value."""
    tokens, _ = tokenize('"at" at "home office"')
    assert get_parser().parse(tokens, Objects()) == {
        "dish": "at",
        "place": "home office",
    }


def test_unquoted_value_with_spaces() -> None:
    """Test that unquoted value with spaces is an error."""
    tokens, _ = tokenize("pasta with cheese 250g")
    with pytest.raises(ChronicleArgumentError):
        get_parser().parse(tokens, Objects())


def test_prefix_without_value() -> None:
    """Test that prefix without value is an error."""
    with pytest.raises(ChronicleArgumentError):
        get_parser().parse(["pasta", "at"], Objects())


class Meal:
    """Meal with dish and place."""

    def __init__(self, dish: str, mass: int | None, place: str | None) -> None:
        self.dish: str = dish
        self.mass: int | None = mass
        self.place: str | None = place


@pytest.mark.parametrize(
    ("meal", "command"),
    [
        (Meal("pasta", 250, None), "pasta 250g"),
        (Meal("250g of pasta", 250, None), '"250g of pasta" 250g'),
        (Meal("250g", None, None), '"250g"'),
        (Meal("at", None, "home office"), '"at" at "home office"'),
        (Meal('The "Best" pasta', None, None), r'"The \"Best\" pasta"'),
    ],
)
def test_quoting_in_command(meal: Meal, command: str) -> None:
    """Test that values are quoted only if needed and are read back."""
    parser: Arguments = get_parser()
    parser.arguments[1].command_printer = lambda x: f"{x}g"
    assert parser.to_object_command(meal) == command
    tokens, _ = tokenize(command)
    parsed: dict = parser.parse(tokens, Objects())
    assert parsed.get("dish") == meal.dish
    assert parsed.get("mass") == meal.mass
    assert parsed.get("place") == meal.place
