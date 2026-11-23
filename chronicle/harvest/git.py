"""Harvest data from git repositories."""

import argparse
import json
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import override

from chronicle.event.common import CommitEvent
from chronicle.harvest.core import Importer, ImportManager
from chronicle.time import Moment, Time
from chronicle.timeline import Timeline


class GitImportManager(ImportManager):
    """Manager for git repository import."""

    @staticmethod
    @override
    def add_argument(parser: argparse._ArgumentGroup) -> None:
        parser.add_argument(
            "--import-git",
            nargs="+",
            help="import git commit data from directories",
            metavar="<path>",
        )
        parser.add_argument(
            "--git-author",
            help="filter commits by author name or email",
            metavar="<author>",
        )

    @staticmethod
    @override
    def process_arguments(
        arguments: argparse.Namespace, timeline: Timeline
    ) -> None:
        if arguments.import_git:
            author: str | None = getattr(arguments, "git_author", None)
            for path_str in arguments.import_git:
                GitImporter(Path(path_str), author).import_into(timeline)


@dataclass
class GitImporter(Importer):
    """Importer for git repository commit data."""

    directory: Path
    """Path to the git repository directory."""

    author: str | None = None
    """Filter commits by this author name or email."""

    @override
    def import_data(self, timeline: Timeline) -> None:
        """Import git commits as CommitEvents, grouped one per day."""
        git_dir: Path = self.directory / ".git"
        head_log: Path = git_dir / "logs" / "HEAD"
        cache_path: Path = git_dir / "chronicle_cache.json"
        mtime: float = head_log.stat().st_mtime if head_log.exists() else 0.0

        if cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (
                cached.get("mtime") == mtime
                and cached.get("author") == self.author
            ):
                for d in cached["events"]:
                    timeline.events.append(
                        CommitEvent(
                            Time.from_string(d["time"]),
                            source=d["source"],
                            project=d["project"],
                            count=d["count"],
                        )
                    )
                return

        command: list[str] = [
            "git",
            "-C",
            str(self.directory),
            "log",
            "--format=%ad",
            "--date=short",
        ]
        if self.author:
            command += ["--author", self.author]

        result = subprocess.run(
            command, capture_output=True, text=True, check=True
        )

        counts: defaultdict[str, int] = defaultdict(int)
        for line in result.stdout.splitlines():
            date_str = line.strip()
            if date_str:
                counts[date_str] += 1

        project_name: str = self.directory.resolve().name
        source: str = f"git:{self.directory}"
        event_dicts: list[dict] = []

        for date_str, count in sorted(counts.items()):
            date: datetime = datetime.strptime(date_str, "%Y-%m-%d")
            moment: Moment = Moment(
                year=date.year, month=date.month, day=date.day
            )
            time: Time = Time.from_moment(moment)
            event_dicts.append(
                {
                    "time": time.to_pseudo_edtf(),
                    "source": source,
                    "project": project_name,
                    "count": count,
                }
            )
            timeline.events.append(
                CommitEvent(
                    time,
                    source=source,
                    project=project_name,
                    count=count,
                )
            )

        cache_path.write_text(
            json.dumps(
                {
                    "mtime": mtime,
                    "author": self.author,
                    "events": event_dicts,
                }
            ),
            encoding="utf-8",
        )
