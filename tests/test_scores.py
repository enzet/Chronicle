"""Tests for the year view of daily metric scores."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from chronicle.settings import Settings
from chronicle.timeline import CommandParser
from chronicle.view.dashboard import DAY_THRESHOLD
from chronicle.view.scores import generate_scores_html


def test_scores_have_square_for_every_metric_and_day(tmp_path: Path) -> None:
    """Every day has one square per metric, with a tooltip."""
    settings_path: Path = tmp_path / "settings.json"
    metric = {"alpha": 0.9, "hard_min": 1, "soft_min": 2, "goal": 3}
    settings_path.write_text(
        json.dumps(
            {
                "dashboard": {
                    "sections": [
                        {
                            "label": "Main",
                            "metrics": [
                                {**metric, "id": "liquid", "label": "Liquid"},
                                {**metric, "id": "alcohol", "label": "Wine"},
                            ],
                        }
                    ]
                }
            }
        )
    )
    parser: CommandParser = CommandParser()
    parser.parse_commands(["2026-01-01", "drink 200ml water"])
    # Before `DAY_THRESHOLD` hours, the current day is still the previous one.
    today: date = (
        datetime.now().astimezone() - timedelta(hours=DAY_THRESHOLD)
    ).date()
    start: date = today - timedelta(days=4)
    html: str = generate_scores_html(
        parser.timeline, Settings(settings_path), start
    )
    assert html.count("<rect") == html.count(" · Main · ") == 2 * 5
    assert "Liquid: " in html
    assert "Wine: " in html
