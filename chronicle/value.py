"""Argument value."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import ClassVar, Literal, Self

from colour import Color

from chronicle.errors import ChronicleValueError
from chronicle.time import (
    DELTA_PATTERN_TEXT,
    INTERVAL_PATTERN,
    Timedelta,
    parse_delta,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

LANGUAGES: dict[str, tuple[str, str, str]] = {
    "ar": ("Arabic", "العربية", "#286035"),
    "be": ("Belarusian", "Беларуская", "#CB2E3F"),
    "da": ("Danish", "Dansk", "#061A57"),
    "de": ("German", "Deutsch", "#F7D046"),
    "el": ("Greek", "Ελληνικά", "#2A5DA9"),
    "en": ("English", "English", "#071B65"),
    "eo": ("Esperanto", "Esperanto", "#44982A"),
    "es": ("Spanish", "Español", "#CE6C5E"),
    "fa": ("Persian", "فارسی", "#D73E3E"),
    "fr": ("French", "Français", "#4193C3"),
    "he": ("Hebrew", "עברית", "#1334B2"),
    "hi": ("Hindi", "हिन्दी", "#E7695A"),
    "hy": ("Armenian", "Հայերեն", "#E8AD3B"),
    "is": ("Icelandic", "Íslenska", "#205098"),
    "it": ("Italian", "Italiano", "#41914D"),
    "ja": ("Japanese", "日本語", "#AE232F"),
    "ka": ("Georgian", "ქართული", "#EA3323"),
    "ko": ("Korean", "한국어", "#1B449C"),
    "la": ("Latin", "Latina", "#FDF351"),
    "nb": ("Norwegian", "Norsk bokmål", "#061A57"),
    "no": ("Norwegian", "Norsk", "#061A57"),
    "pl": ("Polish", "Polski", "#CB2E3F"),
    "pt": ("Portuguese", "Português", "#2B6519"),
    "rsl": ("Russian Sign Language", "РЖЯ", "#1335A1"),
    "ru": ("Russian", "Русский", "#1335A1"),
    "sv": ("Swedish", "Svenska", "#205090"),
    "th": ("Thai", "ภาษาไทย", "#2D2A4A"),
    "tr": ("Turkish", "Türkçe", "#888888"),
    "uk": ("Ukrainian", "Українська", "#F9D849"),
    "zh": ("Chinese", "中文", "#DB352F"),
}

WRITING_SYSTEM_NAMES = {
    "arab": "Arabic",
    "armn": "Armenian",
    "deva": "Devanagari",
    "geor": "Georgian",
    "hang": "Hangul",
    "kana": "Hiragana, Katakana, and Kanji",
}

MAX_PERCENT: float = 100.0
SECONDS_IN_DAY: float = 24.0 * 3600.0

SUBJECT_PATTERN = re.compile(r"~(?P<subjects>[a-z0-9_/]+)")


@dataclass
class Value:
    """Base class for all values."""

    prefix: ClassVar[str | None] = None
    """Prefix of the value.

    TODO: probably we should get rid of prefixes here and use it only in event
        classes.
    """

    patterns: ClassVar[list[re.Pattern]] = []
    """Patterns to match the value."""

    extractors: ClassVar[list[Callable[[re.Match], Self]]] = []
    """Extractors to extract the value from the match."""

    @classmethod
    def from_string(cls, string: str) -> Self:
        """Create value from string representation."""

        for i, pattern in enumerate(cls.patterns):
            if match := pattern.match(string):
                return cls.extractors[i](match.group)

        message: str = f"Unknown value: `{string}`."
        raise ChronicleValueError(message, token=string, label="unknown value")


@dataclass
class WikidataId(Value):
    """Wikidata entity identifier."""

    id: int
    """Wikidata entity identifier (without `Q` prefix)."""

    patterns: ClassVar[list[re.Pattern]] = [re.compile(r"Q\d+")]
    extractors: ClassVar[list[Callable]] = [lambda groups: int(groups(0)[1:])]

    @staticmethod
    def format(value: int) -> str:
        """Get command representation, e.g. `Q42`."""
        return f"Q{value}"


COLOR_SCHEME_DARK_BLUE: list[Color] = [
    Color("#4a28b2"),
    Color("#2b1040"),
    Color("#442375"),
    Color("#3641a9"),
    Color("#201249"),
]


@dataclass
class Language(Value):
    """Natural language of text, speech, or song, e.g. `.en`."""

    code: str
    """ISO 639-1 language code."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"\.(?P<code>[a-z][a-z])")
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Language(groups("code"))
    ]

    def __post_init__(self) -> None:
        """Verify that the language code is valid."""

        if self.code not in LANGUAGES:
            message: str = f"Unknown language code: `{self.code}`."
            raise ChronicleValueError(message, self)

    @classmethod
    def from_json(cls, code: str) -> Self:
        """Create language from JSON."""
        return cls(code)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Language):
            return NotImplemented
        return self.code == other.code

    def to_string(self) -> str:
        """Get English name of the language or return code."""

        if self.code in LANGUAGES:
            return LANGUAGES[self.code][0]

        return self.code

    def to_native(self) -> str:
        """Get native name of the language or return code."""

        if self.code in LANGUAGES:
            return LANGUAGES[self.code][1]

        return self.code

    def get_color(self) -> str:
        """Get color of the language."""
        return LANGUAGES[self.code][2]

    def to_command(self) -> str:
        """Get command representation of the language."""
        return f".{self.code}"

    def __hash__(self) -> int:
        return hash(self.code)


@dataclass
class Script(Value):
    """Script of a language."""

    code: str
    """Script code."""

    def get_language(self) -> Language | None:
        match self.code:
            case "arab":
                return Language("ar")
            case "deva":
                return Language("hi")
            case "hang":
                return Language("ko")
            case "hebr":
                return Language("he")
            case "kana":
                return Language("ja")

        msg = f"Unknown script code: `{self.code}`."
        raise ChronicleValueError(msg, self)


@dataclass
class Subject(Value):
    """Categorised subject."""

    subject: list[str]
    """Subject value: from most general to most specific.

    For example, `["language", "english"]` for English language,
    `["fiction", "mystery"]` for a mystery novels.
    """

    patterns: ClassVar[list[re.Pattern]] = [SUBJECT_PATTERN]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Subject(groups("subjects").split("/"))
    ]

    def is_language(self) -> bool:
        """Check if the subject is a language."""
        return self.subject[0] == "language"

    def is_script(self) -> bool:
        """Check if the subject is a script."""
        return self.subject[0] == "script"

    def get_language(self) -> Language | None:
        """Get language from the subject."""
        if self.is_language() and len(self.subject) > 1:
            return Language(self.subject[1])
        if self.is_script() and len(self.subject) > 1:
            return Script(self.subject[1]).get_language()
        return None

    def __hash__(self) -> int:
        return hash("/".join(self.subject))

    def to_string(self) -> str:
        """Get string representation of the subject, e.g. `~language/fr`."""
        return "~" + "/".join(self.subject)

    def to_command(self) -> str:
        """Get command representation, e.g. `~language/fr`."""
        return self.to_string()

    @classmethod
    def from_string(cls, string: str) -> Self:
        """Create subject from `~language/fr` or `/language/fr`.

        The latter form is used by importers.
        """
        return cls(string.lstrip("~/").split("/"))


WEEKDAYS: list[str] = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
"""Weekday names, as in date lines like `2026-01-01 Th`."""

_WEEKDAY: str = "|".join(WEEKDAYS)

MAX_MONTH_DAY: int = 31

RECURRENCE_PREFIX: str = "every:"
"""Prefix of recurrence of any event, e.g. `every: 1d`."""

RECURRENCE_PATTERN: re.Pattern = re.compile(
    r"(?P<count>[1-9]\d*)(?P<unit>[dwmy])"
    r"|workday"
    rf"|(?P<weekdays>(?:{_WEEKDAY})(?:,(?:{_WEEKDAY}))*)"
    r"|(?P<day>[1-9]\d?)(?P<suffix>st|nd|rd|th)"
)


def get_ordinal_suffix(number: int) -> str:
    """Get English ordinal suffix: `st` for 1, `nd` for 2, `th` for 11."""
    if number % 100 in {11, 12, 13}:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")


@dataclass
class Recurrence(Value):
    """How often a task or a planned event repeats: `every: <code>`.

    Codes: `1d`, `3d`, `2w`, `1m`, `1y` for every N days, weeks, months, or
    years; `workday` for every day from Monday to Friday; `Mo,We,Fr` for these
    weekdays; `13th` for this day of every month (the last day if the month is
    shorter).
    """

    code: str
    """Recurrence code, e.g. `3d`."""

    prefix: ClassVar[str | None] = RECURRENCE_PREFIX

    def __post_init__(self) -> None:
        """Verify the recurrence code."""
        message: str
        if not (match := RECURRENCE_PATTERN.fullmatch(self.code)):
            message = (
                f"Unknown recurrence `{self.code}`, examples: `1d`, `2w`, "
                "`1m`, `1y`, `workday`, `Mo,Fr`, `13th`."
            )
            raise ChronicleValueError(message)
        if weekdays := match.group("weekdays"):
            names: list[str] = weekdays.split(",")
            if len(set(names)) != len(names):
                message = f"Repeated weekday in recurrence `{self.code}`."
                raise ChronicleValueError(message)
        if day := match.group("day"):
            number: int = int(day)
            suffix: str = match.group("suffix")
            if number > MAX_MONTH_DAY or suffix != get_ordinal_suffix(number):
                message = f"Wrong day of month in recurrence `{self.code}`."
                raise ChronicleValueError(message)

    @classmethod
    def from_prefixed(cls, string: str) -> Self:
        """Create recurrence from the value after `every:`."""
        return cls(string)

    def to_command(self) -> str:
        return f"{RECURRENCE_PREFIX} {self.code}"


@dataclass
class Tags(Value):
    """Arbitrary user tag set, e.g. `!work` or `!major,fun`."""

    tags: set[str]
    """Tag values."""

    patterns: ClassVar[list[re.Pattern]] = [re.compile(r"!([0-9a-z_,-]+)")]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: set(groups(1).split(","))
    ]

    @staticmethod
    def format(values: set[str]) -> str:
        """Get command representation, e.g. `!fiction,favorite`."""
        return "!" + ",".join(sorted(values))


@dataclass
class ProgrammingLanguage(Value):
    """Programming language, e.g. `python`, `cpp`, `go`.

    For identifies it's peferrable to use GitHub Linguist scheme. See
    https://github.com/github-linguist/linguist/blob/main/lib/linguist/languages.yml.
    """

    code: str
    """Programming language identifier."""

    patterns: ClassVar[list[re.Pattern]] = [re.compile(r"\.(?P<code>[a-z]+)")]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: ProgrammingLanguage(groups("code"))
    ]

    def to_command(self) -> str:
        """Get command representation, e.g. `.py`."""
        return f".{self.code}"


OSM_PATTERN: re.Pattern = re.compile(
    r"(?P<type>[a-z]+)/(?P<id>\d+)/(?P<version>\d+)"
)


@dataclass
class OSM(Value):
    """OpenStreetMap object.

    URL of the object is
    `https://www.openstreetmap.org/<type>/<id>/history/<version>`.
    """

    type: str
    """OpenStreetMap object type."""

    id: int
    """OpenStreetMap object identifier."""

    version: int
    """OpenStreetMap object version."""

    prefix: ClassVar[str | None] = "osm:"

    @classmethod
    def from_prefixed(cls, string: str) -> Self:
        """Create from `<type>/<id>/<version>`, e.g. `way/123/4`."""
        if not (match := OSM_PATTERN.fullmatch(string)):
            message: str = f"Unknown OpenStreetMap object: `{string}`."
            raise ChronicleValueError(message)
        return cls(
            type=match.group("type"),
            id=int(match.group("id")),
            version=int(match.group("version")),
        )

    def to_command(self) -> str:
        return f"osm: {self.type}/{self.id}/{self.version}"


@dataclass
class Date(Value):
    """Date."""

    day: int
    """Day of the month."""

    month: int
    """Month of the year."""

    year: int | None = None
    """Year."""

    patterns: ClassVar[list[re.Pattern]] = [
        # `YYYY-MM-DD`, `MM-DD` (without year), or legacy `-MM-DD`.
        re.compile(r"(?:(?P<y>\d{4})-|-)?(?P<m>\d{2})-(?P<d>\d{2})")
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Date(
            day=int(groups("d")),
            month=int(groups("m")),
            year=int(groups("y")) if groups("y") else None,
        )
    ]

    def to_string(self) -> str:
        """Get string representation: `YYYY-MM-DD` or `MM-DD`."""
        month_day: str = f"{self.month:02d}-{self.day:02d}"
        return f"{self.year:04d}-{month_day}" if self.year else month_day

    def to_command(self) -> str:
        """Get command representation: `YYYY-MM-DD` or `MM-DD`."""
        return self.to_string()


@dataclass
class Interval(Value):
    """Time interval in seconds, e.g. `09:00/09:30` or `00:00/45:00`."""

    start: Timedelta | None = None
    """Start of the interval."""

    end: Timedelta | None = None
    """End of the interval."""

    patterns: ClassVar[list[re.Pattern]] = [INTERVAL_PATTERN]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Interval().from_json(groups(0))
    ]

    @classmethod
    def from_json(cls, string: str) -> "Interval":
        start, end = string.split("/")
        return cls(
            start=Timedelta.from_code(start), end=Timedelta.from_code(end)
        )

    def to_json(self) -> str:
        return (
            (self.start.to_json() if self.start is not None else "")
            + ("/" if self.start is not None or self.end is not None else "")
            + (self.end.to_json() if self.end is not None else "")
        )

    def to_string(self) -> str:
        return self.to_json()

    def to_command(self) -> str:
        return self.to_json()

    def get_duration(self) -> float:
        if self.start is None or self.end is None:
            return 0.0
        return (self.end - self.start).total_seconds()


@dataclass
class Cost(Value):
    """Cost, price in some currency."""

    value: float
    """Cost value."""

    currency: str
    """Currency code, e.g. `usd` for United States Dollar."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<v>\d+(\.\d*)?)(?P<c>[a-z][a-z][a-z])")
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Cost(value=float(groups("v")), currency=groups("c"))
    ]

    def to_command(self) -> str:
        """Get command representation, e.g. `15usd`."""
        return f"{_num(self.value)}{self.currency}"


@dataclass
class Distance(Value):
    """Distance in meters."""

    value: float
    """Distance value."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<v>\d+(\.\d+)?)cm"),
        re.compile(r"(?P<v>\d+(\.\d+)?)m"),
        re.compile(r"(?P<v>\d+(\.\d+)?)km"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: float(groups("v")) / 100.0,
        lambda groups: float(groups("v")),
        lambda groups: float(groups("v")) * 1000.0,
    ]

    @staticmethod
    def format(value: float) -> str:
        """Get command representation in meters, e.g. `5200m`."""
        return f"{_num(value)}m"


@dataclass
class Float(Value):
    """Float value."""

    value: float
    """Value."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<v>\d+(\.\d+)?)"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: float(groups("v")),
    ]


@dataclass
class Speed(Value):
    """Speed in kilometers per hour."""

    value: float
    """Speed value in km/h."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<v>\d+(\.\d+)?)km/h"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: float(groups("v")),
    ]

    @staticmethod
    def format(value: float) -> str:
        """Get command representation, e.g. `12km/h`."""
        return f"{_num(value)}km/h"


@dataclass
class Pace(Value):
    """Pace in seconds per kilometer, encoded as `MM:SS/km`."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(rf"({DELTA_PATTERN_TEXT})/km"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Timedelta.from_code(groups(1)),
    ]

    @staticmethod
    def format(value: Timedelta) -> str:
        """Get command representation, e.g. `5:13/km`."""
        return f"{value.to_command()}/km"


@dataclass
class Kilocalories(Value):
    """Kilocalories."""

    value: float
    """Value in kilocalories."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<v>\d+(\.\d+)?)kcal")
    ]
    extractors: ClassVar[list[Callable]] = [lambda groups: float(groups("v"))]

    @staticmethod
    def format(value: float) -> str:
        """Get command representation, e.g. `79kcal`."""
        return f"{_num(value)}kcal"


@dataclass
class Carbohydrates(Value):
    """Carbohydrates in grams."""

    value: float
    prefix: ClassVar[str | None] = "carbs:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Protein(Value):
    """Protein in grams."""

    value: float
    prefix: ClassVar[str | None] = "protein:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Fat(Value):
    """Fat in grams."""

    value: float
    prefix: ClassVar[str | None] = "fat:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class SaturatedFat(Value):
    """Saturated fat in grams."""

    value: float
    prefix: ClassVar[str | None] = "saturated_fat:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class DairySaturatedFat(Value):
    """Dairy saturated fat in grams."""

    value: float
    prefix: ClassVar[str | None] = "dairy_saturated_fat:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Fiber(Value):
    """Dietary fiber in grams."""

    value: float
    prefix: ClassVar[str | None] = "fiber:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Sugar(Value):
    """Total sugar in grams."""

    value: float
    prefix: ClassVar[str | None] = "sugar:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class AddedSugar(Value):
    """Added sugar in grams."""

    value: float
    prefix: ClassVar[str | None] = "added_sugar:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Omega3(Value):
    """Omega-3 fatty acids in grams."""

    value: float
    prefix: ClassVar[str | None] = "omega3:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Calcium(Value):
    """Calcium in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "ca:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Iron(Value):
    """Iron in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "fe:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class VitaminD(Value):
    """Vitamin D in international units (IU)."""

    value: float
    prefix: ClassVar[str | None] = "vitamin_d:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Magnesium(Value):
    """Magnesium in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "mg:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Zinc(Value):
    """Zinc in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "zn:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Potassium(Value):
    """Potassium in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "k:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Sodium(Value):
    """Sodium in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "na:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class VitaminC(Value):
    """Vitamin C in milligrams."""

    value: float
    prefix: ClassVar[str | None] = "vitamin_c:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class VitaminB12(Value):
    """Vitamin B12 in micrograms."""

    value: float
    prefix: ClassVar[str | None] = "vitamin_b12:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Alcohol(Value):
    """Pure alcohol (ethanol) in grams."""

    value: float
    prefix: ClassVar[str | None] = "alcohol:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


KILO: int = 1000


@dataclass
class Weight(Value):
    """Weight in grams."""

    value: float
    """Weight in grams."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(\d+(?:\.\d+)?)kg"),
        re.compile(r"(\d+(?:\.\d+)?)g"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Weight(float(groups(1)) * KILO),
        lambda groups: Weight(float(groups(1))),
    ]

    def to_command(self) -> str:
        if self.value >= KILO:
            return f"{self.value / KILO:g}kg"
        return f"{self.value:g}g"


@dataclass
class Liquid(Value):
    """Liquid volume in milliliters."""

    value: float
    """Volume value in milliliters."""

    prefix: ClassVar[str | None] = "liquid:"

    def to_command(self) -> str:
        return f"{self.prefix} {self.value:g}"


@dataclass
class Season(Value):
    """Season number."""

    number: int
    """Season number."""

    patterns: ClassVar[list[re.Pattern]] = [re.compile(r"[Ss](\d+)")]
    extractors: ClassVar[list[Callable]] = [lambda groups: int(groups(1))]

    @staticmethod
    def format(value: int) -> str:
        """Get command representation, e.g. `s2`."""
        return f"s{value}"


@dataclass
class Episode(Value):
    """Episode number or name.

    Numbered episode is written as `e5`, named one as `episode: Pilot`.
    """

    episode_id: int | str
    """Episode identifier.

    Sometimes it's not a number, but a string."""

    prefix: ClassVar[str | None] = "episode:"
    patterns: ClassVar[list[re.Pattern]] = [re.compile(r"[Ee](\d+)")]
    extractors: ClassVar[list[Callable]] = [lambda groups: groups(1)]

    @staticmethod
    def format(value: str) -> str:
        """Get command representation, e.g. `e5` or `episode: Pilot`."""
        if str(value).isdigit():
            return f"e{value}"
        return f"episode: {value}"


VOLUME_SUFFIXES: dict[str, str] = {
    "pages": "p",
    "percent": "%",
    "words": "w",
    "four_inches_pages": "fip",
    "screens": "scr",
    "slides": "sl",
    "lines": "ln",
    "x_three_pages": "x3p",
}
"""Command suffixes of volume measures."""

VOLUME_MEASURES: dict[str, str] = {v: k for k, v in VOLUME_SUFFIXES.items()}
"""Volume measures by their command suffixes."""


def _num(value: float | None) -> str:
    """Get compact command representation of a number: `5` or `5.5`."""
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return str(value)


@dataclass
class Volume(Value):
    """Partial volume of some object, e.g. book: `120/140p` or `30%`."""

    value: float | None = None
    """Current volume value, e.g. how many pages have been read."""

    from_: float | None = None
    """Start volume value, e.g. starting page of the reading session."""

    to_: float | None = None
    """End volume value, e.g. ending page of the reading session."""

    of: float | None = None
    """The volume of the whole object.

    If `from_` and `to_` are in percent, `of` should equal 100.
    """

    measure: str | None = None
    """Measure of the volume.

    There are two special values for `measure`: `pages` and `percent`. Pages are
    defined as approximatelly 2000 characters chunks of text. Percent is the
    percentage of the whole object. Users however can define their own measure,
    e.g. `screens` or `slides`, in that case `of` should be set.
    """

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(
            r"(?P<from>\d+(\.\d*)?)/(?P<to>\d+(\.\d*)?)/(?P<of>\d+(\.\d*)?)"
        ),
        re.compile(r"(?P<from>\d+(\.\d*)?)/(?P<to>\d+(\.\d*)?)%"),
        re.compile(r"(?P<from>\d+(\.\d*)?)/(?P<to>\d+(\.\d*)?)p"),
        re.compile(
            r"(?P<from>\d+(\.\d*)?)/(?P<to>\d+(\.\d*)?)/(?P<of>\d+(\.\d*)?)p"
        ),
        re.compile(r"(?P<value>\d+(\.\d*)?)/(?P<of>\d+(\.\d*)?)"),
        re.compile(r"(?P<value>\d+(\.\d*)?)%"),
        re.compile(r"(?P<value>\d+(\.\d*)?)p"),
        re.compile(r"(?P<value>\d+(\.\d*)?)w"),
        re.compile(
            r"(?P<from>\d+(\.\d*)?)/(?P<to>\d+(\.\d*)?)"
            r"(/(?P<of>\d+(\.\d*)?))?(?P<suffix>fip|scr|sl|ln|x3p|w)"
        ),
        re.compile(r"(?P<value>\d+(\.\d*)?)(?P<suffix>fip|scr|sl|ln|x3p)"),
    ]

    extractors: ClassVar[list[Callable]] = [
        lambda groups: Volume(
            from_=float(groups("from")),
            to_=float(groups("to")),
            of=float(groups("of")),
        ),
        lambda groups: Volume(
            from_=float(groups("from")),
            to_=float(groups("to")),
            of=100.0,
            measure="percent",
        ),
        lambda groups: Volume(
            from_=float(groups("from")),
            to_=float(groups("to")),
            measure="pages",
        ),
        lambda groups: Volume(
            from_=float(groups("from")),
            to_=float(groups("to")),
            of=float(groups("of")),
            measure="pages",
        ),
        lambda groups: Volume(
            value=float(groups("value")), of=float(groups("of"))
        ),
        lambda groups: Volume(value=float(groups("value")), measure="percent"),
        lambda groups: Volume(value=float(groups("value")), measure="pages"),
        lambda groups: Volume(value=float(groups("value")), measure="words"),
        lambda groups: Volume(
            from_=float(groups("from")),
            to_=float(groups("to")),
            of=float(groups("of")) if groups("of") else None,
            measure=VOLUME_MEASURES[groups("suffix")],
        ),
        lambda groups: Volume(
            value=float(groups("value")),
            measure=VOLUME_MEASURES[groups("suffix")],
        ),
    ]

    def __hash__(self) -> int:
        return hash(self.to_string())

    def __post_init__(self) -> None:
        if self.measure == "percent":
            self.of = 100.0

    def verify(self) -> None:
        """Raise an error if the volume value is incorrect."""

        message: str
        if self.from_ and self.to_ and self.from_ > self.to_:
            message = (
                "Start value should be less than end value, not "
                f"`{self.from_}` > `{self.to_}`."
            )
            raise ChronicleValueError(message, self)
        if self.measure == "percent" and self.of != MAX_PERCENT:
            message = f"Maximum should be 100%, not `{self.of}`."
            raise ChronicleValueError(message, self)
        if (
            self.measure == "percent"
            and self.from_
            and (self.from_ < 0.0 or self.from_ > MAX_PERCENT)
        ):
            message = f"From should be in range 0–100%, not `{self.from_}`."
            raise ChronicleValueError(message, self)
        if (
            self.measure == "percent"
            and self.to_
            and (self.to_ < 0.0 or self.to_ > MAX_PERCENT)
        ):
            message = f"To should be in range 0–100%, not `{self.to_}`."
            raise ChronicleValueError(message, self)

    def get_ratio(self) -> float | None:
        """Get ratio of the volume relative to the whole object.

        E.g. for reading session of 20 pages of a 400-page book, the ratio is
        20/400 = 0.05.
        """

        if self.to_ is not None and self.from_ is not None and self.of:
            return (self.to_ - self.from_) / self.of

        return None

    def to_command(self) -> str:
        """Get command representation, e.g. `10/20p` or `10/20/300fip`.

        :raises ChronicleValueError: if the volume cannot be represented
        """
        message: str
        has_range: bool = self.from_ is not None and self.to_ is not None

        if self.measure is None:
            if has_range and self.of:
                return f"{_num(self.from_)}/{_num(self.to_)}/{_num(self.of)}"
            if self.value is not None and self.of:
                return f"{_num(self.value)}/{_num(self.of)}"
            message = f"Cannot represent volume `{self}` without measure."
            raise ChronicleValueError(message, self)

        suffix: str | None = VOLUME_SUFFIXES.get(self.measure)
        if suffix is None:
            message = f"Unknown volume measure `{self.measure}`."
            raise ChronicleValueError(message, self)

        # Percent volume always has `of` equal to 100, it is implied.
        of: float | None = None if self.measure == "percent" else self.of

        if has_range and self.value is None:
            if of is not None:
                return f"{_num(self.from_)}/{_num(self.to_)}/{_num(of)}{suffix}"
            return f"{_num(self.from_)}/{_num(self.to_)}{suffix}"

        if (
            self.value is not None
            and not has_range
            and of is None
            and self.from_ is None
            and self.to_ is None
        ):
            return f"{_num(self.value)}{suffix}"

        message = f"Cannot represent volume `{self}`."
        raise ChronicleValueError(message, self)

    def to_string(self) -> str:
        match self.measure:
            case "pages":
                return (
                    f"{self.value} pages"
                    if self.value
                    else f"{self.from_}–{self.to_} pages"
                )
            case "percent":
                return (
                    f"{self.value}%"
                    if self.value
                    else f"{self.from_:.1f}–{self.to_:.1f}%"
                )

        return (
            f"{self.from_}–{self.to_} of {self.of}"
            if self.of
            else f"{self.from_}–{self.to_}"
        )


@dataclass
class AudiobookVolume(Value):
    """Partial volume of an audiobook, e.g. `0/13%`."""

    from_: float | None = None
    """Interval start."""

    to_: float | None = None
    """Interval end."""

    measure: Literal["percent", "seconds"] | None = None
    """Measure of the volume: percents or seconds."""

    of: float | None = None
    """The value of the whole object.

    If `from_` and `to_` are in percent, `of` should equal 100.
    """

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<from>\d+(\.\d*)?)/(?P<to>\d+(\.\d*)?)%")
    ]

    extractors: ClassVar[list[Callable]] = [
        lambda groups: AudiobookVolume(
            from_=float(groups("from")),
            to_=float(groups("to")),
            measure="percent",
            of=100.0,
        )
    ]

    def __hash__(self) -> int:
        return hash(self.to_string())

    def get_ratio(self) -> float:
        """Get ratio of the volume relative to the whole object.

        E.g. for reading session of 30 minutes of a 2 hour audiobook, the ratio
        is 30/120 = 0.25.
        """

        if self.to_ is not None and self.from_ is not None:
            return (self.to_ - self.from_) / 100.0

        message: str = "`from_` and `to_` should be set."
        raise ChronicleValueError(message, self)

    def to_command(self) -> str:
        match self.measure:
            case "percent":
                return f"{_num(self.from_)}/{_num(self.to_)}%"
            case "seconds":
                return f"{_num(self.from_)}/{_num(self.to_)}s"
        message: str = f"Unknown measure `{self.measure}`."
        raise ChronicleValueError(message, self)

    def to_string(self) -> str:
        match self.measure:
            case "percent":
                return f"{self.from_}–{self.to_}%"
            case "seconds":
                return f"{self.from_}–{self.to_}s"
        message: str = f"Unknown measure `{self.measure}`."
        raise ChronicleValueError(message, self)


@dataclass
class Integers(Value):
    """List of integers."""

    values: list[int]
    """Integers."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(\d+)(,(\d+))*"),
        re.compile(r"\d+x\d+"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: [int(group) for group in groups(0).split(",")],
        lambda groups: (
            int(groups(0).split("x")[0]) * [int(groups(0).split("x")[1])]
        ),
    ]

    @staticmethod
    def format(values: list[int]) -> str:
        """Get command representation, e.g. `10,12,8`."""
        return ",".join(str(int(x)) for x in values)


@dataclass
class Durations(Value):
    """List of durations, e.g. hold times of plank sets.

    Supported forms: `0:45,0:50,1:00` and `3x1:00`. Plain integers (`30,40`,
    `3x30`) are treated as seconds for backward compatibility.
    """

    values: list[timedelta]
    """Durations."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(rf"\d+x{DELTA_PATTERN_TEXT}"),
        re.compile(rf"{DELTA_PATTERN_TEXT}(,{DELTA_PATTERN_TEXT})*"),
        re.compile(r"\d+x\d+"),
        re.compile(r"\d+(,\d+)*"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: (
            int(groups(0).split("x")[0])
            * [parse_delta(groups(0).split("x")[1])]
        ),
        lambda groups: [parse_delta(x) for x in groups(0).split(",")],
        lambda groups: (
            int(groups(0).split("x")[0])
            * [timedelta(seconds=int(groups(0).split("x")[1]))]
        ),
        lambda groups: [
            timedelta(seconds=int(x)) for x in groups(0).split(",")
        ],
    ]

    @staticmethod
    def format(values: list[timedelta]) -> str:
        """Get command representation, e.g. `3x1:00` or `0:45,0:50`."""

        def format_one(delta: timedelta) -> str:
            minutes, seconds = divmod(int(delta.total_seconds()), 60)
            hours, minutes = divmod(minutes, 60)
            if hours:
                return f"{hours}:{minutes:02}:{seconds:02}"
            return f"{minutes}:{seconds:02}"

        if len(values) > 1 and len(set(values)) == 1:
            return f"{len(values)}x{format_one(values[0])}"
        return ",".join(format_one(x) for x in values)


@dataclass
class Mass(Value):
    """Body mass in kilograms."""

    value: float
    """Mass in kilograms."""

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"(?P<v>\d+(\.\d+)?)kg"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: Mass(float(groups("v"))),
    ]

    def to_command(self) -> str:
        """Get command representation, e.g. `54.3kg`."""
        return f"{_num(self.value)}kg"


@dataclass
class Weights(Value):
    """List of weights in kilograms."""

    values: list[float]
    """Weights in kilograms."""

    LBS_TO_KG: ClassVar[float] = 0.453592

    patterns: ClassVar[list[re.Pattern]] = [
        re.compile(r"((-?\d+(\.\d+)?)kg)(,(-?\d+(\.\d+)?)kg)*"),
        re.compile(r"(\d+)x(\d+(\.\d+)?)kg"),
        re.compile(r"((-?\d+(\.\d+)?)lbs)(,(-?\d+(\.\d+)?)lbs)*"),
        re.compile(r"(\d+)x(\d+(\.\d+)?)lbs"),
        re.compile(r"((-?\d+(\.\d+)?)lb)(,(-?\d+(\.\d+)?)lb)*"),
        re.compile(r"(\d+)x(\d+(\.\d+)?)lb"),
    ]
    extractors: ClassVar[list[Callable]] = [
        lambda groups: [
            float(group.removesuffix("kg")) for group in groups(0).split(",")
        ],
        lambda groups: (
            int(groups(0).split("x")[0])
            * [float(groups(0).split("x")[1].removesuffix("kg"))]
        ),
        lambda groups: [
            float(group.removesuffix("lbs")) * Weights.LBS_TO_KG
            for group in groups(0).split(",")
        ],
        lambda groups: (
            int(groups(0).split("x")[0])
            * [
                float(groups(0).split("x")[1].removesuffix("lbs"))
                * Weights.LBS_TO_KG
            ]
        ),
        lambda groups: [
            float(group.removesuffix("lb")) * Weights.LBS_TO_KG
            for group in groups(0).split(",")
        ],
        lambda groups: (
            int(groups(0).split("x")[0])
            * [
                float(groups(0).split("x")[1].removesuffix("lb"))
                * Weights.LBS_TO_KG
            ]
        ),
    ]

    @staticmethod
    def format(values: list[float]) -> str:
        """Get command representation, e.g. `8kg,10kg`."""
        return ",".join(f"{_num(x)}kg" for x in values)
