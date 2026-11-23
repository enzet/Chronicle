"""Viewer for books, podcasts, and videos."""

import argparse
import html
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from rich import box
from rich.console import Console
from rich.table import Table

from chronicle.event.art import (
    ListenEvent,
    ReadEvent,
    WatchEvent,
)
from chronicle.event.core import Event
from chronicle.objects.core import Audiobook, Podcast, Text, Video
from chronicle.timeline import Timeline
from chronicle.util import empty_filter, filter_by_year
from chronicle.value import AudiobookVolume, Language, Volume

EQUALS_TRESHOLD: float = 0.1

VOLUME_BAR_WIDTH: float = 200.0
"""Width of the volume bar for objects with unknown number of pages."""

VOLUME_BAR_PIXELS_PER_PAGE: float = 0.3

LANGUAGE_FLAGS: dict[str, str] = {
    "de": "🇩🇪",
    "en": "🇬🇧",
    "eo": "💚",  # There is no Esperanto flag emoji.
    "es": "🇪🇸",
    "fr": "🇫🇷",
    "it": "🇮🇹",
}
"""Emoji flags for book languages."""


def get_book_title(book: Text) -> str:
    """Get book title with emoji flag of its language if there is one."""

    title: str = book.title or ""
    if book.language and book.language.code in LANGUAGE_FLAGS:
        return f"{title} {LANGUAGE_FLAGS[book.language.code]}"
    return title


VOLUME_BAR_HEIGHT: float = 10.0

HTML_TABLE_STYLE: str = """
body {
    font-family: "SF Pro", sans-serif;
}
table {
    border-collapse: collapse;
}
th, td {
    padding: 4px 7px;
    border: 1px inset;
    text-align: left;
}
.right {
    text-align: right;
}
td:nth-child(2) {
    max-width: 400px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
.volume-bar {
    vertical-align: middle;
}
"""


class RawHtml(str):
    """HTML code that should be written to the table cell without escaping."""

    __slots__ = ()


def get_volume_bar(
    volumes: list[Volume | AudiobookVolume], pages: float | None = None
) -> RawHtml:
    """Get SVG bar with read parts of the object.

    :param volumes: volumes in percents
    :param pages: number of pages of the object; if set, the bar width is
        proportional to it, otherwise the width is fixed
    """
    bar_width: float = (
        pages * VOLUME_BAR_PIXELS_PER_PAGE if pages else VOLUME_BAR_WIDTH
    )
    parts: list[str] = [
        f'<svg class="volume-bar" width="{bar_width:g}" '
        f'height="{VOLUME_BAR_HEIGHT:g}">',
        f'<rect width="{bar_width:g}" '
        f'height="{VOLUME_BAR_HEIGHT:g}" fill="#ddd"/>',
    ]
    for volume in volumes:
        if volume.from_ is None or volume.to_ is None:
            continue
        from_: float = max(0.0, min(100.0, volume.from_))
        to_: float = max(0.0, min(100.0, volume.to_))
        x: float = from_ / 100.0 * bar_width
        width: float = (to_ - from_) / 100.0 * bar_width
        parts.append(
            f'<rect x="{x:.2f}" width="{width:.2f}" '
            f'height="{VOLUME_BAR_HEIGHT:g}" fill="#4448">'
            f"<title>{html.escape(volume.to_string())}</title></rect>"
        )
    parts.append("</svg>")

    return RawHtml("".join(parts))


def get_coverage(
    volumes: list[Volume | AudiobookVolume], maximum: float = 100.0
) -> float:
    """Get covered part of the object.

    Overlapping volumes are counted only once.

    :param volumes: volumes in the same measure, percents by default
    :param maximum: maximum volume value, volumes are clipped by it
    """
    intervals: list[tuple[float, float]] = sorted(
        (max(0.0, v.from_), min(maximum, v.to_))
        for v in volumes
        if v.from_ is not None and v.to_ is not None and v.from_ < v.to_
    )
    coverage: float = 0.0
    end: float = 0.0
    for from_, to_ in intervals:
        if to_ > end:
            coverage += to_ - max(from_, end)
            end = to_

    return coverage


def write_html_table(
    output_path: Path,
    title: str,
    columns: list[tuple[str, str]],
    rows: list[tuple[str, ...]],
) -> None:
    """Write table to HTML file.

    Cells are escaped unless they are `RawHtml`.

    :param output_path: path to the output HTML file
    :param title: table title
    :param columns: list of column names and justifications (`left` or
        `right`)
    :param rows: table rows
    """
    lines: list[str] = [
        "<!DOCTYPE html>",
        "<html>",
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{html.escape(title)}</title>",
        f"<style>{HTML_TABLE_STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{html.escape(title)}</h1>",
        "<table>",
        "<tr>",
    ]
    for name, justify in columns:
        lines.append(f'<th class="{justify}">{html.escape(name)}</th>')
    lines.append("</tr>")
    for row in rows:
        lines.append("<tr>")
        for (_, justify), cell in zip(columns, row, strict=True):
            content: str = (
                cell if isinstance(cell, RawHtml) else html.escape(cell)
            )
            lines.append(f'<td class="{justify}">{content}</td>')
        lines.append("</tr>")
    lines += ["</table>", "</body>", "</html>"]

    with output_path.open("w", encoding="utf-8") as output_file:
        output_file.write("\n".join(lines) + "\n")


def format_episodes(episodes: list[int | str]) -> str:
    """Get string representation of episodes."""

    integer_episodes: list[int] = []
    other_episodes: list[str] = []

    for episode in episodes:
        if isinstance(episode, int) or episode.isdigit():
            integer_episodes.append(int(episode))
        else:
            other_episodes.append(episode)

    result: str = ""

    if integer_episodes:
        # If all episodes are numbers, mark played episodes with "×" sign.
        min_episode: int = min(integer_episodes)
        max_episode: int = max(integer_episodes)

        result += f"[grey]{min_episode} -[/grey] "

        result += "".join(
            "×" if x in integer_episodes else "-"
            for x in range(min_episode, max_episode + 1)
        )
        result += f" [grey]- {max_episode}[/grey]"

    if other_episodes:
        # If episodes are not numbers, just join them with commas.
        result += ", " + ", ".join(sorted(other_episodes))

    return result


@dataclass
class PodcastViewer:
    """Viewer of podcasts."""

    timeline: Timeline

    def print_podcasts(self) -> None:
        """Print podcasts."""

        podcasts: dict[Podcast, list[ListenEvent]] = defaultdict(list)

        for event in sorted(
            self.timeline.events, key=lambda e: e.time.get_lower()
        ):
            if isinstance(event, ListenEvent) and isinstance(
                event.audio, Podcast
            ):
                podcasts[event.audio].append(event)

        for podcast, events in podcasts.items():
            seasons: dict[int, list[int | str]] = defaultdict(list)
            for event in events:
                if event.season:
                    if event.episode:
                        seasons[event.season].append(event.episode)
                    else:
                        seasons[event.season].append("")
            episodes: list[int | str]
            if len(seasons) > 1:
                Console().print(f"[bold]{podcast.title}[/bold]:")
                for season, episodes in sorted(
                    seasons.items(), key=lambda x: x[0]
                ):
                    Console().print(
                        f"  Season {season}: {format_episodes(episodes)}"
                    )
            else:
                episodes = [str(event.episode) for event in events]
                Console().print(
                    f"[bold]{podcast.title}[/bold]: {format_episodes(episodes)}"
                )

    def collect_episodes(self) -> dict[str, list[tuple[datetime, int]]]:
        """Get numbered episodes listened to, by podcast title.

        Episodes that are not plain numbers are skipped.
        """
        episodes: dict[str, list[tuple[datetime, int]]] = defaultdict(list)
        for event in self.timeline.events:
            if (
                isinstance(event, ListenEvent)
                and isinstance(event.audio, Podcast)
                and event.episode is not None
                and str(event.episode).isdigit()
            ):
                title: str = event.audio.title or event.audio.id or "?"
                episodes[title].append(
                    (event.time.get_moment(), int(event.episode))
                )
        return {title: sorted(values) for title, values in episodes.items()}

    def plot_episodes(self, path: Path | None = None, minimum: int = 2) -> None:
        """Plot episode number over time for every podcast.

        :param path: file to save the plot to, show the plot if `None`
        :param minimum: show only podcasts with at least this many episodes
        """
        from matplotlib import pyplot as plt

        data: dict[str, list[tuple[datetime, int]]] = {
            title: values
            for title, values in self.collect_episodes().items()
            if len(values) >= minimum
        }
        if not data:
            return

        markers: str = "+x|ops*"

        plt.rcParams["font.family"] = "SF Pro"
        plt.rcParams["font.size"] = 9
        for position in ("right", "top", "left", "bottom"):
            plt.rcParams[f"axes.spines.{position}"] = False
        for axis in ("x", "y"):
            plt.rcParams[f"{axis}tick.major.size"] = 0

        fig, ax = plt.subplots()
        for index, (title, values) in enumerate(sorted(data.items())):
            moments: list[datetime] = [moment for moment, _ in values]
            ax.plot(
                moments,  # ty: ignore[invalid-argument-type]
                [episode for _, episode in values],
                markers[index % len(markers)],
                label=title,
                fillstyle="none",
            )
        ax.set_ylim(bottom=0)
        ax.set_ylabel("episode")
        ax.legend(loc="upper left", fontsize="small")

        if path:
            fig.set_size_inches(14, 6)
            fig.savefig(path)
        else:
            plt.show()


def normalize(
    volume: Volume | AudiobookVolume, book: Text
) -> Volume | AudiobookVolume:
    """Normalize volume."""

    if volume.measure == "percent":
        return volume

    if volume.from_ is not None and volume.to_ is not None and volume.of:
        return Volume(
            None,
            volume.from_ / volume.of * 100,
            volume.to_ / volume.of * 100,
            measure="percent",
            of=100,
        )

    if (
        volume.measure == "pages"
        and volume.from_ is not None
        and volume.to_ is not None
        and book.volume
    ):
        return Volume(
            None,
            volume.from_ / book.volume * 100,
            volume.to_ / book.volume * 100,
            measure="percent",
            of=100,
        )

    return volume


def equals(a: float | None, b: float | None) -> bool:
    """Check if two values are equal."""

    if a is None or b is None:
        return a is None and b is None

    return abs(a - b) < EQUALS_TRESHOLD


def union_volumes(
    volumes: set[Volume | AudiobookVolume],
) -> set[Volume | AudiobookVolume]:
    """Glue volumes if they are consecutive.

    E.g. for two reading volumes [25, 30] and [30, 40] create one volume [25,
    40].
    """
    result: set[Volume | AudiobookVolume] = set()

    while volumes:
        current: Volume | AudiobookVolume = volumes.pop()
        merged: bool = False

        for other in volumes:
            if (
                not current.measure
                or not other.measure
                or other.measure != current.measure
            ):
                continue
            if (current.of or other.of) and current.of != other.of:
                continue
            if equals(current.to_, other.from_) or equals(
                current.from_, other.to_
            ):
                if equals(current.to_, other.from_):
                    from_ = current.from_
                    to_ = other.to_
                else:
                    from_ = other.from_
                    to_ = current.to_
                volumes.remove(other)
                merged_volume: Volume = Volume(
                    None, from_, to_, measure=current.measure, of=current.of
                )
                volumes.add(merged_volume)
                merged = True
                break

        if not merged:
            result.add(current)

    return result


@dataclass
class BookViewer:
    """Viewer of books."""

    timeline: Timeline

    languages: set[Language] = field(default_factory=set)

    def print_finished_books(
        self, console: Console, arguments: argparse.Namespace
    ) -> None:
        """Print finished books."""

        filter_: Callable[[Event], bool]
        if arguments.year == 0:
            filter_ = empty_filter
            title = "Finished books"
        else:
            filter_ = filter_by_year(arguments.year)
            title = f"Books finished in {arguments.year}"

        summary = self.timeline.get_summary(filter_=filter_)

        rows: list[tuple[str, ...]] = []
        for index, book in enumerate(
            sorted(
                summary.finished_books,
                key=lambda x: int(x.volume) if x.volume else 0,
                reverse=True,
            )
        ):
            rows.append(
                (
                    str(index + 1),
                    book.title or "",
                    str(int(book.volume)) if book.volume else "",
                )
            )

        if arguments.html:
            write_html_table(
                Path(arguments.html),
                title,
                [("", "left"), ("Title", "left"), ("Pages", "right")],
                rows,
            )
            return

        match arguments.style:
            case "minimal":
                table_style = box.SIMPLE_HEAD
            case "ascii":
                table_style = box.ASCII
            case _:
                table_style = box.ROUNDED

        table: Table = Table(box=table_style, title=title)
        table.add_column("")
        table.add_column("Title")
        table.add_column("Pages", justify="right")

        for row in rows:
            table.add_row(*row)

        console.print()
        console.print(table)
        console.print()

    def get_books(
        self, filter_: Callable
    ) -> dict[Text, list[ReadEvent | ListenEvent]]:
        """Get books."""

        books: dict[Text, list[ReadEvent | ListenEvent]] = defaultdict(list)
        for event in self.timeline.get_events(filter_=filter_):
            if (
                isinstance(event, ReadEvent)
                and event.text
                and (
                    not self.languages or event.get_language() in self.languages
                )
            ):
                books[event.text].append(event)
            if (
                isinstance(event, ListenEvent)
                and isinstance(event.audio, Audiobook)
                and event.audio.book
                and (
                    not self.languages or event.get_language() in self.languages
                )
            ):
                books[event.audio.book].append(event)
        return books

    def print_books(
        self, console: Console, arguments: argparse.Namespace
    ) -> None:
        """Print books."""

        if arguments.title:
            pattern: re.Pattern[str] = re.compile(str(arguments.title))

            def filter_(event: Event) -> bool:
                return (
                    isinstance(event, ReadEvent)
                    and bool(event.text)
                    and bool(
                        pattern.match(
                            (event.text.title if event.text else None) or ""
                        )
                    )
                )

        else:
            filter_ = empty_filter

        books: dict[Text, list[ReadEvent | ListenEvent]] = self.get_books(
            filter_
        )

        # Read pages, coverage, terminal row, and HTML row for each book.
        entries: list[
            tuple[float, float, tuple[str, ...], tuple[str, ...]]
        ] = []
        for book, events in books.items():
            if not book:
                continue
            volumes: set[Volume | AudiobookVolume] = {
                event.volume
                for event in events
                if event.volume
                and event.volume.from_ is not None
                and event.volume.to_ is not None
            }
            volumes = {normalize(volume, book) for volume in volumes}
            volumes = union_volumes(volumes)
            sorted_volumes: list[Volume | AudiobookVolume] = sorted(
                volumes, key=lambda v: v.from_ or 0
            )
            # Volumes that cannot be represented in percent (e.g. pages for
            # a book without known number of pages) are shown as text.
            percent_volumes: list[Volume | AudiobookVolume] = [
                v for v in sorted_volumes if v.measure == "percent"
            ]
            other_text: str = ", ".join(
                v.to_string() for v in sorted_volumes if v.measure != "percent"
            )
            volume_cell: str = get_volume_bar(percent_volumes, book.volume)
            if other_text:
                volume_cell = RawHtml(
                    f"{volume_cell} {html.escape(other_text)}"
                )
            coverage: float = get_coverage(percent_volumes)
            read_pages: float = (
                coverage / 100.0 * book.volume
                if book.volume
                else get_coverage(
                    [v for v in sorted_volumes if v.measure == "pages"],
                    maximum=float("inf"),
                )
            )
            pages_cell: str = f"{read_pages:.0f}" if read_pages else ""
            entries.append(
                (
                    read_pages,
                    coverage,
                    (
                        get_book_title(book),
                        pages_cell,
                        ", ".join(v.to_string() for v in sorted_volumes),
                    ),
                    (get_book_title(book), pages_cell, volume_cell),
                )
            )

        entries.sort(key=lambda x: (-x[0], -x[1], x[2][0]))
        rows: list[tuple[str, ...]] = [
            (str(index + 1), *entry[2]) for index, entry in enumerate(entries)
        ]
        html_rows: list[tuple[str, ...]] = [
            (str(index + 1), *entry[3]) for index, entry in enumerate(entries)
        ]

        if arguments.html:
            write_html_table(
                Path(arguments.html),
                "Books",
                [
                    ("", "right"),
                    ("Title", "left"),
                    ("Pages", "right"),
                    ("Volumes", "left"),
                ],
                html_rows,
            )
            return

        table: Table = Table(box=box.ROUNDED, title="Books")
        table.add_column("", justify="right")
        table.add_column("Title", width=50)
        table.add_column("Pages", justify="right")
        table.add_column("Volumes")
        for row in rows:
            table.add_row(*row)

        console.print(table)

    def show_book_volume(self, arguments: argparse.Namespace) -> None:
        """Show book volume."""

        books: dict[Text, list[ReadEvent | ListenEvent]] = self.get_books(
            lambda x: arguments.request.match(x.title)
        )
        for book, events in books.items():
            if not book:
                continue
            volumes: set[Volume | AudiobookVolume] = {
                event.volume
                for event in events
                if event.volume
                and event.volume.from_ is not None
                and event.volume.to_ is not None
            }
            volumes = {normalize(volume, book) for volume in volumes}
            volumes = union_volumes(volumes)
            print(f"{book.title}: {volumes}")


def get_sort_key(title: str) -> str:
    """Remove article from title.

    E.g. "The Matrix" -> "Matrix", "A Matrix" -> "Matrix".
    """
    for prefix in ["The ", "A ", "An ", "Le ", "La ", "Les ", "L'"]:
        if title.startswith(prefix):
            return title[len(prefix) :]

    return title


@dataclass
class VideoViewer:
    """Viewer of videos."""

    timeline: Timeline

    languages: set[Language] = field(default_factory=set)

    def print_videos(self, console: Console) -> None:
        """Print videos."""

        videos: dict[Video, list[WatchEvent]] = defaultdict(list)

        table: Table = Table(box=box.ROUNDED, title="Videos")
        table.add_column("Title")
        table.add_column("Episodes")

        for event in sorted(
            self.timeline.events, key=lambda e: e.time.get_lower()
        ):
            if (
                isinstance(event, WatchEvent)
                and event.video
                and (not self.languages or event.language in self.languages)
            ):
                videos[event.video].append(event)

        for video, events in sorted(
            videos.items(), key=lambda x: get_sort_key(x[0].title or "")
        ):
            seasons: dict[int | None, list[int | str]] = defaultdict(list)
            for event in events:
                if event.episode:
                    seasons[event.season].append(event.episode)

            episodes: list[int | str]

            if not seasons:
                episodes_text = ""
            elif len(seasons) > 0:
                episodes_text = ""
                for season, episodes in sorted(
                    seasons.items(), key=lambda x: str(x[0])
                ):
                    print(video, episodes)
                    if episodes_text:
                        episodes_text += "\n"
                    episodes_text += f"S {season}: {format_episodes(episodes)}"
            else:
                episodes = [str(event.episode) for event in events]
                episodes_text = f"{format_episodes(episodes)}"

            table.add_row(video.title, episodes_text)

        console.print(table)
