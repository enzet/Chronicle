"""Tests for color schemes of scores."""

import json
from pathlib import Path

import pytest

from chronicle.settings import Settings
from chronicle.view.palette import Palette, get_palette_names, load_palette


def test_default_palette_keeps_colors() -> None:
    """Default palette has steps at 1 and 2 and ends with green."""
    palette: Palette = Palette.load("default")
    assert palette.get_color(0.0) == "#ff3b30"
    assert palette.get_color(0.999) == "#ff7814"
    assert palette.get_color(1.0) == "#ffaa00"
    assert palette.get_color(2.0) == "#a4d64c"
    assert palette.get_color(3.0) == "#34c759"
    assert palette.get_color(10.0) == "#34c759"


def test_even_stops() -> None:
    """Colors without scores are spread from 0 to 3."""
    palette: Palette = Palette.from_dict(
        {"stops": ["#000000", "#ffffff"], "inactive": "#111111"}
    )
    assert palette.get_color(1.5) == "#808080"
    assert "--inactive: #111111" in palette.get_css()


def test_all_built_in_palettes_load() -> None:
    """Every built-in palette is valid."""
    assert "default" in get_palette_names()
    for name in get_palette_names():
        assert Palette.load(name).get_color(1.5).startswith("#")


def test_palette_from_settings(tmp_path: Path) -> None:
    """Palette path in settings is relative to the settings file."""
    (tmp_path / "mine.json").write_text(
        json.dumps({"stops": ["#000000", "#0000ff"]})
    )
    settings_path: Path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps({"dashboard": {"palette": "mine.json"}})
    )
    settings: Settings = Settings(settings_path)
    assert load_palette(settings).get_color(3.0) == "#0000ff"
    assert load_palette(settings, "soft").get_color(3.0) == "#5fa877"


def test_unknown_palette() -> None:
    """Unknown palette name is an error listing built-in palettes."""
    with pytest.raises(ValueError, match="default"):
        Palette.load("no_such_palette")
