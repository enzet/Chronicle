"""Tests for planned events and today's tasks."""

from datetime import date

from chronicle.timeline import CommandParser
from chronicle.view.dashboard import today_tasks

COMMANDS: list[str] = [
    "place @bistro = Bistro",
    "2026-10-28",
    "[ ] clean face !every_day",
    ">>> 18:20/19:00 walk",
    ">>> 19:00/22:00 speak .fr at @bistro",
    ">>> some rough note",
]


def test_scheduled_events_are_not_in_events() -> None:
    """Events planned with `>>>` are kept apart from what happened."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(COMMANDS)
    assert len(parser.timeline.events) == 1
    assert len(parser.timeline.tasks) == 2  # noqa: PLR2004
    assert all(event.is_planned for event in parser.timeline.tasks)


def test_today_tasks_include_scheduled_events() -> None:
    """Today's tasks contain both `[ ]` tasks and `>>>` events."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(COMMANDS)
    tasks = today_tasks(parser.timeline, date(2026, 10, 28))
    assert [(task.time, task.to_text()) for task in tasks] == [
        ("18:20–19:00", "walk"),
        ("19:00–22:00", "speak French at Bistro"),
        ("", "clean face"),
    ]


def test_events_by_day_include_planned() -> None:
    """Planned events are counted only when asked to."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(COMMANDS)
    timeline = parser.timeline
    assert not any(events for _, events, _ in timeline.get_events_by_day())
    planned = {
        event.to_string()
        for _, events, _ in timeline.get_events_by_day(include_planned=True)
        for event in events
    }
    assert len(planned) == 3  # noqa: PLR2004


def test_today_tasks_include_done_tasks() -> None:
    """Tasks done with `[x]` go last, other happened events are skipped."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(
        [*COMMANDS, "[x] clean teeth", "[-] clean shoes", "10:00/11:00 walk"]
    )
    tasks = today_tasks(parser.timeline, date(2026, 10, 28))
    assert [(task.to_text(), task.is_done) for task in tasks][-2:] == [
        ("clean face", False),
        ("clean teeth", True),
    ]
