"""Tests for detection of duplicate events."""

from pathlib import Path

from chronicle.duplicates import (
    DuplicateDetector,
    check_simultaneous,
    find_simultaneous,
)
from chronicle.event.core import Event
from chronicle.timeline import Timeline, load_file

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def load(tmp_path: Path, text: str) -> list[Event]:
    """Load events from Chronicle text."""
    path: Path = tmp_path / "data.chr"
    path.write_text(text, encoding="utf-8")
    timeline: Timeline = Timeline()
    load_file(timeline, path)
    return timeline.events


def test_same_type_same_time(tmp_path: Path) -> None:
    """Two events of the same type at the same precise time are found."""
    events: list[Event] = load(
        tmp_path, "2026-11-23\n\n16:24 run 3km\n16:24 run 4km\n"
    )
    assert find_simultaneous(events) == [(events[0], events[1])]


def test_different_types(tmp_path: Path) -> None:
    """Events of different types at the same time are allowed."""
    events: list[Event] = load(
        tmp_path, "2026-11-23\n\n16:24 run 3km\n16:24 walk 3km\n"
    )
    assert not find_simultaneous(events)


def test_different_minutes(tmp_path: Path) -> None:
    """Events of the same type at different minutes are allowed."""
    events: list[Event] = load(
        tmp_path, "2026-11-23\n\n16:24 run 3km\n16:25 run 3km\n"
    )
    assert not find_simultaneous(events)


def test_without_time(tmp_path: Path) -> None:
    """Events without explicit time are not compared."""
    events: list[Event] = load(tmp_path, "2026-11-23\n\nrun 3km\nrun 3km\n")
    assert not find_simultaneous(events)


def test_planned(tmp_path: Path) -> None:
    """Planned events are not compared."""
    events: list[Event] = load(
        tmp_path, "2026-11-23\n\n[ ] 16:24 run 3km\n16:24 run 3km\n"
    )
    assert not find_simultaneous(events)


def test_warning_location(tmp_path: Path) -> None:
    """Warning points to the duplicate and notes the first event."""
    events: list[Event] = load(
        tmp_path, "2026-11-23\n\n16:24 run 3km\n16:24 run 4km\n"
    )
    (warning,) = check_simultaneous(events)
    assert warning.path == tmp_path / "data.chr"
    assert warning.line_number == 3  # noqa: PLR2004
    assert warning.source == ["16:24 run 4km"]
    assert warning.note == f"first recorded at {tmp_path / 'data.chr'}:3"


def test_detector(tmp_path: Path) -> None:
    """Imported event with the same type and precise start is a duplicate."""
    existing: list[Event] = load(
        tmp_path, "2026-11-23\n\n16:24 run 3km\nrun 5km\n"
    )
    imported: list[Event] = load(
        tmp_path, "2026-11-23\n\n16:24 run 4km\n16:24 walk 4km\nrun 5km\n"
    )
    detector: DuplicateDetector = DuplicateDetector(existing)
    assert [detector.is_duplicate(event) for event in imported] == [
        True,
        False,
        False,
    ]


def test_different_main_argument(tmp_path: Path) -> None:
    """Events with different main arguments at the same time are allowed."""
    events: list[Event] = load(
        tmp_path,
        '2026-11-23\n\n16:00 do "install Wine"\n16:00 do "install winetricks"\n'
        "11:00 clean body\n11:00 clean head\n",
    )
    assert not find_simultaneous(events)


def test_same_main_argument(tmp_path: Path) -> None:
    """Events with the same main argument at the same time are duplicates."""
    events: list[Event] = load(
        tmp_path,
        '2026-11-23\n\n16:00 do "install Wine"\n16:00 do "install Wine"\n',
    )
    assert find_simultaneous(events) == [(events[0], events[1])]


def test_watch_episodes(tmp_path: Path) -> None:
    """Different episodes watched in one session are allowed."""
    events: list[Event] = load(
        tmp_path,
        "video @show = Show\n2026-11-23\n\n20:00 watch @show s1 e3\n"
        "20:00 watch @show s1 e4\n"
        "20:00 watch @show s2 e4\n21:00 watch @show s1 e5\n"
        "21:00 watch @show s1 e5\n",
    )
    assert find_simultaneous(events) == [(events[3], events[4])]


def test_listen_parts(tmp_path: Path) -> None:
    """Different parts or episodes listened in one session are allowed."""
    events: list[Event] = load(
        tmp_path,
        "audio @book = Book\n2026-11-23\n\n"
        "20:00 listen @book part: 39\n20:00 listen @book part: 40\n"
        "21:00 listen @book e3\n21:00 listen @book e4\n"
        "22:00 listen @book part: 41\n22:00 listen @book part: 41\n",
    )
    assert find_simultaneous(events) == [(events[4], events[5])]


def test_buy_not_checked(tmp_path: Path) -> None:
    """The same item may be bought several times at the same time."""
    events: list[Event] = load(
        tmp_path, '2026-11-23\n\n21:17 buy "cheese"\n21:17 buy "cheese"\n'
    )
    assert not find_simultaneous(events)
