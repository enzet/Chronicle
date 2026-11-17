"""Importer for old Chronicle format.

Old Chronicle format consists of three JSON files:

  - time line: list of records with `type`, time (`begin`, `end`, or
    `middle`), and arbitrary type-specific keys;
  - movies: list of watched movies and episodes with dates;
  - podcasts: list of podcasts and listening sessions.

Every record is converted into one or more events.  Keys that have
corresponding event or object fields are converted into them, all other keys
are kept in the event comment, so no information is lost.  Objects (books,
videos, places, etc.) are reused if they are already declared, otherwise new
objects are created.

Imported events and created objects may be written into Chronicle files (see
`chronicle.writer`), so that parsing these files gives the same events.
"""

import argparse
import json
import logging
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, override

from chronicle.argument import Arguments
from chronicle.errors import ChronicleError
from chronicle.event.art import (
    ConcertEvent,
    DrawEvent,
    ListenAudiobookEvent,
    ListenLectureEvent,
    ListenMusicEvent,
    ListenPodcastEvent,
    ReadEvent,
    WatchEvent,
)
from chronicle.event.common import (
    AppointmentEvent,
    CallEvent,
    CleanEvent,
    CookEvent,
    CutEvent,
    DiscussEvent,
    DoEvent,
    DrinkEvent,
    EatEvent,
    HeartRateEvent,
    InBedEvent,
    IronEvent,
    LearnEvent,
    MedicationEvent,
    PainEvent,
    PayEvent,
    PlayEvent,
    ProgramEvent,
    ResearchEvent,
    ReviewEvent,
    ShaveEvent,
    SiteDefectsEvent,
    SitEvent,
    SleepEvent,
    TemperatureEvent,
    VomitEvent,
    VoteEvent,
    WeightEvent,
    WriteEvent,
)
from chronicle.event.core import Event
from chronicle.event.place import (
    AirportEvent,
    ApartmentEvent,
    BankEvent,
    BarEvent,
    CafeEvent,
    CanteenEvent,
    ChurchEvent,
    ClinicEvent,
    ClubEvent,
    GovernmentEvent,
    HomeEvent,
    HostelEvent,
    InstituteEvent,
    MuseumEvent,
    OfficeEvent,
    PharmacyEvent,
    PlaceEvent,
    PortEvent,
    ShopEvent,
    ShoppingMallEvent,
    SportCenterEvent,
    TrainStationEvent,
)
from chronicle.event.sport import (
    BurpeeEvent,
    ChinUpsEvent,
    CyclingEvent,
    DumbbellBendEvent,
    DumbbellUpEvent,
    ExerciseEvent,
    HandGripsEvent,
    HighPlankEvent,
    HikeEvent,
    JumpingJacksEvent,
    LungesEvent,
    MountainClimbersEvent,
    MoveEvent,
    PlankEvent,
    PushUpsEvent,
    RomanChairEvent,
    RunEvent,
    SitUpsEvent,
    SportEvent,
    SquatJumpsEvent,
    SquatsEvent,
    StarJumpsEvent,
    StretchEvent,
    TimeExerciseEvent,
    WalkEvent,
    WarmUpEvent,
)
from chronicle.event.transport import (
    BusEvent,
    CarEvent,
    FlightEvent,
    MetroEvent,
    TaxiEvent,
    TrainEvent,
    TransportEvent,
    WaterTaxiEvent,
)
from chronicle.harvest.core import Importer, ImportManager
from chronicle.objects.core import (
    Airport,
    Audiobook,
    Book,
    Dish,
    Drink,
    Object,
    Objects,
    Person,
    Place,
    Podcast,
    Project,
    Service,
    Station,
    Video,
)
from chronicle.time import Moment, Time, Timedelta, parse_delta
from chronicle.timeline import Timeline
from chronicle.value import (
    LANGUAGES,
    AudiobookVolume,
    Cost,
    Interval,
    Language,
    Mass,
    ProgrammingLanguage,
    Subject,
    Volume,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)

OLD_TIME_FORMAT: str = "%d.%m.%Y %H:%M"
OLD_DATE_FORMAT: str = "%d.%m.%Y"

AMBIGUOUS_TYPES: set[str] = {".program", "run__", "tracking", "trade_center"}
"""Record types that are converted into events of other types.

Original type is kept in the comment, since its meaning is not clear.
"""

SKIP_MARKER: str = "_"
"""Value of the `_` key marking a record duplicated in other records."""

CYRILLIC: dict[str, str] = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        [
            "a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l",
            "m", "n", "o", "p", "r", "s", "t", "u", "f", "kh", "ts", "ch",
            "sh", "shch", "", "y", "", "e", "yu", "ya",
        ],
        strict=True,
    )
)  # fmt: skip
"""Transliteration of Cyrillic letters for object identifiers."""

PROGRAMMING_LANGUAGES: dict[str, str] = {"c++": "cpp", "python": "py"}
"""Programming language codes, other languages are lowercased names."""

LANGUAGE_NAMES: dict[str, str] = {
    "russian": "ru",
    "english": "en",
    "french": "fr",
    "german": "de",
    "russian sign language": "rsl",
}
"""Natural language codes by their English names."""


MAX_ID_LENGTH: int = 32
"""Maximum length of created object identifiers."""


def slugify(text: str) -> str:
    """Convert text into an object identifier, e.g. `Майор Гром` → `mayor_grom`.

    Identifier contains only Latin letters, digits, and underscores.
    """
    result: str = "".join(CYRILLIC.get(x, x) for x in text.lower())
    # Remove diacritics: `Astérix` → `asterix`.
    result = "".join(
        x
        for x in unicodedata.normalize("NFKD", result)
        if not unicodedata.combining(x)
    )
    result = re.sub(r"[^a-z0-9]+", "_", result).strip("_")
    if len(result) > MAX_ID_LENGTH:
        # Cut at the word boundary.
        result = result[: MAX_ID_LENGTH + 1].rsplit("_", 1)[0]
    return result


def normalize_name(name: str) -> str:
    """Normalize object name for comparison, e.g. composed and decomposed ö."""
    return unicodedata.normalize("NFC", name).casefold()


def parse_moment(text: str) -> Moment:
    """Parse moment in old format, e.g. `21.09.2016 23:31`.

    Seconds are not specified, the same way as in Chronicle time format.
    """
    moment: datetime = datetime.strptime(text, OLD_TIME_FORMAT)
    return Moment(
        moment.year, moment.month, moment.day, moment.hour, moment.minute
    )


def get_language(value: Any) -> Language | None:
    """Get natural language by its code or English name, if it is known."""
    if not isinstance(value, str):
        return None
    code: str = LANGUAGE_NAMES.get(value.lower(), value)
    if code not in LANGUAGES:
        return None
    return Language(code)


def get_programming_language(value: Any) -> ProgrammingLanguage | None:
    """Get programming language by its name, e.g. `C++` → `cpp`."""
    if not isinstance(value, str):
        return None
    code: str = value.lower()
    code = PROGRAMMING_LANGUAGES.get(code, code)
    if not re.fullmatch(r"[a-z]+", code):
        return None
    return ProgrammingLanguage(code)


def get_subject(value: Any) -> Subject | None:
    """Get subject of learning or reading.

    E.g. `fr` → `/language/fr`, `de_grammar` → `/language/de/grammar`,
    `Go` → `/programming/go`.
    """
    if not isinstance(value, str) or not value:
        return None
    if language := get_language(value):
        return Subject(["language", language.code])
    if value == "languages":
        return Subject(["language"])
    if value == "Go":
        return Subject(["programming", "go"])
    parts: list[str] = value.split("_", maxsplit=1)
    if parts[0] in LANGUAGES and len(parts) == 2:  # noqa: PLR2004
        return Subject(["language", parts[0], slugify(parts[1])])
    if not (slug := slugify(value)):
        return None
    return Subject([slug])


def to_text(value: Any) -> str:
    """Convert JSON value into text, lists are joined with commas.

    Whitespace is normalized: Chronicle commands are split by spaces.
    """
    if isinstance(value, list):
        return ", ".join(to_text(x) for x in value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return re.sub(r"\s+", " ", str(value)).strip()


def is_safe_text(arguments: Arguments, text: str) -> bool:
    """Check whether text may be written as an argument value as is.

    Text is not safe if some of its words would be parsed as other arguments
    (e.g. `at` is a prefix of a place argument, `12.5` is a dose value) or as
    a comment start.
    """
    for word in text.split(" "):
        if word in ("", "--"):
            return False
        for argument in arguments.arguments:
            if argument.prefix == word:
                return False
            if argument.patterns and any(
                pattern.fullmatch(word) for pattern in argument.patterns
            ):
                return False
    return True


def to_number(value: Any) -> float | None:
    """Convert JSON number value into float, if it is a number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and re.fullmatch(r"\d+(\.\d+)?", value):
        return float(value)
    return None


def to_delta(value: Any) -> Timedelta | None:
    """Convert time delta in old format, e.g. `0:38:26`, if it is valid."""
    if not isinstance(value, str):
        return None
    try:
        return Timedelta(parse_delta(value))
    except (ChronicleError, ValueError, Exception):
        return None


def format_comment_value(value: Any) -> str:
    """Get text representation of a JSON value for an event comment."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


class _Entry:
    """Old record with tracking of used keys."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data: dict[str, Any] = dict(data)
        self.comments: list[str] = []
        """Additional comments to put before unused keys."""

    def pop(self, key: str, default: Any = None) -> Any:
        """Get value and mark the key as used."""
        return self.data.pop(key, default)

    def pop_first(self, *keys: str) -> Any:
        """Get the first non-empty value of the keys and mark it as used."""
        for key in keys:
            value: Any = self.data.get(key)
            if value is not None and value not in ("", []):
                return self.data.pop(key)
        return None

    def get(self, key: str, default: Any = None) -> Any:
        """Get value without marking the key as used."""
        return self.data.get(key, default)

    def __contains__(self, key: str) -> bool:
        return key in self.data

    def get_comment(self) -> str | None:
        """Get comment containing all unused keys and additional comments.

        Main unnamed value `_` and comments are written as is, other values
        are written as `key: value`.  Empty values are skipped.
        """
        parts: list[str] = list(self.comments)
        for key, value in self.data.items():
            if value is None or value in ("", []):
                continue
            if key in ("_", "comment"):
                parts.append(to_text(value))
            else:
                parts.append(f"{key}: {format_comment_value(value)}")
        comment: str = "; ".join(parts)
        comment = re.sub(r"\s+", " ", comment).strip()
        return comment or None


class _Registry:
    """Finder and creator of objects for old records."""

    def __init__(self, objects: Objects) -> None:
        self.objects: Objects = objects
        self.created: dict[str, Object] = {}
        """Objects created during import, by identifier."""

        self._by_name: dict[tuple[type, str], Object] = {}
        for id_, object_ in objects.objects.items():
            # Objects created from text inside events (e.g. `watch Dark`) are
            # not declared and cannot be referenced.
            if id_ == object_.id and not id_.startswith("CHRONICLE_DEFAULT_"):
                self._index(object_)

    @staticmethod
    def get_name(object_: Object) -> str | None:
        """Get title or name of an object."""
        if isinstance(object_, Audiobook):
            return object_.book.title if object_.book else None
        name: Any = getattr(object_, "title", None) or getattr(
            object_, "name", None
        )
        return name if isinstance(name, str) else None

    def _index(self, object_: Object) -> None:
        if name := self.get_name(object_):
            for class_ in type(object_).__mro__:
                if class_ is object:
                    break
                self._by_name.setdefault(
                    (class_, normalize_name(name)), object_
                )

    def find(
        self, class_: type[Object], name: str, *, match_id: bool = False
    ) -> Object | None:
        """Find an object of the class by its name or title.

        :param match_id: also find objects with identifier corresponding to the
            name, e.g. `@evn` for `EVN`
        """
        if match_id:
            for id_ in (name, name.lower(), slugify(name)):
                found: Object | None = self.objects.objects.get(id_)
                if isinstance(found, class_) and found.id == id_:
                    return found
        return self._by_name.get((class_, normalize_name(name)))

    def create(self, class_: type[Object], label: str, **fields: Any) -> Object:
        """Create and register a new object with unique identifier.

        :param label: text to create identifier from
        """
        for key in ("title", "name"):
            if isinstance(fields.get(key), str):
                text: str = to_text(fields[key]).replace(" -- ", " — ")
                if not is_safe_text(class_.arguments, text):
                    logger.warning("Unsafe %s `%s` of %s.", key, text, class_)
                fields[key] = text
        base: str = slugify(label) or class_.__name__.lower()
        id_: str = base
        index: int = 2
        while id_ in self.objects.objects:
            id_ = f"{base}_{index}"
            index += 1
        object_: Object = class_(id_, **fields)
        self.objects.set_object(id_, object_)
        self.created[id_] = object_
        self._index(object_)
        return object_

    def get(
        self,
        class_: type[Object],
        name: str,
        *,
        match_id: bool = False,
        **fields: Any,
    ) -> Object:
        """Find an object or create a new one."""
        if found := self.find(class_, name, match_id=match_id):
            return found
        if "name" not in fields and "title" not in fields:
            if "title" in class_.__dataclass_fields__:
                fields["title"] = name
            else:
                fields["name"] = name
        return self.create(class_, name, **fields)

    def get_service(self, name: str) -> Service:
        """Get service by its name or identifier, e.g. `@netflix`."""
        service: Object = self.get(
            Service, name.removeprefix("@"), match_id=True
        )
        assert isinstance(service, Service)
        return service

    def get_place(
        self, name: str, class_: type[Place] = Place, **fields: Any
    ) -> Place:
        """Get place by its name or identifier, e.g. `home`."""
        place: Object = self.get(class_, name, match_id=True, **fields)
        assert isinstance(place, Place)
        return place

    def get_book(self, title: str, language: Language | None) -> Book:
        """Get book by its title."""
        book: Object = self.get(Book, title, language=language)
        assert isinstance(book, Book)
        return book


@dataclass
class ImportResult:
    """Events, objects, and notes created by an old format importer."""

    events: list[Event] = field(default_factory=list)
    """Imported events."""

    objects: dict[str, Object] = field(default_factory=dict)
    """Objects created during the import."""

    notes: list[str] = field(default_factory=list)
    """Records that cannot be converted into events, e.g. without date."""

    skipped: int = 0
    """Number of records skipped as duplicates of other records."""

    commented_keys: Counter = field(default_factory=Counter)
    """Number of uses of each `type.key` that was put into comments."""


Handler = Callable[[_Entry, Time], list[Event]]


class _OldImporter(Importer):
    """Base class for old format importers."""

    def __init__(self, file_path: Path) -> None:
        self.file_path: Path = file_path
        self.result: ImportResult = ImportResult()
        self.registry: _Registry
        self.data: Any = None

    def load(self) -> Any:
        """Load JSON data."""
        with self.file_path.open(encoding="utf-8") as input_file:
            return json.load(input_file)

    @override
    def import_data(self, timeline: Timeline) -> None:
        self.registry = _Registry(timeline.objects)
        self.process(self.load())
        self.result.objects = self.registry.created
        timeline.events.extend(self.result.events)

    def process(self, data: Any) -> None:
        """Convert loaded data into events."""
        raise NotImplementedError

    @staticmethod
    def move_unsafe_texts(event: Event) -> list[str]:
        """Remove text values that cannot be written as is.

        :returns: removed values as `key: value` for the event comment
        """
        removed: list[str] = []
        for argument in event.arguments.arguments:
            value: Any = getattr(event, argument.key, None)
            if not isinstance(value, str):
                continue
            printed: str = (
                argument.command_printer(value)
                if argument.command_printer
                else value
            )
            if argument.patterns and any(
                pattern.fullmatch(printed) for pattern in argument.patterns
            ):
                continue
            if not is_safe_text(event.arguments, value):
                setattr(event, argument.key, None)
                removed.append(f"{argument.key.rstrip('_')}: {value}")
        return removed

    def add(self, events: list[Event], entry: _Entry, type_: str) -> None:
        """Add events, and put unused record keys into the first comment."""
        if not events:
            return
        for event in events:
            if removed := self.move_unsafe_texts(event):
                event.comment = "; ".join(removed)
        for key, value in entry.data.items():
            if value is not None and value not in ("", []):
                self.result.commented_keys[f"{type_}.{key}"] += 1
        if comment := entry.get_comment():
            first: Event = events[0]
            first.comment = (
                f"{first.comment}; {comment}" if first.comment else comment
            )
        self.result.events.extend(events)

    # Common conversions.

    def pop_video(self, entry: _Entry, key: str = "title") -> Video | None:
        """Get video by its title."""
        if not (title := entry.pop(key)):
            return None
        video: Object = self.registry.get(Video, to_text(title))
        assert isinstance(video, Video)
        return video

    def pop_service(self, entry: _Entry, *keys: str) -> Service | None:
        """Get the first service from the keys.

        If there are several services, other ones are left in the comment.
        """
        for key in keys:
            value: Any = entry.get(key)
            if isinstance(value, str) and value:
                entry.pop(key)
                return self.registry.get_service(value)
            if isinstance(value, list) and value:
                entry.pop(key)
                if len(value) > 1:
                    entry.comments.append(f"{key}: {to_text(value)}")
                return self.registry.get_service(str(value[0]))
        return None

    def pop_interval(self, entry: _Entry) -> Interval | None:
        """Get interval from `from` and `to` time deltas."""
        start: Timedelta | None = to_delta(entry.get("from"))
        end: Timedelta | None = to_delta(entry.get("to"))
        if start is None or end is None:
            return None
        entry.pop("from")
        entry.pop("to")
        return Interval(start, end)

    def pop_watch_place(
        self, entry: _Entry, *keys: str
    ) -> tuple[Place | None, Service | None]:
        """Get place and service from place descriptions.

        E.g. `home,Netflix` is the home place and the Netflix service.
        """
        for key in keys:
            if not isinstance(text := entry.get(key), str) or not text:
                continue
            entry.pop(key)
            if found := self.registry.find(Place, text, match_id=True):
                assert isinstance(found, Place)
                return found, None
            service: Service | None = None
            parts: list[str] = []
            for part in (x.strip() for x in text.split(",")):
                found_service: Object | None = self.registry.find(
                    Service, part, match_id=True
                )
                if service is None and isinstance(found_service, Service):
                    service = found_service
                else:
                    parts.append(part)
            name: str = text if service is None else ",".join(parts)
            place: Place | None = (
                self.registry.get_place(name) if parts else None
            )
            return place, service
        return None, None


class OldImporter(_OldImporter):
    """Importer from old Chronicle time line format."""

    def __init__(self, file_path: Path) -> None:
        super().__init__(file_path)
        self.handlers: dict[str, Handler] = {
            "_": self.status,
            "weight": self.weight,
            "program": self.program,
            ".program": self.program,
            "watch": self.watch,
            "movie": self.watch,
            "read": self.read,
            "listen": self.listen,
            "audiobook": self.audiobook,
            "learn": self.learn,
            "discuss": self.discuss,
            "discussion": self.discuss,
            "write": self.write,
            "sleep": self.simple(SleepEvent),
            "bed": self.simple(InBedEvent),
            "iron": self.simple(IronEvent),
            "vomit": self.simple(VomitEvent),
            "pain": self.simple(PainEvent),
            "vote": self.simple(VoteEvent),
            "sit": self.simple(SitEvent),
            "site_defects": self.simple(SiteDefectsEvent),
            "warm_up": self.simple(WarmUpEvent),
            "cycling": self.simple(CyclingEvent),
            "sport": self.simple(SportEvent),
            "clean": self.object_event(CleanEvent),
            "cut": self.object_event(CutEvent),
            "cut_nails": self.cut_nails,
            "shave": self.object_event(ShaveEvent),
            "cook": self.cook,
            "eat": self.eat,
            "drink": self.drink,
            "medication": self.medication,
            "walk": self.move(WalkEvent),
            "walking": self.move(WalkEvent),
            "run": self.move(RunEvent),
            "run__": self.move(RunEvent),
            "tracking": self.move(HikeEvent),
            "chin_up": self.exercise(ChinUpsEvent),
            "push_up": self.exercise(PushUpsEvent),
            "squats": self.squats,
            "hand_grips": self.exercise(HandGripsEvent),
            "burpee": self.exercise(BurpeeEvent),
            "squat_jump": self.exercise(SquatJumpsEvent),
            "sit_up": self.exercise(SitUpsEvent),
            "jumping_jack": self.exercise(JumpingJacksEvent),
            "jumping_jacks": self.exercise(JumpingJacksEvent),
            "climbers": self.exercise(MountainClimbersEvent),
            "lunges": self.exercise(LungesEvent),
            "dumbbell_bend": self.exercise(DumbbellBendEvent),
            "dumbbell_up": self.exercise(DumbbellUpEvent),
            "back": self.exercise(RomanChairEvent),
            "jumps": self.jumps,
            "stretch": self.stretch,
            "plank": self.time_exercise(PlankEvent),
            "high_plank": self.time_exercise(HighPlankEvent),
            "metro": self.transport(MetroEvent, Station),
            "train": self.transport(TrainEvent, Station),
            "bus": self.transport(BusEvent, Station),
            "taxi": self.transport(TaxiEvent, Place),
            "plane": self.transport(FlightEvent, Airport),
            "car": self.transport(CarEvent, Place),
            "water_taxi": self.transport(WaterTaxiEvent, Place),
            "pay": self.pay,
            "research": self.research,
            "review": self.review,
            "call": self.call,
            "draw": self.draw,
            "play": self.play,
            "bowling": self.bowling,
            "lecture": self.lecture,
            "listen_lecture": self.lecture,
            "do": self.do,
            "concert": self.concert,
            "appointment": self.appointment,
            "home": self.place(HomeEvent),
            "institute": self.place(InstituteEvent),
            "cantina": self.place(CanteenEvent),
            "cafe": self.place(CafeEvent),
            "bar": self.place(BarEvent),
            "club": self.place(ClubEvent),
            "shop": self.place(ShopEvent),
            "shopping": self.place(ShopEvent),
            "shopping_mall": self.place(ShoppingMallEvent),
            "trade_center": self.place(ShoppingMallEvent),
            "hostel": self.place(HostelEvent),
            "apartment": self.place(ApartmentEvent),
            "at": self.place(PlaceEvent),
            "airport": self.place(AirportEvent),
            "train_station": self.place(TrainStationEvent),
            "museum": self.place(MuseumEvent),
            "sport_center": self.place(SportCenterEvent),
            "office": self.place(OfficeEvent),
            "church": self.place(ChurchEvent),
            "gov": self.place(GovernmentEvent),
            "clinic": self.place(ClinicEvent),
            "pharmacy": self.place(PharmacyEvent),
            "bank": self.place(BankEvent),
            "port": self.place(PortEvent),
        }

    @override
    def load(self) -> Any:
        return super().load()

    @override
    def process(self, data: Any) -> None:
        for record in data:
            entry: _Entry = _Entry(record)
            type_: str = entry.pop("type")
            if type_ in AMBIGUOUS_TYPES:
                entry.comments.append(f"type: {type_}")
            time: Time | None = self.pop_time(entry)
            if time is None:
                self.result.notes.append(json.dumps(record, ensure_ascii=False))
                continue
            handler: Handler = self.handlers.get(type_, self.fallback(type_))
            events: list[Event] = handler(entry, time)
            if not events:
                events = self.fallback(type_)(entry, time)
            for event in events:
                event.source = record
            self.add(events, entry, type_)

    @staticmethod
    def pop_time(entry: _Entry) -> Time | None:
        """Get time from `begin`, `end`, and `middle` keys."""
        if "middle" in entry:
            return Time.from_moment(parse_moment(entry.pop("middle")))
        begin: str | None = entry.pop("begin")
        end: str | None = entry.pop("end")
        if not begin and not end:
            return None
        time: Time = Time("")
        time.start = parse_moment(begin) if begin else None
        time.end = parse_moment(end) if end else None
        return time

    # Generic handlers.

    @staticmethod
    def fallback(type_: str) -> Handler:
        """Get handler for records without specific event class.

        Record type and its main value become the description of a `do` event.
        """

        def handler(entry: _Entry, time: Time) -> list[Event]:
            description: str = type_ if type_ != "_" else "status"
            value: Any = entry.get("_")
            if isinstance(value, (str, int, float, list)) and value != "":
                entry.pop("_")
                description += " " + to_text(value)
            if (text := entry.get("description")) and isinstance(text, str):
                entry.pop("description")
                description += " " + text
            return [DoEvent(time, None, description=description)]

        return handler

    @staticmethod
    def simple(class_: type[Event]) -> Handler:
        """Get handler for events without arguments."""
        return lambda _, time: [class_(time, None)]

    @staticmethod
    def object_event(class_: type[Event]) -> Handler:
        """Get handler for events with an object described by text."""

        def handler(entry: _Entry, time: Time) -> list[Event]:
            object_: Any = entry.pop_first("object", "_")
            return [
                class_(
                    time,
                    None,
                    object_=to_text(object_) if object_ else None,  # type: ignore[call-arg]
                )
            ]

        return handler

    def place(self, class_: type[PlaceEvent]) -> Handler:
        """Get handler for being at some place."""

        def handler(entry: _Entry, time: Time) -> list[Event]:
            name: Any = entry.pop_first(
                "_", "title", "name", "at", "in", "place"
            )
            place: Place | None = None
            if name is not None:
                fields: dict[str, Any] = {}
                coordinates: Any = entry.get("coordinates")
                if isinstance(coordinates, str) and re.fullmatch(
                    r"-?\d+\.\d+,-?\d+\.\d+", coordinates
                ):
                    entry.pop("coordinates")
                    latitude, longitude = coordinates.split(",")
                    fields = {
                        "latitude": float(latitude),
                        "longitude": float(longitude),
                    }
                place = self.registry.get_place(to_text(name), **fields)
            persons: list = []
            if isinstance(with_ := entry.get("with"), str):
                entry.pop("with")
                persons = [Person(x) for x in with_.split(";")]
            return [class_(time, None, place=place, persons=persons)]

        return handler

    # Specific handlers.

    def status(self, entry: _Entry, time: Time) -> list[Event]:
        """Body measurements."""
        events: list[Event] = []
        if (weight := to_number(entry.get("weight"))) is not None:
            entry.pop("weight")
            events.append(WeightEvent(time, None, mass=Mass(weight)))
        if (temperature := to_number(entry.get("temperature"))) is not None:
            entry.pop("temperature")
            events.append(TemperatureEvent(time, None, temperature=temperature))
        if (heart_rate := to_number(entry.get("pulse"))) is not None:
            entry.pop("pulse")
            events.append(HeartRateEvent(time, None, heart_rate=heart_rate))
        return events

    def weight(self, entry: _Entry, time: Time) -> list[Event]:
        """Body weight measurement."""
        if (weight := to_number(entry.get("_"))) is None:
            return []
        entry.pop("_")
        return [WeightEvent(time, None, mass=Mass(weight))]

    def program(self, entry: _Entry, time: Time) -> list[Event]:
        """Programming."""
        project: Project | None = None
        if name := entry.pop_first("project", "_", "-"):
            found: Object = self.registry.get(
                Project, to_text(name), match_id=True
            )
            assert isinstance(found, Project)
            project = found
        language: ProgrammingLanguage | None = None
        for key in ("language", "langage", "langugage"):
            if language := get_programming_language(entry.get(key)):
                entry.pop(key)
                break
        task: Any = entry.get("task")
        if isinstance(task, (str, int)) and re.fullmatch(
            r"[0-9A-Za-z!#_-]+", str(task)
        ):
            entry.pop("task")
        else:
            task = None
        return [
            ProgramEvent(
                time,
                None,
                project=project,
                language=language,
                task=to_text(task) if task else None,
            )
        ]

    def watch(self, entry: _Entry, time: Time) -> list[Event]:
        """Watching movies, series, lectures, etc."""
        video: Video | None = self.pop_video(entry)
        service: Service | None = self.pop_service(entry, "service")
        place, place_service = self.pop_watch_place(entry, "at", "on", "true")
        language: Language | None = get_language(entry.get("language"))
        if language:
            entry.pop("language")
        subtitles: Language | None = None
        # Explicitly absent subtitles (`false`) are kept in the comment.
        if entry.get("subtitles") is None or (
            subtitles := get_language(entry.get("subtitles"))
        ):
            entry.pop("subtitles")
        duration: Timedelta | None = to_delta(entry.get("duration"))
        if duration:
            entry.pop("duration")
        season: Any = entry.get("season")
        if isinstance(season, int):
            entry.pop("season")
        else:
            season = None
        return [
            WatchEvent(
                time,
                None,
                video=video,
                season=season,
                episode=self.pop_episode(entry),
                interval=self.pop_interval(entry),
                duration=duration,
                language=language,
                subtitles=subtitles,
                service=service or place_service,
                place=place,
            )
        ]

    @staticmethod
    def pop_episode(entry: _Entry) -> str | None:
        """Get episode number or name."""
        episode: Any = entry.get("episode")
        if isinstance(episode, int) or (
            isinstance(episode, str) and episode.strip()
        ):
            entry.pop("episode")
            return str(episode).strip()
        return None

    def read(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert reading record."""
        language: Language | None = get_language(entry.get("language"))
        if language:
            entry.pop("language")
        book: Book | None = None
        if title := entry.pop("title"):
            book = self.registry.get_book(to_text(title), language)
        volume: Volume | None = self.pop_volume(entry)
        subject: Subject | None = get_subject(entry.get("kind"))
        if subject:
            entry.pop("kind")
        return [
            ReadEvent(
                time,
                None,
                book=book,
                language=language,
                volume=volume,
                subject=subject,
            )
        ]

    @staticmethod
    def pop_volume(entry: _Entry) -> Volume | None:
        """Get read volume from `volume` structure or from the record."""
        structure: Any
        keys: list[str]
        if "volume" in entry:
            structure, keys = entry.get("volume"), ["volume"]
            if structure is False:
                # Kept in the comment.
                return None
        elif isinstance(entry.get("measure"), dict):
            structure, keys = entry.get("measure"), ["measure"]
        else:
            structure = entry.data
            keys = ["size", "from", "to", "of", "measure"]

        if isinstance(structure, str):
            match = re.fullmatch(r"(\d+)\.\.(\d+)/(\d+)", structure)
            if not match:
                return None
            structure = {
                "from": int(match.group(1)),
                "to": int(match.group(2)),
                "of": int(match.group(3)),
            }
        if not isinstance(structure, dict):
            return None

        measure: Any = structure.get("measure")
        of: float | None = to_number(structure.get("of"))
        volume: Volume
        if (size := to_number(structure.get("size"))) is not None:
            volume = Volume(value=size, of=of, measure=measure)
        elif (from_ := to_number(structure.get("from"))) is not None and (
            to_ := to_number(structure.get("to"))
        ) is not None:
            volume = Volume(from_=from_, to_=to_, of=of, measure=measure)
        else:
            return None

        try:
            volume.to_command()
        except ChronicleError:
            return None
        for key in keys:
            entry.pop(key)
        return volume

    def listen(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert listening to podcasts, audiobooks, or music."""
        kind: Any = entry.get("kind")
        if kind == "podcast":
            entry.pop("kind")
            return self.podcast(entry, time)
        if kind == "audiobook":
            entry.pop("kind")
            return self.listen_audiobook(entry, time)
        if kind is None:
            return [
                ListenMusicEvent(
                    time,
                    None,
                    title=entry.pop("title"),
                    artist=entry.pop("artist"),
                    album=entry.pop("album"),
                    interval=self.pop_interval(entry) or Interval(),
                )
            ]
        return []

    def podcast(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert listening to a podcast."""
        podcast: Podcast | None = None
        if title := entry.pop("title"):
            language: Language | None = get_language(entry.get("language"))
            found: Object = self.registry.get(
                Podcast, to_text(title), language=language
            )
            assert isinstance(found, Podcast)
            podcast = found
            if language and podcast.language == language:
                entry.pop("language")
        season: Any = entry.get("season")
        if isinstance(season, int):
            entry.pop("season")
        else:
            season = None
        return [
            ListenPodcastEvent(
                time,
                None,
                podcast=podcast,
                season=season,
                episode=self.pop_episode(entry),
                interval=self.pop_interval(entry),
                service=self.pop_service(entry, "service"),
            )
        ]

    def get_audiobook(self, title: str, language: Language | None) -> Audiobook:
        """Get audiobook by the title of its book."""
        if found := self.registry.find(Audiobook, title):
            assert isinstance(found, Audiobook)
            return found
        book: Book = self.registry.get_book(title, language)
        audiobook: Object = self.registry.create(
            Audiobook, "audio_" + book.id, book=book
        )
        assert isinstance(audiobook, Audiobook)
        return audiobook

    def listen_audiobook(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert listening to an audiobook."""
        language: Language | None = get_language(entry.get("language"))
        audiobook: Audiobook | None = None
        if title := entry.pop("title"):
            audiobook = self.get_audiobook(to_text(title), language)
            if language and audiobook.get_language() == language:
                entry.pop("language")

        # Whole audiobook duration.  Only created audiobooks are changed: other
        # ones are declared in Chronicle files, and the change would be lost.
        if audiobook and (of := to_delta(entry.get("of"))):
            if audiobook.duration == of:
                entry.pop("of")
            elif (
                audiobook.duration is None
                and self.registry.created.get(audiobook.id) is audiobook
            ):
                entry.pop("of")
                audiobook.duration = of
        elif entry.get("of") is None:
            entry.pop("of")

        volume: AudiobookVolume | None = None
        start: Any = entry.get("from")
        end: Any = entry.get("to")
        if (
            isinstance(start, str)
            and isinstance(end, str)
            and (start_match := re.fullmatch(r"(\d+(\.\d+)?)%", start))
            and (end_match := re.fullmatch(r"(\d+(\.\d+)?)%", end))
        ):
            entry.pop("from")
            entry.pop("to")
            volume = AudiobookVolume(
                from_=float(start_match.group(1)),
                to_=float(end_match.group(1)),
                measure="percent",
                of=100.0,
            )

        speed: float | None = to_number(entry.get("speed"))
        if speed is not None:
            entry.pop("speed")
        part: Any = entry.pop("part")
        return [
            ListenAudiobookEvent(
                time,
                None,
                audiobook=audiobook,
                interval=self.pop_interval(entry),
                volume=volume,
                speed=speed,
                service=self.pop_service(entry, "service"),
                part=re.sub(r"[,\s]+", ",", to_text(part)) if part else None,
            )
        ]

    def audiobook(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert listening to audio lectures."""
        language: Language | None = get_language(entry.get("language"))
        audiobook: Audiobook | None = None
        if title := entry.pop_first("title", "_"):
            audiobook = self.get_audiobook(to_text(title), language)
            if language and audiobook.get_language() == language:
                entry.pop("language")
        caption: Any = entry.pop("caption")
        return [
            ListenAudiobookEvent(
                time,
                None,
                audiobook=audiobook,
                part=to_text(caption) if caption else None,
            )
        ]

    def learn(self, entry: _Entry, time: Time) -> list[Event]:
        """Learning."""
        subject: Subject | None = None
        for key in ("subject", "object", "subject_"):
            value: Any = entry.get(key)
            if isinstance(value, list):
                # Learning several languages at once.
                subject = Subject(["language"])
                break
            if subject := get_subject(value):
                entry.pop(key)
                if not re.fullmatch(r"[A-Za-z0-9_]+", value):
                    # E.g. Cyrillic text that becomes a transliteration.
                    entry.comments.append(f"{key}: {to_text(value)}")
                break
        actions: float | None = to_number(entry.get("actions"))
        if actions is not None:
            entry.pop("actions")
        return [
            LearnEvent(
                time,
                None,
                subject=subject,
                service=self.pop_service(entry, "using", "usgin", "service"),
                actions=actions,
            )
        ]

    def discuss(self, entry: _Entry, time: Time) -> list[Event]:
        """Discussing."""
        subject: Any = entry.pop_first("_", "subject", "object", "project", "a")
        with_: Any = entry.pop("with")
        return [
            DiscussEvent(
                time,
                None,
                subject=to_text(subject) if subject else None,
                with_=to_text(with_) if with_ else None,
            )
        ]

    def write(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert writing record."""
        language: Any = entry.get("language")
        if isinstance(language, list) and language:
            language = get_language(language[0])
            if language:
                entry.comments.append(
                    "language: " + to_text(entry.pop("language"))
                )
        else:
            language = get_language(language)
            if language:
                entry.pop("language")
        title: Any = entry.pop("title")
        return [
            WriteEvent(
                time,
                None,
                title=to_text(title) if title else None,
                language=language,
            )
        ]

    def cut_nails(self, _: _Entry, time: Time) -> list[Event]:
        """Cutting nails."""
        return [CutEvent(time, None, object_="nails")]

    def cook(self, entry: _Entry, time: Time) -> list[Event]:
        """Cooking."""
        dish: Dish | None = None
        if title := entry.pop("dish"):
            found: Object = self.registry.get(Dish, to_text(title))
            assert isinstance(found, Dish)
            dish = found
        return [CookEvent(time, None, dish=dish)]

    def eat(self, entry: _Entry, time: Time) -> list[Event]:
        """Eating."""
        dish: Dish | None = None
        if isinstance(meal := entry.get("meal"), str):
            entry.pop("meal")
            found: Object = self.registry.get(Dish, meal)
            assert isinstance(found, Dish)
            dish = found
        energy: float | None = to_number(entry.get("kilocalories"))
        if energy is not None:
            entry.pop("kilocalories")
        return [EatEvent(time, None, dish=dish, energy=energy)]

    def drink(self, entry: _Entry, time: Time) -> list[Event]:
        """Drinking, amount is in liters."""
        drink: Drink | None = None
        if title := entry.pop("liquid"):
            found: Object = self.registry.get(Drink, to_text(title))
            assert isinstance(found, Drink)
            drink = found
        liquid: float | None = None
        if (amount := to_number(entry.get("amount"))) is not None:
            entry.pop("amount")
            liquid = round(amount * 1000.0, 3)
        return [DrinkEvent(time, None, drink=drink, liquid=liquid)]

    def medication(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert taking medication."""
        value: float | None = to_number(entry.get("amount"))
        if value is not None:
            entry.pop("amount")
        medication: Any = entry.pop("medication")
        return [
            MedicationEvent(
                time,
                None,
                medication=to_text(medication) if medication else None,
                value=value,
            )
        ]

    def move(self, class_: type[MoveEvent]) -> Handler:
        """Get handler for walking, running, etc. Distance is in kilometers."""

        def handler(entry: _Entry, time: Time) -> list[Event]:
            distance: float | None = None
            if (kilometers := to_number(entry.get("distance"))) is not None:
                entry.pop("distance")
                distance = round(kilometers * 1000.0, 3)
            duration: Timedelta | None = to_delta(entry.get("duration"))
            if duration:
                entry.pop("duration")
            pace: Timedelta | None = to_delta(entry.get("pace"))
            if pace:
                entry.pop("pace")
            kilocalories: float | None = to_number(entry.get("kilocalories"))
            if kilocalories is not None:
                entry.pop("kilocalories")
            return [
                class_(
                    time,
                    None,
                    distance=distance,
                    duration=duration,
                    pace=pace,
                    kilocalories=kilocalories,
                )
            ]

        return handler

    @staticmethod
    def pop_count(entry: _Entry) -> int | None:
        """Get number of repetitions from `count` or `_` key."""
        for key in ("count", "_"):
            count: float | None = to_number(entry.get(key))
            if count is not None and count.is_integer():
                entry.pop(key)
                return int(count)
        return None

    def exercise(self, class_: type[ExerciseEvent]) -> Handler:
        """Get handler for exercises with repetitions and weights."""

        def handler(entry: _Entry, time: Time) -> list[Event]:
            count: int | None = self.pop_count(entry)
            weights: list[float] | None = None
            if (weight := to_number(entry.get("weight"))) is not None:
                entry.pop("weight")
                weights = [weight]
            return [
                class_(
                    time,
                    None,
                    sets=[count] if count is not None else None,
                    weights=weights,
                )
            ]

        return handler

    def squats(self, entry: _Entry, time: Time) -> list[Event]:
        """Squats, squats with jump are squat jumps."""
        if entry.get("with") == "jump":
            entry.pop("with")
            return self.exercise(SquatJumpsEvent)(entry, time)
        return self.exercise(SquatsEvent)(entry, time)

    def jumps(self, entry: _Entry, time: Time) -> list[Event]:
        """Burpees or star jumps."""
        match entry.get("kind"):
            case "burpees":
                entry.pop("kind")
                return self.exercise(BurpeeEvent)(entry, time)
            case "star":
                entry.pop("kind")
                return self.exercise(StarJumpsEvent)(entry, time)
        return []

    def stretch(self, entry: _Entry, time: Time) -> list[Event]:
        """Stretching."""
        count: int | None = self.pop_count(entry)
        description: Any = entry.pop_first("variation", "_")
        return [
            StretchEvent(
                time,
                None,
                description=to_text(description) if description else None,
                sets=[count] if count is not None else None,
            )
        ]

    def time_exercise(self, class_: type[TimeExerciseEvent]) -> Handler:
        """Get handler for exercises measured by hold time."""

        def handler(entry: _Entry, time: Time) -> list[Event]:
            duration: Timedelta | None = to_delta(entry.get("duration"))
            if duration:
                entry.pop("duration")
            return [
                class_(time, None, sets=[duration.delta] if duration else None)
            ]

        return handler

    def transport(
        self, class_: type[TransportEvent], place_class: type[Place]
    ) -> Handler:
        """Get handler for transport events with `from` and `to` places."""

        def handler(entry: _Entry, time: Time) -> list[Event]:
            place_ids: list[str] = []
            start: Any = entry.get("from")
            end: Any = entry.get("to")
            if isinstance(start, str) and isinstance(end, str):
                entry.pop("from")
                entry.pop("to")
                place_ids = [
                    "@" + self.registry.get_place(x, place_class).id
                    for x in (start, end)
                ]
            fields: dict[str, Any] = {}
            if class_ is TrainEvent:
                for key, field_ in (
                    ("number", "number"),
                    ("coach", "carriage"),
                    ("seat", "seat"),
                ):
                    if (value := entry.pop(key)) is not None:
                        fields[field_] = to_text(value)
            elif (
                number_key := {BusEvent: "_", FlightEvent: "flight"}.get(class_)
            ) and (number := entry.pop(number_key)) is not None:
                fields["number"] = to_text(number)
            return [class_(time, None, place_ids=place_ids, **fields)]

        return handler

    def pay(self, entry: _Entry, time: Time) -> list[Event]:
        """Paying."""
        cost: Cost | None = None
        structure: Any = entry.get("cost")
        if (
            isinstance(structure, dict)
            and set(structure) == {"currency", "value"}
            and (value := to_number(structure["value"])) is not None
        ):
            entry.pop("cost")
            cost = Cost(value=value, currency=structure["currency"].lower())
        goods: Any = entry.pop("goods")
        return [
            PayEvent(
                time,
                None,
                goods=to_text(goods) if goods else None,
                cost=cost,
            )
        ]

    def research(self, entry: _Entry, time: Time) -> list[Event]:
        """Researching."""
        description: Any = entry.pop_first(
            "_", "name", "subject", "object", "request"
        )
        return [
            ResearchEvent(
                time,
                None,
                description=to_text(description) if description else None,
            )
        ]

    def review(self, entry: _Entry, time: Time) -> list[Event]:
        """Reviewing."""
        project: Any = entry.pop_first("_", "title")
        language: Language | None = get_language(entry.get("language"))
        if language:
            entry.pop("language")
        return [
            ReviewEvent(
                time,
                None,
                project=to_text(project) if project else None,
                language=language,
            )
        ]

    def call(self, entry: _Entry, time: Time) -> list[Event]:
        """Convert calling record."""
        video: str | None = None
        match entry.get("video"):
            case True | "true":
                entry.pop("video")
                video = "camera"
            case "screen":
                entry.pop("video")
                video = "screen"
        with_: Any = entry.pop("to")
        return [
            CallEvent(
                time,
                None,
                with_=to_text(with_) if with_ else None,
                video=video,
                service=self.pop_service(entry, "using", "usgin"),
            )
        ]

    def draw(self, entry: _Entry, time: Time) -> list[Event]:
        """Drawing."""
        project: Any = entry.pop("project")
        return [
            DrawEvent(
                time,
                None,
                project=to_text(project) if project else None,
                service=self.pop_service(entry, "using"),
            )
        ]

    def play(self, entry: _Entry, time: Time) -> list[Event]:
        """Playing a game."""
        game: Any = entry.pop("game")
        return [PlayEvent(time, None, game=to_text(game) if game else None)]

    def bowling(self, entry: _Entry, time: Time) -> list[Event]:
        """Playing bowling, the main value is the score."""
        if (score := entry.pop("_")) is not None:
            entry.comments.append(f"score: {to_text(score)}")
        return [PlayEvent(time, None, game="bowling")]

    def lecture(self, entry: _Entry, time: Time) -> list[Event]:
        """Attending or listening to a lecture."""
        title: Any = entry.pop_first("title", "_")
        language: Language | None = get_language(entry.get("language"))
        if language:
            entry.pop("language")
        return [
            ListenLectureEvent(
                time,
                None,
                title=to_text(title) if title else None,
                language=language,
            )
        ]

    def do(self, entry: _Entry, time: Time) -> list[Event]:
        """Doing something."""
        description: Any = entry.pop_first("description", "_")
        return [
            DoEvent(
                time,
                None,
                description=to_text(description) if description else None,
            )
        ]

    def concert(self, entry: _Entry, time: Time) -> list[Event]:
        """Attending a concert or a show."""
        musician: Any = entry.pop("caption")
        return [
            ConcertEvent(
                time, None, musician=to_text(musician) if musician else None
            )
        ]

    def appointment(self, entry: _Entry, time: Time) -> list[Event]:
        """Doctor appointment."""
        specialty: Any = entry.pop("specialty")
        return [
            AppointmentEvent(
                time,
                None,
                description=to_text(specialty) if specialty else None,
            )
        ]


class OldMovieImporter(_OldImporter):
    """Importer for movies from old Chronicle format."""

    language_with_subtitles_pattern: re.Pattern = re.compile(
        r"(?P<language>..)\[(?P<subtitles>..)\]"
    )
    language_pattern: re.Pattern = re.compile(r"(?P<language>..)(\[\])?")

    @override
    def process(self, data: Any) -> None:
        for record in data:
            entry: _Entry = _Entry(record)
            if entry.get("_") == SKIP_MARKER:
                # Record is marked as already present in Chronicle, but this
                # cannot be checked reliably, so it is kept as a note.
                self.result.skipped += 1
                self.result.notes.append(
                    "Marked as duplicate: "
                    + json.dumps(record, ensure_ascii=False)
                )
                continue
            if "title" not in entry:
                self.result.notes.append(to_text(entry.pop("_")))
                continue
            time: Time | None = self.pop_time(entry)
            if time is None:
                self.result.notes.append(
                    "No date: " + json.dumps(record, ensure_ascii=False)
                )
                continue
            event: WatchEvent = self.movie(entry, time)
            event.source = record
            self.add([event], entry, "movie")

    @staticmethod
    def pop_time(entry: _Entry) -> Time | None:
        """Get time from `date` (or `data`) and `time` keys.

        Date may be a period, e.g. `1994-01-01/2000-01-01`, if the exact date
        is unknown.
        """
        date: Any = entry.get("date")
        if isinstance(date, str) and date:
            entry.pop("date")
            time: Time = Time.from_string(date)
        elif isinstance(date_ := entry.get("data"), str):
            entry.pop("date")
            entry.pop("data")
            moment: datetime = datetime.strptime(date_, OLD_DATE_FORMAT)
            time = Time.from_moment(
                Moment(moment.year, moment.month, moment.day)
            )
        else:
            return None

        if (
            isinstance(hour := entry.get("time"), str)
            and time.start is time.end
            and time.start is not None
            and (match := re.fullmatch(r"(\d\d):(\d\d)", hour))
        ):
            entry.pop("time")
            start: Moment = time.start
            time = Time.from_moment(
                Moment(
                    start.year,
                    start.month,
                    start.day,
                    int(match.group(1)),
                    int(match.group(2)),
                )
            )
        return time

    def movie(self, entry: _Entry, time: Time) -> WatchEvent:
        """Convert movie record into watching event."""
        language: Language | None = None
        subtitles: Language | None = None
        text: Any = entry.get("language")
        if isinstance(text, str):
            if match := self.language_with_subtitles_pattern.fullmatch(text):
                language = get_language(match.group("language"))
                subtitles = get_language(match.group("subtitles"))
            elif match := self.language_pattern.fullmatch(text):
                language = get_language(match.group("language"))
            if language:
                entry.pop("language")
        elif text is None:
            # Silent movie.
            entry.pop("language")

        duration: Timedelta | None = to_delta(entry.get("duration"))
        if duration:
            entry.pop("duration")

        imdb_id: Any = entry.get("id")
        if imdb_id in ("", "tt0000000"):
            # Unknown identifier.
            entry.pop("id")
            imdb_id = None
        elif isinstance(imdb_id, str) and re.fullmatch(r"tt\d+", imdb_id):
            entry.pop("id")
        else:
            imdb_id = None

        year: Any = entry.get("year")
        if isinstance(year, int):
            entry.pop("year")
        else:
            year = None

        season: Any = entry.get("season")
        if isinstance(season, int):
            entry.pop("season")
        else:
            season = None

        service: Service | None = self.pop_service(entry, "service")
        place, place_service = self.pop_watch_place(entry, "at")

        return WatchEvent(
            time,
            None,
            video=self.pop_video(entry),
            season=season,
            episode=OldImporter.pop_episode(entry),
            duration=duration,
            language=language,
            subtitles=subtitles,
            service=service or place_service,
            place=place,
            imdb_id=imdb_id,
            year=year,
        )


class OldPodcastImporter(_OldImporter):
    """Importer for podcasts from old Chronicle format."""

    @override
    def process(self, data: Any) -> None:
        for structure in data.get("podcasts", []):
            entry: _Entry = _Entry(structure)
            title: str = entry.pop("title")
            id_: str | None = entry.pop("id")
            language: Language | None = get_language(entry.pop("language"))
            if not self.registry.find(Podcast, title) and not (
                id_
                and isinstance(self.registry.objects.objects.get(id_), Podcast)
            ):
                self.registry.create(
                    Podcast, id_ or title, title=title, language=language
                )

        service: Service = self.registry.get_service("podcasts")

        for record in data["sessions"]:
            entry = _Entry(record)
            time: Time = Time.from_string(entry.pop("date"))
            podcast: Podcast | None = None
            if title := entry.pop("title"):
                found: Object = self.registry.get(Podcast, to_text(title))
                assert isinstance(found, Podcast)
                podcast = found
                if podcast.language == get_language(entry.get("language")):
                    entry.pop("language")
            duration: Timedelta | None = to_delta(entry.get("duration"))
            if duration:
                entry.pop("duration")
            event: ListenPodcastEvent = ListenPodcastEvent(
                time,
                record,
                podcast=podcast,
                duration=duration,
                episode=OldImporter.pop_episode(entry),
                service=service,
            )
            self.add([event], entry, "podcast")


class OldImportManager(ImportManager):
    """Manager for old Chronicle format import."""

    @staticmethod
    @override
    def add_argument(parser: argparse._ArgumentGroup) -> None:
        parser.add_argument(
            "--import-old",
            help="import old Chronicle time line JSON format",
            metavar="<path>",
        )
        parser.add_argument(
            "--import-old-movie",
            help="import old Chronicle movies JSON format",
            metavar="<path>",
        )
        parser.add_argument(
            "--import-old-podcast",
            help="import old Chronicle podcasts JSON format",
            metavar="<path>",
        )
        parser.add_argument(
            "--old-output",
            help=(
                "write imported old Chronicle data as Chronicle files into "
                "the directory and check that they are parsed into the same "
                "events"
            ),
            metavar="<directory>",
        )

    @staticmethod
    @override
    def process_arguments(
        arguments: argparse.Namespace, timeline: Timeline
    ) -> None:
        importers: list[_OldImporter] = []

        if arguments.import_old:
            importers.append(OldImporter(Path(arguments.import_old)))
        if arguments.import_old_movie:
            importers.append(OldMovieImporter(Path(arguments.import_old_movie)))
        if arguments.import_old_podcast:
            importers.append(
                OldPodcastImporter(Path(arguments.import_old_podcast))
            )

        for importer in importers:
            importer.import_data(timeline)

        if arguments.old_output and importers:
            from chronicle.harvest.old_check import (
                export_and_check,
            )

            export_and_check(
                importers,
                Path(arguments.old_output),
                [Path(x) for x in arguments.input or []],
            )
