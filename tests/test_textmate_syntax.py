"""Tests for TextMate grammar generation."""

import re
from typing import Any

import pytest

from chronicle.textmate import (
    EVENT_LINE_START,
    RECORD_END,
    get_textmate_grammar,
    python_pattern_to_textmate,
)
from chronicle.timeline import Timeline

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


@pytest.fixture(scope="module")
def grammar() -> dict[str, Any]:
    """Grammar for all known events and objects."""
    timeline: Timeline = Timeline()
    return get_textmate_grammar(
        timeline.prefix_to_class, timeline.objects.prefix_to_class
    )


def _find_rule(grammar: dict[str, Any], line: str) -> dict[str, Any]:
    """Find a top-level `begin` rule that starts on the line."""
    for pattern in grammar["patterns"]:
        rule: dict[str, Any] = grammar["repository"].get(
            pattern.get("include", "").removeprefix("#"), pattern
        )
        if "begin" in rule and re.match(rule["begin"], line):
            return rule
    message: str = f"No rule for `{line}`."
    raise AssertionError(message)


def _scopes(rule: dict[str, Any], token: str) -> list[str]:
    """Get scope names of argument patterns that match the whole token."""
    return [
        x["name"]
        for x in rule["patterns"]
        if "match" in x and "name" in x and re.fullmatch(x["match"], token)
    ]


def test_named_groups_stripped() -> None:
    """Python named groups are converted to plain groups."""
    assert (
        python_pattern_to_textmate(r"osm:(?P<type>[a-z]+)/(?P<id>\d+)")
        == r"osm:([a-z]+)/(\d+)"
    )


def test_anchors_stripped() -> None:
    """Line anchors are removed: patterns are matched inside a line."""
    assert python_pattern_to_textmate("^(S|M|L)$") == "(S|M|L)"


def test_no_python_syntax(grammar: dict[str, Any]) -> None:
    """Grammar does not contain Python-only regular expression syntax."""
    assert "?P<" not in str(grammar)


def test_scope_name(grammar: dict[str, Any]) -> None:
    """Grammar scope name matches the one in the VS Code extension."""
    assert grammar["scopeName"] == "source.chronicle"


def test_event_line(grammar: dict[str, Any]) -> None:
    """Event type is recognized after task marker and time."""
    matcher = re.match(EVENT_LINE_START + "(run)", "[x] <!> 09:00/09:30 run")
    assert matcher
    assert matcher.groups() == (None, "[x]", "<!>", "09:00/09:30", "run")
    rule: dict[str, Any] = _find_rule(grammar, "09:00/09:30 run 5km")
    assert "keyword.other.event" in rule["beginCaptures"]["5"]["name"]


def test_event_arguments(grammar: dict[str, Any]) -> None:
    """Event argument patterns are highlighted as values."""
    rule: dict[str, Any] = _find_rule(grammar, "run 5km 28:30")
    assert _scopes(rule, "5km") == ["constant.other.value.chronicle"]
    assert _scopes(rule, "28:30") == ["constant.other.value.chronicle"]


def test_event_prefix(grammar: dict[str, Any]) -> None:
    """Prefix words and their values are highlighted."""
    rule: dict[str, Any] = _find_rule(grammar, 'watch "Dune" using @netflix')
    prefix_rule: dict[str, Any] = next(
        x for x in rule["patterns"] if "captures" in x
    )
    matcher = re.search(prefix_rule["match"], 'watch "Dune" using @netflix')
    assert matcher
    assert matcher.groups() == ("using", "@netflix")


def test_object_declaration(grammar: dict[str, Any]) -> None:
    """Object declaration is recognized."""
    rule: dict[str, Any] = _find_rule(grammar, 'book @dune = "Dune" .en')
    assert rule["beginCaptures"]["1"]["name"].startswith("storage.type")
    assert _scopes(rule, ".en") == ["constant.other.value.chronicle"]


def test_unknown_event(grammar: dict[str, Any]) -> None:
    """Time is still highlighted for unknown event types."""
    line: str = "15:05 unknown_event 10x2"
    rule: dict[str, Any] = _find_rule(grammar, line)
    matcher = re.match(rule["begin"], line)
    assert matcher
    assert matcher.lastindex == 4  # noqa: PLR2004
    assert matcher.group(4) == "15:05"


@pytest.mark.parametrize(
    ("line", "is_end"),
    [
        ("eat banana", True),
        ("eat banana   ", True),
        ('eat "banana"', True),
        ("eat banana \\", False),
        ("eat banana \\   ", False),
        ("eat banana\\", False),
    ],
)
def test_record_end(line: str, *, is_end: bool) -> None:
    r"""Record ends at the end of line not continued with `\`."""
    assert (re.search(RECORD_END, line) is not None) is is_end
