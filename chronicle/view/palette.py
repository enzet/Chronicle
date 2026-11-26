"""Color schemes for health scores loaded from JSON files.

A palette file maps scores from 0 (bad) to 3 (good) to colors:

```json
{
  "name": "Soft",
  "stops": ["#d9534f", "#e8a05c", "#e9cf7a", "#a9c98a", "#5fa877"],
  "inactive": "#cccccc",
  "inactive_dark": "#48484a"
}
```

`stops` is either a list of colors spread evenly from 0 to 3, or a list of
`[score, color]` pairs.  Colors between stops are mixed.  Two pairs with the
same score make a sharp step.  `inactive` is the color of days without a
meaningful score, `inactive_dark` is the same for the dark mode.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from chronicle.settings import Settings

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

PALETTES_PATH: Path = Path(__file__).parent / "palettes"
"""Directory with built-in palettes."""

DEFAULT_PALETTE: str = "default"

MAX_SCORE: float = 3.0

RGB = tuple[int, int, int]


def _parse_color(text: str) -> RGB:
    value: str = text.removeprefix("#")
    if len(value) == 3:  # noqa: PLR2004
        value = "".join(character * 2 for character in value)
    if len(value) != 6:  # noqa: PLR2004
        message: str = f"Color `{text}` should be `#rrggbb`."
        raise ValueError(message)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


@dataclass
class Palette:
    """Color scheme for health scores."""

    name: str
    stops: list[tuple[float, RGB]]
    """Scores with their colors, sorted by score."""

    inactive: str = "#cccccc"
    """Color of days without a meaningful score."""

    inactive_dark: str = "#48484a"
    """Color of days without a meaningful score in the dark mode."""

    @classmethod
    def from_dict(cls, data: dict) -> "Palette":
        """Create a palette from a parsed JSON structure."""
        raw_stops: list = data["stops"]
        stops: list[tuple[float, RGB]]
        if raw_stops and all(isinstance(stop, str) for stop in raw_stops):
            if len(raw_stops) < 2:  # noqa: PLR2004
                message: str = "Palette needs at least two colors."
                raise ValueError(message)
            stops = [
                (MAX_SCORE * i / (len(raw_stops) - 1), _parse_color(color))
                for i, color in enumerate(raw_stops)
            ]
        else:
            stops = [
                (float(score), _parse_color(color))
                for score, color in raw_stops
            ]
        if not stops:
            message = "Palette has no colors."
            raise ValueError(message)
        stops.sort(key=lambda stop: stop[0])
        return cls(
            name=data.get("name", ""),
            stops=stops,
            inactive=data.get("inactive", cls.inactive),
            inactive_dark=data.get("inactive_dark", cls.inactive_dark),
        )

    @classmethod
    def load(cls, name_or_path: str, base: Path | None = None) -> "Palette":
        """Load a built-in palette by name or a palette file by path.

        :param name_or_path: name of a built-in palette, e.g. `soft`, or path
            to a JSON file
        :param base: directory relative paths are resolved against
        """
        path: Path = Path(name_or_path).expanduser()
        if path.suffix != ".json":
            path = PALETTES_PATH / f"{name_or_path}.json"
        elif not path.is_absolute() and base is not None:
            path = base / path
        if not path.exists():
            names: str = ", ".join(sorted(get_palette_names()))
            message: str = (
                f"No palette `{name_or_path}`, use a JSON file or one of: "
                f"{names}."
            )
            raise ValueError(message)
        with path.open(encoding="utf-8") as input_file:
            return cls.from_dict(json.load(input_file))

    def get_color(self, score: float) -> str:
        """Return `#rrggbb` color for the score."""
        score = max(0.0, min(MAX_SCORE, score))
        rgb: RGB = self.stops[-1][1]
        for (start, a), (end, b) in zip(
            self.stops, self.stops[1:], strict=False
        ):
            if score < end:
                t: float = (score - start) / (end - start)
                rgb = (
                    round(a[0] + (b[0] - a[0]) * t),
                    round(a[1] + (b[1] - a[1]) * t),
                    round(a[2] + (b[2] - a[2]) * t),
                )
                break
        return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

    def get_css(self) -> str:
        """Return CSS variables the palette defines for pages."""
        return (
            f":root {{ --inactive: {self.inactive}; }}\n"
            "@media (prefers-color-scheme: dark) {\n"
            f"  :root {{ --inactive: {self.inactive_dark}; }}\n"
            "}\n"
        )


def load_palette(
    settings: Settings, name_or_path: str | None = None
) -> Palette:
    """Load the palette given explicitly or set in settings.

    The palette is set in settings as `palette` in `dashboard`.  Relative
    paths are resolved against the directory of the settings file.

    :param name_or_path: palette that overrides the one from settings
    """
    if name_or_path is None:
        name_or_path = settings.get("dashboard", {}).get(
            "palette", DEFAULT_PALETTE
        )
    return Palette.load(str(name_or_path), settings.path.parent)


def get_palette_names() -> list[str]:
    """Return names of built-in palettes."""
    return [path.stem for path in PALETTES_PATH.glob("*.json")]


_current: Palette | None = None


def get_palette() -> Palette:
    """Return the palette in use, the default one if none is set."""
    global _current  # noqa: PLW0603
    if _current is None:
        _current = Palette.load(DEFAULT_PALETTE)
    return _current


def use_palette(palette: Palette) -> None:
    """Use the palette for all score colors from now on."""
    global _current  # noqa: PLW0603
    _current = palette


def score_color(score: float | None) -> str | None:
    """Return color of the score, or `None` if there is no score."""
    if score is None or math.isnan(score):
        return None
    return get_palette().get_color(score)
