r"""Collecting Chronicle records from arbitrary text files.

Chronicle records may be written anywhere: in a phone note, in a synced text
file, in an email draft.  Collecting finds records in such a file, moves them
into the main Chronicle files, and removes them from the input file.  Other
text of the input file is kept as is.

An event is collected only if it is dated: it follows a date line like
`2026-11-23`, or the initial date is given explicitly.  Only events and object
declarations that are successfully parsed are collected.  Comments, `key` and
`alias` declarations, and lines that cannot be parsed stay in the input file.
Aliases declared in the loaded files may be used: records with them are moved
as written.

Records are inserted into the file of the corresponding year, into the section
of their date, after the last record that is not a planned task (`[ ]`).  If
there is no such date in the file, a new date section is created.  Text of a
record is kept as is, only the beginning of the first line (task marker and
time) is aligned to the columns of the file, if the file uses them.

Object declarations are moved to the file of objects (`objects.chr`), to the
end of the `-- New objects` section, or to the end of the file if there is no
such section.
"""

from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING

from chronicle.errors import ChronicleError
from chronicle.timeline import DATE_PATTERN, CommandParser, Timeline
from chronicle.tokens import is_continued, join_lines, tokenize

if TYPE_CHECKING:
    from pathlib import Path

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)

BOM: str = "\ufeff"

NOT_COLLECTED_COMMANDS: set[str] = {"key", "alias"}
"""Declarations that are not moved: they belong to declaration files."""

PLANNED_MARKERS: tuple[str, ...] = ("[ ]", ">>>")
"""Line starts of records that have not happened yet."""

TASK_MARKERS: tuple[str, ...] = ("[x]", "[ ]", "[-]", "[/]")

COLUMN: int = 16
"""Column of the event type in aligned files: `[x] 10:00/11:00 walk`."""

CONTINUATION_INDENT: int = 4
"""Indentation of continuation lines relative to the event type."""

ALIGNABLE: re.Pattern = re.compile(
    r"\s*(?:(?P<task>\[[ x/-]\])\s+)?"
    r"(?:(?P<start>\d?\d:\d\d)?(?P<slash>/)?(?P<end>\d?\d:\d\d)?\s+)?"
    r"(?P<rest>\S.*)$"
)
"""Line start that may be aligned: task marker, time, and the event type."""

NEW_OBJECTS: re.Pattern = re.compile(r"--\s*new objects\.?", re.IGNORECASE)
"""Comment that starts the section for new object declarations."""

SECTION_BANNER: str = "-- ="
"""Start of a comment that starts a big section, e.g. `-- ===== Retired.`"""

PREFIX: re.Pattern = re.compile(
    r"\s*(?:(?:\[[ x/-]\]|>>>|<!>|<\.>"
    r"|\d[\d:T.-]*(?:/[\d:T.-]*)?|/\d[\d:T.-]*)\s+)*"
)
"""Task markers and time before the event type."""


@dataclass
class Record:
    """Chronicle record found in the input file."""

    start: int
    """Index of the first line of the record in the input file."""

    lines: list[str]
    """Lines of the record without line breaks."""

    date: date | None
    """Date of the record, `None` for undated object declarations."""

    is_object: bool = False
    """Whether the record is an object declaration."""


@dataclass
class CollectResult:
    """Records found in the input file and lines to remove from it."""

    records: list[Record] = field(default_factory=list)
    date_lines: dict[int, date] = field(default_factory=dict)
    """Indices of date lines of the input file and their dates."""

    rejected: list[tuple[int, str]] = field(default_factory=list)
    """Line numbers (1-based) and errors of records that look like events, but
    cannot be parsed."""

    undated: int = 0
    """Number of parsable lines skipped because no date was set."""


def _split_line_break(line: str) -> tuple[str, str]:
    r"""Split line into text and line break (`\n`, `\r\n`, or nothing)."""
    text: str = line.rstrip("\r\n")
    return text, line[len(text) :]


def _group(lines: list[str]) -> list[tuple[int, list[str]]]:
    r"""Group lines continued with `\` into records.

    :param lines: lines without line breaks
    :return: index of the first line and lines of each group
    """
    groups: list[tuple[int, list[str]]] = []
    index: int = 0
    while index < len(lines):
        group: list[str] = [lines[index]]
        while (
            is_continued(group[-1])
            and index + len(group) < len(lines)
            and lines[index + len(group)].strip()
        ):
            group.append(lines[index + len(group)])
        groups.append((index, group))
        index += len(group)
    return groups


def _parse_date_line(text: str) -> date | None:
    """Get date if the line is a date line, e.g. `2026-11-23` or `2026-11-23
    Mo`, optionally with a comment.
    """
    try:
        tokens, _ = tokenize(text.strip())
    except ChronicleError:
        return None
    if not tokens:
        return None
    joined: str = " ".join(tokens)
    if (matcher := DATE_PATTERN.fullmatch(joined)) is None:
        return None
    return datetime.strptime(matcher.group(1), "%Y-%m-%d").date()


def _first_keyword(tokens: list[str]) -> str | None:
    """Get the event or object type of the record: the first token after task
    markers and time.
    """
    for token in tokens:
        if token in {"[", "]", "<!>", "<.>", "<*>", ">>>", *TASK_MARKERS}:
            continue
        if token[0].isdigit() or token.startswith("/"):
            continue
        return token
    return None


def find_records(
    text: str, timeline: Timeline, initial_date: date | None = None
) -> CollectResult:
    """Find Chronicle records in the text.

    Records are parsed into the timeline: objects declared in the text may be
    used by the following records.

    :param text: content of the input file
    :param timeline: timeline with all known objects and keys
    :param initial_date: date of records before the first date line
    """
    result: CollectResult = CollectResult()
    parser: CommandParser = CommandParser(timeline)
    if initial_date:
        parser.context.current_date = datetime.combine(
            initial_date, datetime.min.time()
        )
    lines: list[str] = [_split_line_break(x)[0] for x in text.splitlines()]
    known_types: set[str] = set(timeline.prefix_to_class) | set(
        timeline.objects.prefix_to_class
    )

    for start, group in _group(lines):
        if not group[0].strip() or group[0].lstrip().startswith("--"):
            continue
        if is_continued(group[-1]):
            # Broken continuation: `\` before an empty line or the end.
            continue

        if len(group) == 1 and (point := _parse_date_line(group[0])):
            parser.context.current_date = datetime.combine(
                point, datetime.min.time()
            )
            result.date_lines[start] = point
            continue

        command: str = next(join_lines(group))[1]
        try:
            tokens, _ = tokenize(command)
        except ChronicleError:
            continue
        if not tokens or tokens[0] in NOT_COLLECTED_COMMANDS:
            continue
        tokens = parser.expand_aliases(tokens)

        keyword: str | None = _first_keyword(tokens)
        if keyword is None or keyword not in known_types:
            continue
        is_object: bool = len(tokens) >= 3 and tokens[2] == "="  # noqa: PLR2004
        if not is_object and parser.context.current_date is None:
            result.undated += 1
            continue

        size: int = len(timeline.events) + len(timeline.tasks)
        try:
            parser.parse_command(command, start)
        except (ChronicleError, ValueError) as error:
            result.rejected.append((start + 1, str(error)))
            continue
        if not is_object and len(timeline.events) + len(timeline.tasks) == size:
            # Planned events that cannot be parsed are skipped by the parser
            # with a warning.
            result.rejected.append((start + 1, "cannot parse planned event"))
            continue

        current: datetime | None = parser.context.current_date
        result.records.append(
            Record(start, group, current.date() if current else None, is_object)
        )

    return result


def uses_columns(lines: list[str]) -> bool:
    """Check whether most records of the file start the event type at the same
    column: `[x] 10:00/11:00 walk`.
    """
    aligned: int = 0
    total: int = 0
    for _, group in _group(lines):
        text: str = group[0]
        if (
            not text.strip()
            or text.lstrip().startswith("--")
            or _parse_date_line(text)
        ):
            continue
        total += 1
        prefix: re.Match | None = PREFIX.match(text)
        if prefix and prefix.end() == COLUMN:
            aligned += 1
    return total > 0 and aligned * 2 > total


def align_record(lines: list[str], known_types: set[str]) -> list[str]:
    """Align task marker and time of the record to the columns.

    `[x] 10:00 eat apple` becomes `[x]       10:00 eat apple`.  Records with
    other line starts are kept as is.

    :param lines: lines of the record without line breaks
    :param known_types: event and object types
    """
    matcher: re.Match | None = ALIGNABLE.match(lines[0])
    if matcher is None:
        return lines
    rest: str = matcher.group("rest")
    if rest.split(" ", 1)[0] not in known_types:
        return lines

    task: str = matcher.group("task") or ""
    start: str = matcher.group("start") or ""
    end: str = matcher.group("end") or ""
    if matcher.group("slash"):
        time: str = f"{start:>5}/{end:<5}"
    elif start:
        # Moment, e.g. `10:00`, is written in the column of the end time.
        time = f"{'':6}{start:>5}"
    else:
        time = " " * 11
    first: str = f"{task:<3} {time} {rest}"

    old_column: int = matcher.start("rest")
    result: list[str] = [first]
    for line in lines[1:]:
        indent: int = len(line) - len(line.lstrip(" "))
        new_indent: int = max(
            indent + COLUMN - old_column, COLUMN + CONTINUATION_INDENT
        )
        result.append(" " * new_indent + line.lstrip(" "))
    return result


def _find_headers(lines: list[str]) -> list[tuple[int, date]]:
    """Find date lines of the file."""
    headers: list[tuple[int, date]] = []
    for index, group in _group(lines):
        if len(group) == 1 and (point := _parse_date_line(group[0])):
            headers.append((index, point))
    return headers


def insert_records(
    text: str, records: list[Record], known_types: set[str]
) -> str:
    """Insert records into the text of a Chronicle file.

    Records of the existing date are inserted after the last record of the
    day that is not planned.  For a new date, the date section is created
    before the first later date.

    :param text: content of the file
    :param records: records to insert, in the order they should appear
    :param known_types: event and object types, used for alignment
    """
    lines: list[str] = [_split_line_break(x)[0] for x in text.splitlines()]
    newline: str = "\r\n" if "\r\n" in text else "\n"
    has_final_newline: bool = text.endswith(("\n", "\r"))
    align: bool = uses_columns(lines)

    by_date: dict[date, list[str]] = {}
    for record in records:
        if record.date is None:
            message: str = f"Record `{record.lines[0]}` has no date."
            raise ValueError(message)
        record_lines: list[str] = (
            align_record(record.lines, known_types) if align else record.lines
        )
        by_date.setdefault(record.date, []).extend(record_lines)

    for point, new_lines in sorted(by_date.items()):
        headers: list[tuple[int, date]] = _find_headers(lines)
        same: list[int] = [i for i, d in headers if d == point]

        if same:
            header: int = same[-1]
            later: list[int] = [i for i, _ in headers if i > header]
            end: int = later[0] if later else len(lines)
            position: int | None = None
            for index, group in _group(lines[header + 1 : end]):
                stripped: str = group[0].lstrip()
                if stripped and not stripped.startswith(PLANNED_MARKERS):
                    position = header + 1 + index + len(group)
            if position is None:
                position = header + 1
                if position < len(lines) and not lines[position].strip():
                    position += 1
            lines[position:position] = new_lines
            continue

        following: list[int] = [i for i, d in headers if d > point]
        if following:
            position = following[0]
            lines[position:position] = [point.isoformat(), "", *new_lines, ""]
        else:
            if lines and lines[-1].strip():
                lines.append("")
            lines += [point.isoformat(), "", *new_lines]
            has_final_newline = True

    return newline.join(lines) + (newline if has_final_newline else "")


def _unindent(lines: list[str]) -> list[str]:
    """Remove indentation of the record, keep continuation lines indented."""
    shift: int = len(lines[0]) - len(lines[0].lstrip(" "))
    result: list[str] = [lines[0].lstrip(" ")]
    for line in lines[1:]:
        indent: int = len(line) - len(line.lstrip(" "))
        result.append(
            " " * max(indent - shift, CONTINUATION_INDENT) + line.lstrip(" ")
        )
    return result


def insert_declarations(text: str, records: list[Record]) -> str:
    """Insert object declarations into the text of a file of objects.

    Declarations are added to the end of the `-- New objects` section: before
    the next `-- =...` banner comment.  If there is no such section, they are
    added to the end of the file.

    :param text: content of the file
    :param records: declarations to insert, in the order they should appear
    """
    lines: list[str] = [_split_line_break(x)[0] for x in text.splitlines()]
    newline: str = "\r\n" if "\r\n" in text else "\n"
    has_final_newline: bool = text.endswith(("\n", "\r")) or not text
    new_lines: list[str] = [
        line for record in records for line in _unindent(record.lines)
    ]

    start: int = 0
    end: int = len(lines)
    marker: int | None = next(
        (i for i, x in enumerate(lines) if NEW_OBJECTS.fullmatch(x.strip())),
        None,
    )
    if marker is not None:
        start = marker
        end = next(
            (
                i
                for i in range(marker + 1, len(lines))
                if lines[i].lstrip().startswith(SECTION_BANNER)
            ),
            len(lines),
        )
    position: int = start
    for index in range(start, end):
        if lines[index].strip():
            position = index + 1

    lines[position:position] = new_lines
    return newline.join(lines) + (newline if has_final_newline else "")


def remove_records(text: str, result: CollectResult) -> str:
    """Remove collected records from the text of the input file.

    Date lines are removed too, unless records that cannot be parsed are left
    after them.  Empty lines that become redundant are removed.
    """
    raw_lines: list[str] = text.splitlines(keepends=True)
    removed: set[int] = set()
    for record in result.records:
        removed.update(range(record.start, record.start + len(record.lines)))

    # Remove date lines, unless records that cannot be parsed are left after
    # them: these records need the date when they are fixed.
    date_indices: list[int] = sorted(result.date_lines)
    rejected: set[int] = {line_number - 1 for line_number, _ in result.rejected}
    for number, index in enumerate(date_indices):
        end: int = (
            date_indices[number + 1]
            if number + 1 < len(date_indices)
            else len(raw_lines)
        )
        if not any(i in rejected for i in range(index + 1, end)):
            removed.add(index)

    if not removed:
        return text

    kept: list[str] = []
    after_removed: bool = False
    for index, line in enumerate(raw_lines):
        if index in removed:
            after_removed = True
            continue
        if (
            after_removed
            and not line.strip()
            and (not kept or not kept[-1].strip())
        ):
            continue
        after_removed = False
        kept.append(line)

    if max(removed) == len(raw_lines) - 1 or after_removed:
        while kept and not kept[-1].strip():
            kept.pop()
        if kept and not _split_line_break(kept[-1])[1]:
            kept[-1] += "\r\n" if "\r\n" in text else "\n"

    return "".join(kept)


def _backup(path: Path, directory: Path, stamp: str) -> Path:
    """Copy the file into the backup directory."""
    directory.mkdir(parents=True, exist_ok=True)
    backup_path: Path = directory / f"{path.stem}_{stamp}{path.suffix}"
    counter: int = 1
    while backup_path.exists():
        backup_path = directory / f"{path.stem}_{stamp}_{counter}{path.suffix}"
        counter += 1
    shutil.copy2(path, backup_path)
    return backup_path


def _read(path: Path) -> tuple[str, str]:
    """Read text file, return its text and its byte order mark, if any."""
    with path.open(encoding="utf-8", newline="") as input_file:
        text: str = input_file.read()
    if text.startswith(BOM):
        return text[1:], BOM
    return text, ""


def _write(path: Path, text: str) -> None:
    """Write the file atomically: an interrupted write keeps the old file."""
    temporary: Path = path.with_name(f".{path.name}.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as output_file:
        output_file.write(text)
    shutil.copymode(path, temporary)
    temporary.replace(path)


def collect(
    input_path: Path,
    timeline: Timeline,
    targets: dict[int, Path],
    backup_directory: Path,
    *,
    target: Path | None = None,
    objects: Path | None = None,
    initial_date: date | None = None,
    dry_run: bool = False,
) -> int:
    """Move Chronicle records from the input file to the year files.

    :param input_path: text file with records among other text
    :param timeline: timeline loaded from all Chronicle files
    :param targets: Chronicle file for every year
    :param backup_directory: directory for copies of changed files
    :param target: file for all events instead of year files
    :param objects: file for object declarations; if not set, they are moved
        with events
    :param initial_date: date of records before the first date line
    :param dry_run: only print records that would be moved
    :return: exit code
    """
    text, bom = _read(input_path)
    result: CollectResult = find_records(text, timeline, initial_date)

    for line_number, error in result.rejected:
        print(f"{input_path}:{line_number}: not collected: {error}")
    if result.undated:
        print(
            f"{result.undated} records are not collected because they have "
            "no date: add a date line like `2026-11-23` before them or use "
            "`--date`."
        )

    by_target: dict[Path, list[Record]] = {}
    missing: dict[int, int] = {}
    undated_objects: int = 0
    for record in result.records:
        path: Path | None
        if record.is_object and objects:
            path = objects
        elif record.date is None:
            undated_objects += 1
            continue
        else:
            path = target or targets.get(record.date.year)
            if path is None:
                year: int = record.date.year
                missing[year] = missing.get(year, 0) + 1
                continue
        by_target.setdefault(path, []).append(record)
    for year, count in missing.items():
        print(
            f"{count} records of {year} are not collected: there is no "
            f"`{year}.chr` in input files, use `--target`."
        )
    if undated_objects:
        print(
            f"{undated_objects} object declarations are not collected: there "
            "is no `objects.chr` in input files, use `--objects`."
        )
    result.records = [x for records in by_target.values() for x in records]

    if not result.records:
        print("No records to collect.")
        return 0

    # Records using aliases, like `:es 3:05`, are moved as written.
    known_types: set[str] = (
        set(timeline.prefix_to_class)
        | set(timeline.objects.prefix_to_class)
        | {f":{name}" for name in timeline.aliases}
    )
    new_texts: dict[Path, str] = {}
    for path, records in by_target.items():
        target_text, target_bom = _read(path)
        new_texts[path] = target_bom + (
            insert_declarations(target_text, records)
            if path == objects
            else insert_records(target_text, records, known_types)
        )
        print(f"{len(records)} records → {path}:")
        for record in records:
            label: str = str(record.date) if record.date else ""
            print(f"  {label:10}  {record.lines[0].strip()}")
            for line in record.lines[1:]:
                print(f"              {line.strip()}")

    if dry_run:
        print("Dry run: no files are changed.")
        return 0

    stamp: str = datetime.now().strftime("%Y%m%d-%H%M%S")
    print(f"Backup: {_backup(input_path, backup_directory, stamp)}")
    for path in new_texts:
        print(f"Backup: {_backup(path, backup_directory, stamp)}")

    for path, new_text in new_texts.items():
        _write(path, new_text)
    _write(input_path, bom + remove_records(text, result))

    print(
        f"Collected {len(result.records)} records, removed them from "
        f"`{input_path}`."
    )
    return 0


def get_objects_target(input_files: list[str] | None) -> Path | None:
    """Find the file of objects, `objects.chr`, among input files."""
    from pathlib import Path

    for name in input_files or []:
        path: Path = Path(name).expanduser()
        if path.name == "objects.chr":
            return path
    return None


def get_year_targets(input_files: list[str] | None) -> dict[int, Path]:
    """Find year files, like `2026.chr`, among input files."""
    from pathlib import Path

    targets: dict[int, Path] = {}
    for name in input_files or []:
        path: Path = Path(name).expanduser()
        if path.suffix == ".chr" and re.fullmatch(r"\d{4}", path.stem):
            targets[int(path.stem)] = path
    return targets
