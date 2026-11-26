"""Year view of daily metric scores.

Every day is a column of small squares, one per metric, colored by the metric
score. Metrics are grouped by dashboard sections, and inside a group the
squares of every day are sorted by score: the worst on top, the best at the
bottom, and squares without data below them.
"""

import math
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from chronicle.settings import Settings
from chronicle.timeline import Timeline
from chronicle.view.dashboard import (
    DAY_THRESHOLD,
    DashboardData,
    daily_r,
    r_color,
)
from chronicle.view.palette import Palette, load_palette, use_palette

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

CELL: int = 3
"""Size of a square in pixels."""

GAP: int = 0
"""Gap between squares in pixels."""

GROUP_GAP: int = 8
"""Vertical space between groups in pixels."""

_STYLE: str = """
:root { --bg: #f5f5f7; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #000000; }
}
body { margin: 0; padding: 16px; background: var(--bg); }
.scroll { overflow-x: auto; }
svg { display: block; shape-rendering: crispEdges; }
"""


def _score_text(r: float | None) -> str:
    return "no data" if r is None else f"{r:.1f}"


def generate_scores_html(
    timeline: Timeline,
    settings: Settings,
    start: date | None = None,
    palette: Palette | None = None,
) -> str:
    """Return HTML page with daily scores of all metrics since `start`.

    :param start: first day, the start of the current year by default
    :param palette: color scheme for scores, the one from settings by default
    """
    if palette is None:
        palette = load_palette(settings)
    use_palette(palette)
    data: DashboardData = DashboardData(timeline, settings)
    today: date = (
        datetime.now().astimezone() - timedelta(hours=DAY_THRESHOLD)
    ).date()
    if start is None:
        start = date(today.year, 1, 1)
    days: int = (today - start).days + 1
    if days <= 0:
        return ""
    dates: list[date] = [start + timedelta(days=i) for i in range(days)]

    step: int = CELL + GAP
    parts: list[str] = []
    y: int = 0
    for section in data.metrics.values():
        if not section.metrics:
            continue
        scores: list[tuple[str, list[float | None]]] = [
            (metric.label, daily_r(metric, days)) for metric in section.metrics
        ]
        for column, day in enumerate(dates):
            # From the worst to the best, days without a meaningful score go
            # to the bottom.
            cells = sorted(
                ((rs[column], label) for label, rs in scores),
                key=lambda cell: (
                    (True, 0.0)
                    if cell[0] is None or math.isnan(cell[0])
                    else (False, cell[0])
                ),
            )
            for row, (r, label) in enumerate(cells):
                fill: str = f'fill="{r_color(r)}"'
                parts.append(
                    f'<rect x="{column * step}" y="{y + row * step}"'
                    f' width="{CELL}" height="{CELL}" {fill}>'
                    f"<title>{day:%b %-d} · {escape(section.label)} · "
                    f"{escape(label)}: {_score_text(r)}</title></rect>"
                )
        y += len(scores) * step - GAP + GROUP_GAP
    height: int = max(0, y - GROUP_GAP)
    width: int = days * step - GAP

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Scores {start.year}</title>"
        f"<style>{_STYLE}{palette.get_css()}</style></head>"
        f'<body><div class="scroll"><svg width="{width}" height="{height}"'
        f' viewBox="0 0 {width} {height}">{"".join(parts)}</svg></div>'
        "</body></html>"
    )


def write_scores_html(
    timeline: Timeline,
    settings: Settings,
    output_path: Path,
    palette: Palette | None = None,
) -> None:
    """Write the scores page to `output_path`."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        generate_scores_html(timeline, settings, palette=palette),
        encoding="utf-8",
    )
