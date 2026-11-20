"""Tests for Vim syntax generation."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from chronicle.event.art import ListenPodcastEvent
from chronicle.event.common import CleanEvent
from chronicle.event.sport import RunEvent
from chronicle.objects.core import Book, Mountain, Place, Project, Thing
from chronicle.timeline import Timeline
from chronicle.vim import get_vim_syntax, python_pattern_to_vim

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

HEADER_PATH: Path = (
    Path(__file__).parent.parent / "syntax" / "chronicle_header.vim"
)


def _full_syntax() -> str:
    """Get the whole syntax file for all known events and objects."""
    timeline: Timeline = Timeline()
    return get_vim_syntax(
        HEADER_PATH.read_text(),
        timeline.prefix_to_class.values(),
        timeline.objects.prefix_to_class.values(),
    )


# Pattern conversion.


def test_pattern_named_groups_stripped() -> None:
    """All named groups are stripped, literal parts between them survive."""
    pattern: str = python_pattern_to_vim(
        r"osm:(?P<type>[a-z]+)/(?P<id>\d+)/(?P<version>\d+)"
    )
    assert pattern == r"osm:%([a-z]+)\/%(\d+)\/%(\d+)"


def test_pattern_groups_non_capturing() -> None:
    """Groups are non-capturing: Vim allows only 9 capturing groups."""
    assert python_pattern_to_vim(r"(\d+(?:\.\d+)?)kg") == r"%(\d+%(\.\d+)?)kg"


def test_pattern_special_characters_escaped() -> None:
    """Characters special in very magic mode are escaped."""
    assert python_pattern_to_vim(r"(@[a-z]+)%") == r"%(\@[a-z]+)\%"


def test_pattern_anchors_stripped() -> None:
    """Line anchors are removed: patterns are matched inside a line."""
    assert python_pattern_to_vim("^(S|M|L)$") == "%(S|M|L)"


# Events.


def test_event_region() -> None:
    """Event region starts with the event type as a whole word."""
    syntax: str = RunEvent.get_vim_syntax()
    assert "highlight link RunArguments chronicleEventValue" in syntax
    assert r"syntax region RunLine matchgroup=TypeFormat start=/\v<run>/" in (
        syntax
    )
    assert r"end=/\v%(\\\s*)@<!$/" in syntax


def test_event_region_all_prefixes() -> None:
    """Region starts with any prefix of the class, not the class name."""
    assert r"start=/\v<podcast>/" in ListenPodcastEvent.get_vim_syntax()
    assert r"start=/\v<%(clean|wash)>/" in CleanEvent.get_vim_syntax()


def test_event_pattern() -> None:
    """Argument patterns are whole tokens in very magic mode."""
    syntax: str = RunEvent.get_vim_syntax()
    assert "?P<" not in syntax
    assert re.search(r"syntax match RunArguments /\\v%\(\\S\)@<!.*km", syntax)


def test_event_contains_strings() -> None:
    """Event lines contain quoted strings, so that their content is literal."""
    assert "chronicleString" in RunEvent.get_vim_syntax()


# Objects.


def test_object_region() -> None:
    """Object region starts with a declaration: `book @id =`."""
    syntax: str = Book.get_vim_syntax()
    assert "highlight link BookObjectArguments chronicleEventValue" in syntax
    assert r"start=/\v^\s*\zsbook\ze\s+\@?\w+\s+\=" in syntax


def test_object_pattern() -> None:
    """Object argument patterns are generated."""
    assert "syntax match MountainObjectArguments" in Mountain.get_vim_syntax()
    assert "?P<" not in Project.get_vim_syntax()
    assert r"%(Q\d+)" in Place.get_vim_syntax()
    assert "osm:)" in Place.get_vim_syntax()


def test_object_prefix() -> None:
    """Prefix words are followed by prefix values."""
    syntax: str = Thing.get_vim_syntax()
    assert "highlight link ThingObjectPrefix Prefix" in syntax
    assert "highlight link ThingObjectPrefixValue chronicleEventValue" in syntax
    assert "syntax match ThingObjectPrefixValue" in syntax
    assert "nextgroup=ThingObjectPrefixValue" in syntax


def test_object_no_prefix() -> None:
    """No prefix groups if there are no prefix arguments."""
    assert "BookObjectPrefix" not in Book.get_vim_syntax()


# Whole file.


def test_no_duplicate_regions() -> None:
    """Each region is defined once, events and objects do not share groups."""
    regions: list[str] = re.findall(
        r"^syntax region (\w+)", _full_syntax(), re.MULTILINE
    )
    assert len(regions) == len(set(regions))


def test_current_syntax_set() -> None:
    """The file sets `b:current_syntax`."""
    assert _full_syntax().endswith('let b:current_syntax = "chronicle"\n')


@pytest.mark.skipif(shutil.which("vim") is None, reason="Vim is not installed")
def test_vim_loads_syntax(tmp_path: Path) -> None:
    """Vim loads the syntax file without errors."""
    syntax_path: Path = tmp_path / "chronicle.vim"
    syntax_path.write_text(_full_syntax())
    result_path: Path = tmp_path / "result.txt"
    command: str = (
        f"try | source {syntax_path}"
        f" | call writefile(['OK'], '{result_path}')"
        f" | catch | call writefile([v:exception], '{result_path}')"
        " | endtry"
    )
    subprocess.run(
        [
            *("vim", "-N", "-u", "NONE", "-i", "NONE", "-es"),
            *("-c", "syntax on", "-c", command, "-c", "qa!"),
        ],
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=60,
    )
    assert result_path.read_text().strip() == "OK"
