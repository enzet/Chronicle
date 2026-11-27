"""Chronicle entry point."""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from rich.console import Console

from chronicle.diagnostic import print_error
from chronicle.duplicates import check_simultaneous
from chronicle.errors import ChronicleError
from chronicle.harvest.apple_health import AppleHealthImportManager
from chronicle.harvest.arc import ArcImportManager
from chronicle.harvest.duolingo import DuolingoImportManager
from chronicle.harvest.git import GitImportManager
from chronicle.harvest.memrise import MemriseImportManager
from chronicle.harvest.strava import StravaImportManager
from chronicle.harvest.wikimedia import WikimediaImportManager
from chronicle.textmate import get_textmate_grammar
from chronicle.timeline import Timeline, load_file
from chronicle.view.objects import ObjectsHtmlViewer
from chronicle.vim import get_vim_syntax

if TYPE_CHECKING:
    from chronicle.harvest.core import ImportManager

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)


def main() -> None:
    """Chronicle entry point."""

    argument_parser: argparse.ArgumentParser = argparse.ArgumentParser(
        "Chronicle"
    )
    argument_parser.add_argument(
        "--logging",
        type=str,
        choices=["info", "silent", "debug"],
        default="silent",
        help="logging level",
    )
    argument_parser.add_argument(
        "--cache-path",
        type=str,
        default="cache",
        help="path to cache directory",
    )
    argument_parser.add_argument(
        "--cache-only", action="store_true", help="use cache only"
    )
    argument_parser.add_argument("-i", "--input", nargs="+", help="input files")
    argument_parser.add_argument(
        "--settings",
        metavar="FILE",
        help="path to settings JSON file",
    )

    import_parsers = argument_parser.add_argument_group("import")

    import_managers: list[type[ImportManager]] = [
        WikimediaImportManager,
        AppleHealthImportManager,
        ArcImportManager,
        DuolingoImportManager,
        GitImportManager,
        MemriseImportManager,
        StravaImportManager,
    ]

    for manager in import_managers:
        manager.add_argument(import_parsers)

    sub_parsers = argument_parser.add_subparsers(dest="command")

    dashboard_parser = sub_parsers.add_parser(
        "dashboard", help="generate HTML dashboard"
    )
    dashboard_parser.add_argument(
        "--output-html",
        metavar="FILE",
        help="write HTML dashboard to FILE",
    )
    dashboard_parser.add_argument(
        "--output-md",
        metavar="FILE",
        help="write Markdown dashboard for LLMs to FILE",
    )
    dashboard_parser.add_argument(
        "--terminal",
        "-t",
        action="store_true",
        help="print metrics to terminal with colored status marks",
    )

    fmt_parser = sub_parsers.add_parser(
        "fmt", help="format Chronicle files, wrap long records with `\\`"
    )
    fmt_parser.add_argument(
        "files",
        nargs="*",
        metavar="FILE",
        help="files to format in place, input files by default",
    )
    fmt_parser.add_argument(
        "-l",
        "--line-length",
        type=int,
        default=80,
        metavar="<length>",
        help=(
            "maximum line length, default is 80; 0 for no limit: all records "
            "are joined into one line"
        ),
    )
    fmt_parser.add_argument(
        "--check",
        action="store_true",
        help="do not write files, exit with code 1 if some file would change",
    )

    doc_parser = sub_parsers.add_parser(
        "doc",
        help="generate reference documentation of events and objects in Moire",
    )
    doc_parser.add_argument(
        "-o",
        "--output",
        metavar="FILE",
        default="output/reference.moi",
        help="output Moire file, default is `output/reference.moi`",
    )

    collect_parser = sub_parsers.add_parser(
        "collect",
        help=(
            "move Chronicle records from a text file (e.g. a phone note) to "
            "year files (`<year>.chr` from input files)"
        ),
    )
    collect_parser.add_argument(
        "file", metavar="FILE", help="text file with records among other text"
    )
    collect_parser.add_argument(
        "--target",
        metavar="FILE",
        help="file to move all events to instead of year files",
    )
    collect_parser.add_argument(
        "--objects",
        metavar="FILE",
        help=(
            "file to move object declarations to, default is `objects.chr` "
            "from input files"
        ),
    )
    collect_parser.add_argument(
        "--date",
        metavar="<date>",
        help=(
            "date of records before the first date line: `YYYY-MM-DD` or "
            "`today`"
        ),
    )
    collect_parser.add_argument(
        "--backup-directory",
        metavar="DIR",
        default=str(Path.home() / ".chronicle" / "backup"),
        help=(
            "directory for copies of changed files, default is "
            "`~/.chronicle/backup`"
        ),
    )
    collect_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="only print records that would be moved",
    )

    dashboard_parser.add_argument(
        "--palette",
        metavar="NAME_OR_FILE",
        help=(
            "color scheme for scores: name of a built-in palette or path to"
            " a JSON file, overrides `palette` in settings"
        ),
    )

    view_parser = sub_parsers.add_parser("view")
    view_parser.add_argument("--style", default="normal")
    view_parser.add_argument(
        "--colors", default="no", choices=["light", "dark", "no"]
    )

    view_sub_parsers = view_parser.add_subparsers(dest="sub_command")

    view_travel_parser = view_sub_parsers.add_parser("travel")
    view_travel_parser.add_argument(
        "--svg-output",
        type=str,
        default=None,
        help="path to SVG file to save travel overlay",
    )

    view_scores_parser = view_sub_parsers.add_parser(
        "scores", help="write HTML table of daily metric scores for the year"
    )
    view_scores_parser.add_argument(
        "--output",
        metavar="FILE",
        default="output/scores.html",
        help="path to HTML file to write",
    )
    view_scores_parser.add_argument(
        "--palette",
        metavar="NAME_OR_FILE",
        help=(
            "color scheme for scores: name of a built-in palette or path to"
            " a JSON file, overrides `palette` in settings"
        ),
    )

    view_language_parser = view_sub_parsers.add_parser("language")
    view_language_parser.add_argument(
        "--form",
        type=str,
        choices=["table", "plot", "bars"],
        help="form of data: table, plot, or bars",
    )
    view_language_parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="path to file to save plot to",
    )
    view_language_parser.add_argument(
        "--period",
        type=str,
        choices=["day", "week", "month", "year"],
        default="month",
        help="period of data chunks: day, week, month, year",
    )
    view_language_parser.add_argument(
        "--smooth",
        type=int,
        default=0,
        help="smooth data by time",
    )
    view_language_parser.add_argument(
        "--interval",
        type=int,
        default=0,
        metavar="<days>",
        help=(
            "if interval is not zero, then only events from the last interval "
            "days will be shown"
        ),
    )
    view_language_parser.add_argument(
        "--plot-type",
        choices=["fill", "stack", "bar", "percent"],
        default="line",
        help="plot type",
    )
    view_language_parser.add_argument(
        "--margin",
        type=float,
        metavar="<hours>",
        default=0.0,
        help=(
            "show only languages with more than margin hours of total learning"
        ),
    )
    view_language_parser.add_argument(
        "--exclude-languages",
        type=str,
        nargs="+",
        default=[],
        help="exclude languages from the list of languages",
    )
    view_language_parser.add_argument(
        "--services",
        type=str,
        nargs="+",
        default=[],
        help=(
            "identifiers of services of learning event to show separately, "
            "e.g. `duolingo`"
        ),
    )
    view_language_parser.add_argument(
        "--cumulative",
        action="store_true",
        help="show cumulative data",
    )

    view_sub_parsers.add_parser("objects")

    view_books_parser = view_sub_parsers.add_parser("books")
    view_books_parser.add_argument("--year", default=0, type=int)
    view_books_parser.add_argument("--title", default=None, type=str)
    view_books_parser.add_argument(
        "--finished", default=False, action="store_true"
    )
    view_books_parser.add_argument(
        "--html",
        default=None,
        type=str,
        metavar="<path>",
        help="write result table to HTML file",
    )

    view_podcasts_parser = view_sub_parsers.add_parser("podcasts")
    view_podcasts_parser.add_argument("--title", default=None, type=str)
    view_podcasts_parser.add_argument(
        "--graph",
        action="store_true",
        help="plot episode number over time for every podcast",
    )
    view_podcasts_parser.add_argument(
        "--output",
        metavar="FILE",
        default=None,
        help="path to image file to save the graph to",
    )

    view_fitness_parser = view_sub_parsers.add_parser(
        "fitness", help="plot fitness, fatigue, and form from cardio events"
    )
    view_fitness_parser.add_argument(
        "--days",
        type=int,
        default=365,
        metavar="<days>",
        help="show only the last days, 0 for all (default: 365)",
    )
    view_fitness_parser.add_argument(
        "--output",
        metavar="FILE",
        default=None,
        help="path to image file to save the graph to",
    )

    view_cumulative_parser = view_sub_parsers.add_parser(
        "cumulative",
        help="plot cumulative hours of watching, listening, reading",
    )
    view_cumulative_parser.add_argument(
        "--kinds",
        nargs="+",
        choices=["watch", "listen", "read"],
        default=["watch", "listen", "read"],
        help="event kinds to sum up (default: all)",
    )
    view_cumulative_parser.add_argument("--year", default=0, type=int)
    view_cumulative_parser.add_argument(
        "--margin",
        type=float,
        default=0.0,
        metavar="<hours>",
        help="show only languages with more than margin hours",
    )
    view_cumulative_parser.add_argument(
        "--output",
        metavar="FILE",
        default=None,
        help="path to image file to save the graph to",
    )

    view_presence_parser = view_sub_parsers.add_parser(
        "presence", help="days spent in cities and countries"
    )
    view_presence_parser.add_argument("--year", default=0, type=int)

    view_sub_parsers.add_parser("weight")

    view_people_parser = view_sub_parsers.add_parser(
        "people", help="graph of persons, relations, and organizations"
    )
    view_people_parser.add_argument(
        "--output",
        metavar="FILE",
        default="people.svg",
        help="path to SVG file to save the graph to",
    )
    view_people_parser.add_argument(
        "--all",
        action="store_true",
        help="also draw persons and organizations without relations",
    )
    view_people_parser.add_argument(
        "--no-organizations",
        action="store_true",
        help="do not draw organizations",
    )
    view_people_parser.add_argument(
        "--names",
        action="store_true",
        help="write names under avatars",
    )

    arguments: argparse.Namespace = argument_parser.parse_args(sys.argv[1:])

    if arguments.logging == "info":
        logging.basicConfig(level=logging.INFO)
    elif arguments.logging == "silent":
        logging.basicConfig(level=logging.WARNING)
    elif arguments.logging == "debug":
        logging.basicConfig(level=logging.DEBUG)

    logger.info("Starting Chronicle.")

    if arguments.command == "fmt":
        from chronicle.fmt import format_files

        paths: list[Path] = [
            Path(x) for x in arguments.files or arguments.input or []
        ]
        sys.exit(
            format_files(paths, arguments.line_length, check=arguments.check)
        )

    timeline: Timeline = Timeline()

    repo_syntax_dir: Path = Path(__file__).parent.parent / "syntax"
    header_path: Path = repo_syntax_dir / "chronicle_header.vim"
    repo_syntax_path: Path = repo_syntax_dir / "chronicle.vim"

    with header_path.open() as input_file:
        syntax_header: str = input_file.read()

    vim_syntax: str = get_vim_syntax(
        syntax_header,
        timeline.prefix_to_class.values(),
        timeline.objects.prefix_to_class.values(),
    )

    def write_syntax(output_file: TextIO) -> None:
        output_file.write(vim_syntax)

    with repo_syntax_path.open("w") as output_file:
        write_syntax(output_file)

    vim_syntax_path: Path = Path.home() / ".vim" / "syntax" / "chronicle.vim"
    if vim_syntax_path.parent.exists():
        with vim_syntax_path.open("w") as output_file:
            write_syntax(output_file)

    textmate_grammar_path: Path = (
        repo_syntax_dir / "vscode" / "syntaxes" / "chronicle.tmLanguage.json"
    )
    textmate_grammar_path.parent.mkdir(parents=True, exist_ok=True)
    with textmate_grammar_path.open("w") as output_file:
        json.dump(
            get_textmate_grammar(
                timeline.prefix_to_class, timeline.objects.prefix_to_class
            ),
            output_file,
            indent=4,
            ensure_ascii=False,
        )
        output_file.write("\n")

    if arguments.command == "doc":
        from chronicle.doc import DocumentationGenerator

        output_path: Path = Path(arguments.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            DocumentationGenerator(
                timeline.prefix_to_class.values(),
                timeline.objects.prefix_to_class.values(),
            ).generate()
        )
        logger.warning("Documentation is written to `%s`.", output_path)
        sys.exit(0)

    if arguments.input:
        for file_name in arguments.input:
            try:
                load_file(timeline, Path(file_name))
            except ChronicleError as error:
                print_error(error)
                sys.exit(1)
        for warning in check_simultaneous(timeline.events):
            print_error(warning, severity="warning")

    if arguments.command == "collect":
        from datetime import date, datetime

        from chronicle.collect import (
            collect,
            get_objects_target,
            get_year_targets,
        )

        initial_date: date | None = None
        if arguments.date == "today":
            initial_date = datetime.now().date()
        elif arguments.date:
            initial_date = datetime.strptime(arguments.date, "%Y-%m-%d").date()
        sys.exit(
            collect(
                Path(arguments.file).expanduser(),
                timeline,
                get_year_targets(arguments.input),
                Path(arguments.backup_directory).expanduser(),
                target=(
                    Path(arguments.target).expanduser()
                    if arguments.target
                    else None
                ),
                objects=(
                    Path(arguments.objects).expanduser()
                    if arguments.objects
                    else get_objects_target(arguments.input)
                ),
                initial_date=initial_date,
                dry_run=arguments.dry_run,
            )
        )

    for manager in import_managers:
        manager.process_arguments(arguments, timeline)

    def process_command(command: str) -> None:
        console: Console = Console(highlight=False)

        if command == "view":
            if arguments.sub_command == "language":
                from chronicle.view.language import LanguageLearningViewer

                LanguageLearningViewer(timeline).process_command(arguments)

            elif arguments.sub_command == "scores":
                from chronicle.settings import Settings
                from chronicle.view.scores import write_scores_html

                settings_path = (
                    Path(arguments.settings)
                    if arguments.settings
                    else Path.home() / "program" / "personal" / "settings.json"
                )
                from chronicle.view.palette import load_palette

                settings = Settings(settings_path)
                write_scores_html(
                    timeline,
                    settings,
                    Path(arguments.output),
                    load_palette(settings, arguments.palette),
                )

            elif arguments.sub_command == "travel":
                from chronicle.view.travel import TravelViewer

                TravelViewer(timeline).process_command(arguments)

            elif arguments.sub_command == "objects":
                output_path: Path = Path("output.html")
                ObjectsHtmlViewer(timeline).write_html(output_path)

            elif arguments.sub_command == "books":
                from chronicle.view.artwork import BookViewer

                if arguments.finished:
                    BookViewer(timeline).print_finished_books(
                        console, arguments
                    )
                else:
                    BookViewer(timeline).print_books(console, arguments)

            elif arguments.sub_command == "podcasts":
                from chronicle.view.artwork import PodcastViewer

                if arguments.graph:
                    PodcastViewer(timeline).plot_episodes(
                        Path(arguments.output) if arguments.output else None
                    )
                else:
                    PodcastViewer(timeline).print_podcasts()

            elif arguments.sub_command == "fitness":
                from chronicle.settings import Settings
                from chronicle.view.fitness import FitnessViewer

                settings_path = (
                    Path(arguments.settings)
                    if arguments.settings
                    else Path.home() / "program" / "personal" / "settings.json"
                )
                viewer = FitnessViewer(timeline, Settings(settings_path))
                console.print(viewer.get_status())
                viewer.plot(
                    Path(arguments.output) if arguments.output else None,
                    days=arguments.days,
                )

            elif arguments.sub_command == "cumulative":
                from chronicle.view.cumulative import CumulativeViewer

                CumulativeViewer(timeline).plot(
                    arguments.kinds,
                    year=arguments.year,
                    margin=arguments.margin,
                    path=Path(arguments.output) if arguments.output else None,
                )

            elif arguments.sub_command == "presence":
                from chronicle.view.presence import PresenceViewer

                PresenceViewer(timeline).process_command(console, arguments)

            elif arguments.sub_command == "people":
                from chronicle.view.people import write_people_graph

                write_people_graph(
                    timeline.objects,
                    Path(arguments.output),
                    include_isolated=arguments.all,
                    include_organizations=not arguments.no_organizations,
                    show_names=arguments.names,
                )

            elif arguments.sub_command == "weight":
                from chronicle.settings import Settings
                from chronicle.view.weight import WeightViewer

                settings_path = (
                    Path(arguments.settings)
                    if arguments.settings
                    else Path.home() / "program" / "personal" / "settings.json"
                )
                WeightViewer(timeline, Settings(settings_path)).plot()

        elif command == "timeline":
            timeline.print()

        elif command == "summary":
            print(timeline.get_summary())

        elif command == "shows":
            from chronicle.view.show import ShowViewer

            ShowViewer(timeline).process_command(arguments.sub_command)

        elif command == "movies":
            from chronicle.view.artwork import VideoViewer

            VideoViewer(timeline).print_videos(Console())

        elif command == "expired":
            Console().print(timeline.get_expired())
        elif command == "dishes":
            Console().print(timeline.get_dishes())
        elif command == "objects":
            Console().print(timeline.get_objects())
        elif command == "graph":
            timeline.graph()

    command = arguments.command

    if command == "dashboard":
        from chronicle.settings import Settings

        settings_path = (
            Path(arguments.settings)
            if arguments.settings
            else Path.home() / "program" / "personal" / "settings.json"
        )
        settings = Settings(settings_path)

        if arguments.terminal:
            from chronicle.view.dashboard import print_dashboard_cli

            print_dashboard_cli(timeline, settings)
            return

        if not arguments.output_html and not arguments.output_md:
            dashboard_parser.error(
                "specify --output-html, --output-md, or --terminal"
            )

        from chronicle.view.dashboard import (
            generate_dashboard_html,
            generate_dashboard_markdown,
        )

        if arguments.output_html:
            from chronicle.view.palette import load_palette

            Path(arguments.output_html).write_text(
                generate_dashboard_html(
                    timeline,
                    settings,
                    load_palette(settings, arguments.palette),
                ),
                encoding="utf-8",
            )
        if arguments.output_md:
            Path(arguments.output_md).write_text(
                generate_dashboard_markdown(timeline, settings),
                encoding="utf-8",
            )
        return

    if command == "interpret":
        while True:
            command = input("> ")
            process_command(command)
            if command == "":
                break
    else:
        process_command(command)


if __name__ == "__main__":
    main()
