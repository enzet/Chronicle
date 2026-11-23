"""Tests for collecting Chronicle records from arbitrary text files."""

from datetime import date
from pathlib import Path

from chronicle.collect import collect, find_records, insert_records
from chronicle.timeline import CommandParser, Timeline

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

TARGET: str = (
    "2026-01-01\n"
    "\n"
    "    10:00/11:00 walk 2km\n"
    "[x]             clean teeth\n"
    "[ ]             clean face\n"
    "\n"
    "2026-01-03\n"
    "\n"
    "[ ]             cut nails\n"
)


def get_timeline() -> Timeline:
    """Get timeline with one declared object."""
    timeline: Timeline = Timeline()
    CommandParser(timeline).parse_command("dish @soup = Soup")
    return timeline


OBJECTS: str = (
    "-- Things.\n"
    "\n"
    "thing @cup = Cup\n"
    "\n"
    "-- New objects\n"
    "\n"
    "thing @pen = Pen\n"
    "\n"
    "-- ======= Retired. =======\n"
    "\n"
    "thing @old_pen = Pen\n"
)


def run(
    tmp_path: Path, input_text: str, target_text: str = TARGET
) -> tuple[str, str]:
    """Collect records from the input text into the target file.

    :return: new texts of the input file and the target file
    """
    inbox, target, _ = run_with_objects(tmp_path, input_text, target_text)
    return inbox, target


def run_with_objects(
    tmp_path: Path,
    input_text: str,
    target_text: str = TARGET,
    objects_text: str | None = None,
) -> tuple[str, str, str | None]:
    """Collect records from the input text into the target file and the file
    of objects, if its text is given.

    :return: new texts of the input file, the target file, and the file of
        objects
    """
    input_path: Path = tmp_path / "inbox.txt"
    target_path: Path = tmp_path / "2026.chr"
    objects_path: Path = tmp_path / "objects.chr"
    input_path.write_bytes(input_text.encode())
    target_path.write_bytes(target_text.encode())
    if objects_text is not None:
        objects_path.write_bytes(objects_text.encode())
    collect(
        input_path,
        get_timeline(),
        {2026: target_path},
        tmp_path / "backup",
        objects=objects_path if objects_text is not None else None,
    )
    return (
        input_path.read_bytes().decode(),
        target_path.read_bytes().decode(),
        objects_path.read_bytes().decode()
        if objects_text is not None
        else None,
    )


def test_records_are_moved(tmp_path: Path) -> None:
    """Records are moved before planned tasks, other text is kept."""
    inbox, target = run(
        tmp_path,
        "Buy milk!\n\n2026-01-01\n12:00/13:00 run 5km\neat @soup\n\nBye.\n",
    )
    assert inbox == "Buy milk!\n\nBye.\n"
    assert target == TARGET.replace(
        "[ ]             clean face\n",
        "    12:00/13:00 run 5km\n"
        "                eat @soup\n"
        "[ ]             clean face\n",
    )


def test_new_date_section(tmp_path: Path) -> None:
    """New date section is created between existing dates."""
    _, target = run(tmp_path, "2026-01-02\n[x] 9:30 eat @soup\n")
    assert target == TARGET.replace(
        "2026-01-03\n",
        "2026-01-02\n\n[x]        9:30 eat @soup\n\n2026-01-03\n",
    )


def test_new_date_at_the_end(tmp_path: Path) -> None:
    """New date section is added at the end of the file."""
    _, target = run(tmp_path, "2026-02-01\neat @soup\n")
    assert target == TARGET + "\n2026-02-01\n\n                eat @soup\n"


def test_undated_records_are_kept(tmp_path: Path) -> None:
    """Records without a date are not moved."""
    text: str = "eat @soup\nrun 5km\n"
    inbox, target = run(tmp_path, text)
    assert inbox == text
    assert target == TARGET


def test_invalid_records_are_kept(tmp_path: Path) -> None:
    """Records with unknown objects, typos, and comments stay in place, and
    so does their date line.
    """
    inbox, _ = run(
        tmp_path,
        "2026-01-01\neat @unknown\nrun 5km\nrnu 5km\n-- Note.\n",
    )
    assert inbox == "2026-01-01\neat @unknown\nrnu 5km\n-- Note.\n"


def test_object_declaration_is_moved_to_objects(tmp_path: Path) -> None:
    """Object declaration is moved to the end of the `-- New objects` section,
    events using it are moved to the year file.
    """
    inbox, target, objects = run_with_objects(
        tmp_path,
        "2026-01-03\n    dish @stew = Stew \\\n        500kcal\n"
        "eat @stew x0.5\n",
        objects_text=OBJECTS,
    )
    assert inbox == ""
    assert objects == OBJECTS.replace(
        "thing @pen = Pen\n",
        "thing @pen = Pen\ndish @stew = Stew \\\n    500kcal\n",
    )
    assert "dish" not in target
    assert target.endswith(
        "                eat @stew x0.5\n[ ]             cut nails\n"
    )


def test_undated_object_declaration(tmp_path: Path) -> None:
    """Object declaration does not need a date, it is added to the end of the
    file without the `-- New objects` section.
    """
    inbox, _, objects = run_with_objects(
        tmp_path,
        "Ideas.\ndish @stew = Stew\neat @stew\n",
        objects_text="thing @cup = Cup\n\n",
    )
    assert inbox == "Ideas.\neat @stew\n"
    assert objects == "thing @cup = Cup\ndish @stew = Stew\n\n"


def test_object_declaration_without_objects_file(tmp_path: Path) -> None:
    """Without the file of objects, declarations are moved with events."""
    inbox, target = run(
        tmp_path,
        "2026-01-03\ndish @stew = Stew 500kcal\neat @stew x0.5\n",
    )
    assert inbox == ""
    assert "                dish @stew = Stew 500kcal\n" in target
    assert target.endswith(
        "                eat @stew x0.5\n[ ]             cut nails\n"
    )


def test_multiline_record(tmp_path: Path) -> None:
    """Continued record is moved as a whole and indented."""
    inbox, target = run(
        tmp_path,
        "2026-01-03\neat @soup \\\n  liquid: 300\n",
    )
    assert inbox == ""
    assert (
        "                eat @soup \\\n                    liquid: 300\n"
    ) in target


def test_line_endings_are_kept(tmp_path: Path) -> None:
    """Line endings of both files are preserved."""
    inbox, target = run(
        tmp_path,
        "note\r\n\r\n2026-01-01\neat @soup\r\n",
        TARGET.replace("\n", "\r\n"),
    )
    assert inbox == "note\r\n"
    assert "                eat @soup\r\n" in target
    assert "\n" not in target.replace("\r\n", "")


def test_backup(tmp_path: Path) -> None:
    """Input and target files are backed up before changing."""
    run(tmp_path, "2026-01-01\neat @soup\n")
    backups: list[str] = sorted(x.name for x in (tmp_path / "backup").iterdir())
    assert len(backups) == 2  # noqa: PLR2004
    assert backups[0].startswith("2026_")
    assert backups[1].startswith("inbox_")


def test_unaligned_file_is_not_aligned() -> None:
    """Records are inserted as written if the file does not use columns."""
    timeline: Timeline = get_timeline()
    text: str = "2026-01-01\neat @soup\n"
    records = find_records(text, timeline).records
    assert insert_records(
        "2026-01-01\n10:00 walk\n", records, {"eat", "walk"}
    ) == ("2026-01-01\n10:00 walk\neat @soup\n")


def test_initial_date() -> None:
    """Initial date is used for records before the first date line."""
    result = find_records("eat @soup\n", get_timeline(), date(2026, 1, 1))
    assert [x.date for x in result.records] == [date(2026, 1, 1)]


def test_alias(tmp_path: Path) -> None:
    """Record with an alias from loaded files is moved as written."""
    timeline: Timeline = get_timeline()
    CommandParser(timeline).parse_command("alias soup = eat @soup")
    input_path: Path = tmp_path / "inbox.txt"
    target_path: Path = tmp_path / "2026.chr"
    input_path.write_text("2026-01-01\n:soup x2\n")
    target_path.write_text(TARGET)
    collect(input_path, timeline, {2026: target_path}, tmp_path / "backup")
    assert input_path.read_text() == ""
    assert "                :soup x2\n[ ]             clean face\n" in (
        target_path.read_text()
    )
