"""Objects that can be used in events."""

import html
import json
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Self, override

from colour import Color

from chronicle.argument import Argument, Arguments
from chronicle.errors import (
    ChronicleArgumentError,
    ChronicleModelError,
    ChronicleObjectNotFoundError,
    ChronicleObjectTypeError,
    ChronicleParseError,
    ChronicleUnknownTypeError,
)
from chronicle.keys import Keys, extract_fields, format_value
from chronicle.time import Moment, Timedelta
from chronicle.util import unwrap_language
from chronicle.value import (
    OSM,
    AddedSugar,
    Alcohol,
    Calcium,
    Carbohydrates,
    Cost,
    DairySaturatedFat,
    Date,
    Fat,
    Fiber,
    Iron,
    Language,
    Liquid,
    Magnesium,
    Omega3,
    Potassium,
    ProgrammingLanguage,
    Protein,
    SaturatedFat,
    Sodium,
    Subject,
    Sugar,
    Tags,
    VitaminB12,
    VitaminC,
    VitaminD,
    Weight,
    WikidataId,
    Zinc,
)
from chronicle.vim import get_object_syntax
from chronicle.wikidata import (
    Property,
    WikidataItem,
    get_data,
    get_movie,
    request_sparql,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


COLOR_PATTERN = re.compile(
    r"(red|darkred|lightred|"
    r"green|darkgreen|lightgreen|"
    r"blue|darkblue|lightblue|"
    r"yellow|brown|violet|rose|"
    r"black|white|grey|gray|lightgrey|lightgray|darkgrey|darkgray)"
)

CUSTOM_COLORS: dict[str, str] = {"rose": "#ffbbbb"}
"""Colors that are not web color names."""


def camel_to_snake(name: str) -> str:
    """Convert CamelCase name to snake_case."""
    return re.sub(r"([A-Z])", r"_\1", name)[1:].lower()


@dataclass
class Object:
    """Any object, similar to a Wikidata item."""

    id: str
    """Unique identifier of the object."""

    tags: set[str] = field(default_factory=set)
    """Set of user defined string tags."""

    fields: dict[str, Any] = field(default_factory=dict)
    """Values of user-defined keys, see `chronicle.keys`."""

    prefix: ClassVar[str | None] = None
    """Prefix for the object."""

    inline_value: ClassVar[str | None] = None
    """Text the object was created from, if it is not declared.

    E.g. `Dune` for `read Dune`.  Such an object is written as this text, not
    as a reference.  Set for instances only.
    """

    def __hash__(self) -> int:
        return hash(self.id)

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Make every object class accept tags, e.g. `!work`."""
        super().__init_subclass__(**kwargs)
        arguments: Arguments | None = cls.__dict__.get("arguments")
        if arguments and all(x.key != "tags" for x in arguments.arguments):
            arguments.add_class_argument("tags", Tags)

    def to_reference(self) -> str:
        """Get command representation of the object as an event argument."""
        return self.inline_value or f"@{self.id}"

    def to_string(self) -> str:
        """Get human-readable text representation of an object in English."""
        if hasattr(self, "name"):
            return self.name
        return self.id

    def to_html(self, objects: "Objects | None" = None) -> str:  # noqa: ARG002
        """Get HTML representation of an object on its own.

        :param objects: all objects, for objects that refer to other ones
        """
        return html.escape(self.to_string())

    def to_argument_html(self, objects: "Objects | None" = None) -> str:
        """Get HTML representation of an object as an argument of an event.

        The object is preceded by its prefix, e.g. `at Gym` or `with Masha`.

        :param objects: all objects, for objects that refer to other ones
        """
        text: str = self.to_html(objects)
        return f"{self.prefix} {text}" if self.prefix else text

    def get_type(self) -> str:
        """Get object type string identifier."""
        return camel_to_snake(self.__class__.__name__)

    @classmethod
    def from_value(cls, value: str) -> Self:  # noqa: ARG003
        """Create an object from a string value."""
        return cls("")

    arguments: ClassVar[Arguments] = Arguments(
        ["object"], "object"
    ).add_class_argument("tags", Tags)

    def to_command(self) -> str:
        """Get command representation of an object."""
        command: str = self.arguments.to_object_command(self)
        for name, value in self.fields.items():
            command += f" {name}: {format_value(value)}"
        return command

    @classmethod
    def get_vim_syntax(cls) -> str:
        """Get syntax definition of the object in Vim format."""
        return get_object_syntax(cls)


@dataclass
class Thing(Object):
    """Physical object, not a place."""

    @override
    def to_string(self) -> str:
        return unwrap_language(self.name) or self.id

    name: str | None = None
    """Name of the thing."""

    link: str | None = None
    """Link to the thing."""

    cost: str | None = None
    """Cost of the thing."""

    expired: Moment | None = None
    """If this field is `None`, the object is not expendable."""

    retired: bool = False
    """If the object is not in use."""

    since: Moment | None = None
    """Moment when the object was acquired."""

    temperature: str | None = None
    """Recommended temperature for storing the thing."""

    color: Color | None = None
    """Main color of the thing."""

    arguments: ClassVar[Arguments] = (
        Arguments(["thing"], "thing")
        .add(Argument("name"))
        .add(Argument("link", patterns=[re.compile(r"(https?://[^ ]*)")]))
        .add_class_argument("cost", Cost)
        .add(
            Argument(
                "expired",
                prefix="expires:",
                loader=lambda value, _: Moment.from_string(value),
            )
        )
        .add(
            Argument(
                "since",
                prefix="since:",
                loader=lambda value, _: Moment.from_string(value),
            )
        )
        .add(Argument("temperature", prefix="temperature:"))
        .add(
            # Accepts `retired` and `retired: <date>`. The date is not stored.
            Argument(
                "retired",
                prefix="retired:",
                patterns=[re.compile(r"retired")],
                extractors=[lambda _: True],
                loader=lambda _value, _objects: True,
            )
        )
        .add(
            Argument(
                "color",
                patterns=[COLOR_PATTERN],
                loader=lambda value, _: Color(CUSTOM_COLORS.get(value, value)),
            )
        )
    )


@dataclass
class Place(Object):
    """Some place with geographical coordinates."""

    @override
    def to_string(self) -> str:
        return unwrap_language(self.name) or self.id

    @override
    def to_html(self, objects: "Objects | None" = None) -> str:
        """Get the place name with links to map services.

        Produces `<name> (Co, Ya, Go)`, where the name links to OpenStreetMap
        and the letters link to CoMaps, Yandex Maps, and Google Maps.  All links
        are HTTPS, so they work in a browser and open the app on phones if it
        is installed.
        """
        name: str = html.escape(self.to_string())
        if self.latitude is None or self.longitude is None:
            return name

        lat, lon = self.latitude, self.longitude
        label: str = urllib.parse.quote(self.to_string(), safe="")
        osm_url: str = (
            f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}"
            f"#map=18/{lat}/{lon}"
        )
        services: list[tuple[str, str, str]] = [
            (
                "Co",
                "CoMaps",
                f"https://comaps.at/map?v=1&ll={lat},{lon}&n={label}",
            ),
            # Yandex expects longitude first.
            (
                "Ya",
                "Yandex Maps",
                f"https://yandex.com/maps/?pt={lon},{lat}&z=17",
            ),
            (
                "Go",
                "Google Maps",
                f"https://www.google.com/maps/search/?api=1&query={lat},{lon}",
            ),
        ]
        links: str = ", ".join(
            f'<a href="{html.escape(url)}" title="{title}">{letter}</a>'
            for letter, title, url in services
        )
        return f'<a href="{html.escape(osm_url)}">{name}</a> ({links})'

    @classmethod
    @override
    def from_value(cls, value: str) -> Self:
        """Create a place described by text, e.g. `at some office`."""
        return cls(value, name=value)

    name: str | None = None
    """Name of the place."""

    osm: OSM | None = None
    """Link to the OpenStreetMap object."""

    latitude: float | None = None
    """Latitude of the city."""

    longitude: float | None = None
    """Longitude of the city."""

    wikidata_id: int | None = None
    """Wikidata entity identifier."""

    equipment: frozenset[str] = frozenset()
    """Exercise equipment available at this place."""

    prefix: ClassVar[str | None] = "at"
    """Prefix for the object."""

    arguments: ClassVar[Arguments] = (
        Arguments(["place"], "place")
        .add(Argument("name"))
        .add_class_argument("osm", OSM)
        .add(
            Argument(
                "latitude", prefix="lat:", loader=lambda value, _: float(value)
            )
        )
        .add(
            Argument(
                "longitude", prefix="lon:", loader=lambda value, _: float(value)
            )
        )
        .add_class_argument("wikidata_id", WikidataId)
        .add(
            Argument(
                "equipment",
                prefix="equipment:",
                loader=lambda value, _: frozenset(value.split(",")),
            )
        )
    )


@dataclass
class ArtObject(Object):
    """An artwork."""

    name: str | None = None
    """Name of the artwork."""

    arguments: ClassVar[Arguments] = Arguments(
        ["art_object"], "art_object"
    ).add(Argument("name"))


@dataclass
class Country(Place):
    """A country."""

    prefix: ClassVar[str | None] = "in"

    arguments: ClassVar[Arguments] = Place.arguments.replace(
        ["country"], "country"
    )


@dataclass
class City(Place):
    """A country."""

    name: str | None = None
    """Name of the country."""

    country: Country | None = None
    """Country of the city."""

    arguments: ClassVar[Arguments] = (
        Place.arguments.replace(["city"], "city")
        .add(Argument("name"))
        .add_object_argument("country", Country)
    )


@dataclass
class Mountain(Place):
    """A mountain or a peak."""

    name: str | None = None
    """Name of a mountain or a peak."""

    height: float | None = None
    """Height above the sea level."""

    arguments: ClassVar[Arguments] = (
        Place.arguments.replace(["mountain"], "mountain")
        .add(Argument("name"))
        .add(
            Argument(
                "height",
                patterns=[re.compile(r"(\d+(\.\d+)?)m")],
                extractors=[lambda groups: float(groups(1))],
            )
        )
    )


@dataclass
class Lake(Place):
    """A lake."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["lake"], "lake")


@dataclass
class Sea(Place):
    """A sea."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["sea"], "sea")


@dataclass
class Airport(Place):
    """An airport."""

    city: City | None = None
    """City of the airport."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(
        ["airport"], "airport"
    ).add(
        Argument(
            "city",
            patterns=[re.compile(r"(@[a-zA-Z0-9_]+)")],
            loader=lambda value, objects: objects.objects.get(value[1:]),
            command_printer=lambda x: f"@{x.id}",
            value_class=City,
        )
    )

    @override
    def to_string(self) -> str:
        if not self.name and self.city:
            return self.city.to_string()
        return super().to_string()


@dataclass
class ArtCenter(Place):
    """An art center."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(
        ["art_center"], "art_center"
    )


@dataclass
class Bank(Place):
    """A bank."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["bank"], "bank")


@dataclass
class Cafe(Place):
    """A cafe or some other place for having a meal."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["cafe"], "cafe")


@dataclass
class Clinic(Place):
    """A clinic, a hospital, or some other place for medical treatment."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(
        ["clinic"], "clinic"
    )


@dataclass
class Club(Place):
    """A club."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["club"], "club")


@dataclass
class Gym(Place):
    """A gym."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["gym"], "gym")


@dataclass
class Home(Place):
    """A place of permanent or temporary residence."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["home"], "home")


@dataclass
class Park(Place):
    """A park."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["park"], "park")


@dataclass
class Shop(Place):
    """A shop."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(["shop"], "shop")


@dataclass
class Station(Place):
    """A railway station."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(
        ["station"], "station"
    )


@dataclass
class University(Place):
    """A university."""

    arguments: ClassVar[Arguments] = Place.arguments.replace(
        ["university"], "university"
    )


def get_mastodon_link(handle: str) -> str | None:
    """Get URL of a Mastodon user page from the handle `user@instance`."""
    user, _, instance = handle.removeprefix("@").partition("@")
    if not user or not instance:
        return None
    return f"https://{instance}/@{user}"


SOCIAL_NETWORKS: dict[str, Callable[[str], str | None]] = {
    "telegram": "https://t.me/{}".format,
    "whatsapp": "https://wa.me/{}".format,
    "instagram": "https://www.instagram.com/{}/".format,
    "facebook": "https://www.facebook.com/{}".format,
    "mastodon": get_mastodon_link,
    "x": "https://x.com/{}".format,
    "bluesky": "https://bsky.app/profile/{}".format,
    "threads": "https://www.threads.net/@{}".format,
    "linkedin": "https://www.linkedin.com/in/{}/".format,
    "github": "https://github.com/{}".format,
    "youtube": "https://www.youtube.com/@{}".format,
}
"""Social networks and messengers: functions that get URLs of user pages, by
the key of the identifier of a person, e.g. `telegram` for `telegram: alice`.
Identifiers are written without `@`, except Mastodon handles:
`mastodon: alice@mastodon.social`."""


EMAIL_PATTERN: re.Pattern = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
"""E-mail address: `<local part>@<domain>`."""

PHONE_PATTERN: re.Pattern = re.compile(r"\+\d+")
"""Phone number in international format: `+` followed by digits."""


REFERENCES_PATTERN: re.Pattern = re.compile(r"@[a-zA-Z0-9_]+(,@[a-zA-Z0-9_]+)*")
"""Comma-separated object references, e.g. `@alice,@bob`."""


def parse_references(value: str) -> list[str]:
    """Get object identifiers from comma-separated references `@a,@b`."""
    if not REFERENCES_PATTERN.fullmatch(value):
        message: str = (
            f"Expected comma-separated object references `@a,@b`, got "
            f"`{value}`."
        )
        raise ChronicleArgumentError(message, token=value)
    return [x.removeprefix("@") for x in value.split(",")]


def format_references(objects: list[Object] | list[str]) -> str:
    """Get comma-separated references `@a,@b` to objects or identifiers."""
    return ",".join(
        f"@{x}" if isinstance(x, str) else x.to_reference() for x in objects
    )


@dataclass
class Organization(Object):
    """Organization: university, school, company, etc."""

    name: str | None = None
    """Name of the organization."""

    arguments: ClassVar[Arguments] = Arguments(
        ["org", "organization"], "org"
    ).add(Argument("name"))

    @classmethod
    @override
    def from_value(cls, value: str) -> Self:
        return cls("", name=value)

    @override
    def to_string(self) -> str:
        return unwrap_language(self.name) or self.id


def load_organizations(value: str, objects: "Objects") -> list[Organization]:
    """Get declared organizations from references `@a,@b`."""
    organizations: list[Organization] = []
    for id_ in parse_references(value):
        object_: Object = objects.get_object(id_)
        if not isinstance(object_, Organization):
            raise ChronicleObjectTypeError(id_, type(object_), Organization)
        organizations.append(object_)
    return organizations


@dataclass(frozen=True)
class Relation:
    """Kind of relation between two persons."""

    kind: str
    """Relation identifier, e.g. `friend`."""

    prefix: str
    """Argument prefix, e.g. `friends:`."""

    inverse: str | None = None
    """Kind of the same relation seen from the other person: `child` for
    `parent`.  `None` for symmetric relations, like `friend`."""


RELATIONS: dict[str, Relation] = {
    x.kind: x
    for x in [
        Relation("friend", "friends:"),
        Relation("partner", "partner:"),
        Relation("relative", "relatives:"),
        Relation("parent", "parents:", inverse="child"),
        Relation("child", "children:", inverse="parent"),
        Relation("sibling", "siblings:"),
        Relation("colleague", "colleagues:"),
        Relation("acquaintance", "knows:"),
    ]
}
"""Relations between persons by kind, e.g.
`person @john = John friends: @nina,@dasha parents: @mary`."""


@dataclass
class Person(Object):
    """Real human."""

    name: str | None = None
    """Person name in the form of `<first name> <second name>`."""

    birthday: Date | None = None
    """Person birthday."""

    email: str | None = None
    """E-mail address, e.g. `alice@example.com`."""

    phone: str | None = None
    """Phone number in international format, e.g. `+12025550123`."""

    social: dict[str, str] = field(default_factory=dict)
    """Identifiers in social networks and messengers by the network key from
    `SOCIAL_NETWORKS`, e.g. `{"telegram": "alice"}`."""

    organizations: list[Organization] = field(default_factory=list)
    """Organizations the person is related to: studies or works at, etc."""

    relations: dict[str, list[str]] = field(default_factory=dict)
    """Identifiers of related persons by relation kind from `RELATIONS`, e.g.
    `{"friend": ["nina", "dasha"]}`.  Identifiers are stored instead of
    objects, because related persons may be declared later, see
    `get_related`."""

    prefix: ClassVar[str | None] = "with"
    arguments: ClassVar[Arguments] = (
        Arguments(["person"], "person")
        .add(Argument("name"))
        .add(
            Argument(
                "social",
                keyed_prefixes={f"{x}:": x for x in SOCIAL_NETWORKS},
            )
        )
        .add_class_argument("birthday", Date)
        .add(
            Argument(
                "email",
                patterns=[EMAIL_PATTERN],
                extractors=[lambda groups: groups(0)],
            )
        )
        .add(
            Argument(
                "phone",
                patterns=[PHONE_PATTERN],
                extractors=[lambda groups: groups(0)],
            )
        )
        .add(
            Argument(
                "organizations",
                prefix="org:",
                loader=load_organizations,
                command_printer=format_references,
                value_class=Organization,
            )
        )
        .add(
            Argument(
                "relations",
                keyed_prefixes={x.prefix: x.kind for x in RELATIONS.values()},
                loader=lambda value, _: parse_references(value),
                command_printer=format_references,
            )
        )
    )

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("", name=value)

    def get_related(
        self, objects: "Objects", kind: str | None = None
    ) -> list["Person"]:
        """Get declared persons related to the person.

        :param kind: relation kind from `RELATIONS`, e.g. `friend`; all
            relations if not specified
        :raises ChronicleObjectNotFoundError: if a person is not declared
        :raises ChronicleObjectTypeError: if a related object is not a person
        """
        ids: list[str] = (
            self.relations.get(kind, [])
            if kind
            else [x for ids in self.relations.values() for x in ids]
        )
        related: list[Person] = []
        for id_ in ids:
            object_: Object = objects.get_object(id_)
            if not isinstance(object_, Person):
                raise ChronicleObjectTypeError(id_, type(object_), Person)
            related.append(object_)
        return related

    @override
    def to_string(self) -> str:
        return unwrap_language(self.name) or self.id

    def get_social_link(self, network: str) -> str | None:
        """Get URL of the person page in the social network or messenger.

        :param network: network name, e.g. `Telegram` or `telegram`
        """
        key: str = network.lower()
        if key not in SOCIAL_NETWORKS or key not in self.social:
            return None
        return SOCIAL_NETWORKS[key](self.social[key])


SERVICE_NAMES: dict[str, str] = {"duolingo": "Duolingo", "memrise": "Memrise"}


@dataclass
class Service(Object):
    """Service for watching, reading, listening, writing, or learning."""

    name: str | None = None
    """Name of the service."""

    color: Color | None = None
    """Main color of the service."""

    arguments: ClassVar[Arguments] = (
        Arguments(["service"], "service")
        .add(Argument("name"))
        .add(
            Argument(
                "color",
                prefix="color:",
                loader=lambda value, _: Color("#" + value),
            )
        )
    )
    prefix: ClassVar[str | None] = "using"

    def __hash__(self) -> int:
        return hash(self.id)

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("", name=value)


@dataclass
class Medication(Thing):
    """A medication."""

    title: str | None = None
    """Name of the medication."""

    arguments: ClassVar[Arguments] = (
        Arguments(["medication"], "medication").add(Argument("title"))
        + Thing.arguments
    )

    @override
    def to_string(self) -> str:
        return unwrap_language(self.title) or super().to_string()


@dataclass
class Notebook(Thing):
    """Notebook."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["notebook"], "notebook"
    )


@dataclass
class Card(Thing):
    """A bank card."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["card"], "card")


# Physical objects.


@dataclass
class Pen(Thing):
    """Pen or other writing instrument."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["pen"], "pen")


@dataclass
class Cup(Thing):
    """A cup."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["cup"], "cup")


@dataclass
class Device(Thing):
    """Some device."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["device"], "device"
    )


@dataclass
class Glasses(Thing):
    """Glasses."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["glasses"], "glasses"
    )


@dataclass
class Headphones(Device):
    """Headphones."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["headphones"], "headphones"
    )


@dataclass
class Computer(Device):
    """A computer, laptop or desktop."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["computer"], "computer"
    )


@dataclass
class Pack(Thing):
    """A pack, a bag, or some other container."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["pack"], "pack")


@dataclass
class Phone(Device):
    """A phone, a smartphone, or some other device for communication."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["phone"], "phone")


@dataclass
class Watch(Device):
    """A watch, a wristwatch, or some other device for telling time."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["watch"], "watch")


@dataclass
class Cable(Thing):
    """A cable, a wire, or some other device for connecting devices."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(["cable"], "cable")


@dataclass
class BookObject(Thing):
    """A physical printed book."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["book_object"], "book_object"
    )


@dataclass
class Document(Thing):
    """A document printed on paper."""

    arguments: ClassVar[Arguments] = Thing.arguments.replace(
        ["document"], "document"
    )


@dataclass
class Video(ArtObject):
    """Video, and artwork, not physical object as DVD."""

    title: str | None = None
    """Title of the video."""

    language: Language | None = None
    """Language of the video."""

    wikidata_id: int = 0
    """Integer Wikidata entity identifier (0 if unspecified)."""

    subject: Subject | None = None
    """Categorised subject."""

    def __hash__(self) -> int:
        return hash(f"{self.title}/{self.language}/{self.wikidata_id}")

    arguments: ClassVar[Arguments] = (
        Arguments(["video"], "video")
        .add(Argument("title"))
        .add_class_argument("language", Language)
        .add_class_argument("wikidata_id", WikidataId)
        .add_class_argument("subject", Subject)
    )

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls(value, title=value)


@dataclass
class Audio(Object):
    """Something to listen to: a podcast, an audiobook, or other audio.

    Audio of unknown kind, e.g. `listen "Some talk"`, is an `Audio` itself.
    """

    title: str | None = None
    """Title of the audio."""

    language: Language | None = None
    """Language of the audio."""

    @override
    def to_string(self) -> str:
        return self.title or f"(Unknown {self.get_type()})"

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("", title=value)

    def get_language(self) -> Language | None:
        """Get language of the audio."""
        return self.language

    arguments: ClassVar[Arguments] = (
        Arguments(["audio"], "audio")
        .add(Argument("title"))
        .add_class_argument("language", Language)
    )


@dataclass
class Podcast(Audio):
    """Episodic series of digital audio."""

    wikidata_id: WikidataId | None = None
    """Wikidata entity identifier (`None` if unspecified)."""

    author: str | None = None
    """The main speaker of the podcast."""

    is_adapted: bool = False
    """Whether the podcast uses simplified language for educational purposes."""

    service: Service | None = None
    """Service that is usually used to listen to the podcast."""

    @override
    def __hash__(self) -> int:
        return super().__hash__()

    @override
    def to_string(self) -> str:
        if self.title:
            return self.title

        return "Podcast"

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("", title=value)

    arguments: ClassVar[Arguments] = (
        Arguments(["podcast"], "podcast")
        .add(Argument("title"))
        .add_class_argument("language", Language)
        .add_class_argument("wikidata_id", WikidataId)
        .add_object_argument("service", Service)
    )


@dataclass
class Text(Object):
    """A book, a paper, or any other text or one of its translations.

    Text of unknown kind, e.g. `read "Some title"`, is a `Text` itself.
    """

    title: str | None = None
    """Title in language of the text."""

    language: Language | None = None
    """Language of the text was read.

    The language of the book or its translation.
    """

    wikidata_id: int = 0
    """Integer Wikidata entity identifier (0 if unspecified)."""

    volume: float | None = None
    """Number of pages.

    Since number of pages may vary from one printed book to another, this is an
    approximation. If there is no printed version of the book, number of pages
    may be approximated as number of symbols divided by 2000 (40 lines × 50
    symbols per line).
    """

    author: str | None = None
    """Original book author name (not translator)."""

    year: int | None = None
    """Year of the first publication of the book (not its translation)."""

    subject: Subject | None = None
    """Categorised subject, e.g. `/fiction`."""

    def __post_init__(self) -> None:
        assert self.volume is None or isinstance(self.volume, float)

    @override
    def __hash__(self) -> int:
        if self.title and self.author:
            return hash(self.title + "/" + self.author)
        if self.title:
            return hash(self.title)

        return 0

    @override
    def to_string(self) -> str:
        if self.title:
            return self.title

        return f"(Unknown {self.get_type()})"

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("", title=value)

    arguments: ClassVar[Arguments] = (
        Arguments(["text"], "text")
        .add(Argument("title", command_printer=str))
        .add(
            Argument(
                "volume",
                patterns=[re.compile(r"(\d*(\.\d*)?)p")],
                extractors=[lambda groups: float(groups(1))],
                command_printer=lambda x: str(x) + "p",
            )
        )
        .add_class_argument("language", Language)
        .add_class_argument("wikidata_id", WikidataId)
        .add_class_argument("subject", Subject)
    )


@dataclass(eq=False)
class Book(Text):
    """A book."""

    arguments: ClassVar[Arguments] = Text.arguments.replace(["book"], "book")


@dataclass(eq=False)
class Paper(Text):
    """A scientific paper or an article."""

    arguments: ClassVar[Arguments] = Text.arguments.replace(["paper"], "paper")


@dataclass
class Audiobook(Audio):
    """Audio version of the book."""

    book: Text | None = None
    """Text that was read aloud."""

    duration: Timedelta | None = None
    """Duration of the audiobook."""

    reader: str | None = None
    """Name of the reader of the audiobook."""

    @override
    def to_string(self) -> str:
        if self.book:
            return self.book.to_string()

        return "Audiobook"

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("", book=Book("", title=value))

    @override
    def get_language(self) -> Language | None:
        if self.book and self.book.language:
            return self.book.language
        return self.language

    arguments: ClassVar[Arguments] = (
        Arguments(["audiobook"], "audiobook")
        .add_object_argument("book", Text, inline_class=Book)
        .add_class_argument("duration", Timedelta)
        .add_class_argument("language", Language)
        .add(Argument("reader"))
    )


class Objects:
    """Collection of event-related object collections."""

    def __init__(self, objects: dict[str, Object] | None = None) -> None:
        self.objects: dict[str, Object] = objects or {}
        """Objects indexed by their identifiers."""

        self.prefix_to_class: dict[str, type[Object]] = {}
        """Prefixes to classes."""

        self.keys: Keys = Keys()
        """Declarations of user-defined keys of events and objects."""

        classes: list = Objects.get_classes(Object)
        for class_ in classes:
            for prefix in class_.arguments.prefixes:
                if prefix in self.prefix_to_class:
                    message: str = (
                        f"Prefix `{prefix}` in class `{class_.__name__}` is "
                        f"already used by `{self.prefix_to_class[prefix]}`."
                    )
                    raise ChronicleModelError(message)
                self.prefix_to_class[prefix] = class_

    @staticmethod
    def get_classes(class_: type) -> list:
        """Get all subclasses of a class."""

        classes: list = [class_]
        if class_.__subclasses__():
            for subclass in class_.__subclasses__():
                classes += Objects.get_classes(subclass)
        return classes

    def get_object(
        self, object_id: str, default: Object | None = None
    ) -> Object:
        """Retrieve object by its identifier.

        :param object_id: identifier of the object with or without `@` prefix
        """
        object_id = object_id.removeprefix("@")
        if object_id in self.objects:
            return self.objects[object_id]

        if default:
            self.objects[object_id] = default
            return default

        raise ChronicleObjectNotFoundError(object_id)

    def parse_command(self, command: str, tokens: list[str]) -> None:
        """Parse object from its declaration command."""

        prefix: str = tokens[0]
        id_: str = tokens[1]
        id_ = id_.removeprefix("@")

        message: str
        if prefix not in self.prefix_to_class:
            message = f"Class for objects with prefix `{prefix}` not found."
            raise ChronicleUnknownTypeError(message, prefix)

        object_class: type[Object] = self.prefix_to_class[prefix]
        try:
            fields, arguments = extract_fields(
                tokens[3:], object_class, prefix, self
            )
            data = object_class.arguments.parse(arguments, self)
        except ChronicleArgumentError as error:
            message = f"Error parsing command `{command}`: {error}"
            raise ChronicleParseError(message) from error

        # Create new object.
        new_object = object_class(id_, **data)
        new_object.fields = fields

        # Register new object.
        self.objects[id_] = new_object

    def get_commands(self) -> list[str]:
        """Get text representation of object commands."""

        commands: list[str] = []
        for id_, object_ in self.objects.items():
            commands.append(
                f"{object_.get_type()} {id_} = {object_.to_command()}"
            )
        return commands

    def fill_movie(self, object_: Video, cache_path: Path) -> None:
        """Fill Wikidata ID and other data for a movie."""

        if not object_.title:
            return

        object_data: dict = json.loads(
            get_data(
                cache_path / f"moving_image_{object_.title}@en.json",
                request_sparql,
                get_movie(object_.title),
            ).decode()
        )["results"]["bindings"]
        print(f"No Wikidata ID for movie {object_.title}.")
        if object_data:
            print("  Possible candidates:")
            items: list[WikidataItem] = [
                WikidataItem.from_id(
                    int(
                        x["item"]["value"][
                            len("http://www.wikidata.org/entity/Q") :
                        ]
                    ),
                    cache_path,
                )
                for x in object_data
            ]
            for index, item in enumerate(items):
                text: str = item.labels["en"]["value"]
                for a in item.get_claim(Property.TITLE, cache_path):
                    text += " - " + a["text"]
                for a in item.get_claim(Property.START_TIME, cache_path):
                    text += " - " + a["time"][1:5]
                for a in item.get_claim(Property.DIRECTOR, cache_path):
                    text += " - " + (a.labels["en"]["value"])
                for a in item.get_claim(Property.GENRE, cache_path):
                    text += " - " + (a.labels["en"]["value"])
                for a in item.get_claim(
                    Property.ORIGINAL_BROADCASTER, cache_path
                ):
                    text += " - " + (a.labels["en"]["value"])
                for a in item.get_claim(Property.DISTRIBUTED_BY, cache_path):
                    text += " - " + (a.labels["en"]["value"])
                for a in item.get_claim(
                    Property.ORIGINAL_LANGUAGE_OF_FILM_OR_TV, cache_path
                ):
                    text += " - " + (a.labels["en"]["value"])
                print(f"    {index + 1}.", text)
            index = int(input()) - 1
            object_.wikidata_id = items[index].wikidata_id

    def fill(self, cache_path: Path) -> None:
        """Fill data for all objects."""

        for object_ in self.objects.values():
            if isinstance(object_, Video):
                if object_.wikidata_id:
                    continue
                self.fill_movie(object_, cache_path)

    def has_object(self, id_: str) -> bool:
        """Check if the object with the given identifier exists."""
        return id_ in self.objects

    def set_object(self, id_: str, object_: Object) -> None:
        """Add new object to the collection."""
        self.objects[id_] = object_


@dataclass
class Project(Object):
    """Programming project."""

    title: str | None = None
    """Title of the project."""

    language: ProgrammingLanguage | None = None
    """Main programming language of the project."""

    arguments: ClassVar[Arguments] = (
        Arguments(["project"], "project")
        .add(Argument("title"))
        .add_class_argument("language", ProgrammingLanguage)
    )


@dataclass
class Ballet(Object):
    """Ballet performance."""

    title: str | None = None
    """Title of the ballet performance."""

    arguments: ClassVar[Arguments] = Arguments(["ballet"], "ballet").add(
        Argument("title")
    )

    def __hash__(self) -> int:
        return hash(self.title)

    def to_string(self) -> str:
        return self.title or "Ballet"


@dataclass
class Concert(Object):
    """Concert."""

    title: str | None = None
    """Title of the concert."""

    artist: str | None = None
    """Artist that performed."""

    arguments: ClassVar[Arguments] = (
        Arguments(["concert"], "concert")
        .add(Argument("title"))
        .add(Argument("artist", prefix="by"))
    )

    def __hash__(self) -> int:
        return hash(f"{self.title}.{self.artist}")

    def to_string(self) -> str:
        title: str = self.title or "Concert"
        return f"{title} by {self.artist}"


@dataclass
class Opera(Object):
    """Opera performance."""

    title: str | None = None
    """Title of the opera performance."""

    arguments: ClassVar[Arguments] = Arguments(["opera"], "opera").add(
        Argument("title")
    )

    def __hash__(self) -> int:
        return hash(self.title)

    def to_string(self) -> str:
        return self.title or "Opera"


@dataclass
class Standup(Object):
    """Standup comedy performance."""

    title: str | None = None
    """Title of the standup comedy performance."""

    artist: str | None = None
    """Artist that performed."""

    arguments: ClassVar[Arguments] = (
        Arguments(["standup"], "standup")
        .add(Argument("title"))
        .add(Argument("artist", prefix="by"))
    )

    def __hash__(self) -> int:
        return hash(f"{self.title}.{self.artist}")

    def to_string(self) -> str:
        title: str = self.title or "Standup"
        return f"{title} by {self.artist}"


def add_nutrient_arguments(arguments: Arguments) -> Arguments:
    """Add energy and nutrient arguments of food."""
    return (
        arguments.add(
            Argument(
                "energy",
                patterns=[re.compile(r"(\d+(?:\.\d+)?)kcal")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"{x}kcal",
            )
        )
        .add_class_argument("carbohydrates", Carbohydrates)
        .add_class_argument("protein", Protein)
        .add_class_argument("fat", Fat)
        .add_class_argument("saturated_fat", SaturatedFat)
        .add_class_argument("dairy_saturated_fat", DairySaturatedFat)
        .add_class_argument("fiber", Fiber)
        .add_class_argument("sugar", Sugar)
        .add_class_argument("added_sugar", AddedSugar)
        .add_class_argument("omega3", Omega3)
        .add_class_argument("calcium", Calcium)
        .add_class_argument("iron", Iron)
        .add_class_argument("vitamin_d", VitaminD)
        .add_class_argument("magnesium", Magnesium)
        .add_class_argument("zinc", Zinc)
        .add_class_argument("potassium", Potassium)
        .add_class_argument("sodium", Sodium)
        .add_class_argument("vitamin_c", VitaminC)
        .add_class_argument("vitamin_b12", VitaminB12)
        .add_class_argument("alcohol", Alcohol)
    )


@dataclass
class Food(Object):
    """Something to eat or drink: a dish or a drink.

    Has no command word of its own: food is declared as `dish` or `drink`.
    """

    title: str | None = None
    """Name of the food."""

    energy: float | None = None
    carbohydrates: Carbohydrates | None = None
    protein: Protein | None = None
    fat: Fat | None = None
    saturated_fat: SaturatedFat | None = None
    dairy_saturated_fat: DairySaturatedFat | None = None
    fiber: Fiber | None = None
    sugar: Sugar | None = None
    added_sugar: AddedSugar | None = None
    omega3: Omega3 | None = None
    calcium: Calcium | None = None
    iron: Iron | None = None
    vitamin_d: VitaminD | None = None
    magnesium: Magnesium | None = None
    zinc: Zinc | None = None
    potassium: Potassium | None = None
    sodium: Sodium | None = None
    vitamin_c: VitaminC | None = None
    vitamin_b12: VitaminB12 | None = None
    alcohol: Alcohol | None = None

    @override
    def to_string(self) -> str:
        return self.title or self.id or "food"

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls(value, title=value)

    arguments: ClassVar[Arguments] = Arguments([], "food")


@dataclass
class Drink(Food):
    """A drink or beverage."""

    liquid: float | None = None
    """Volume in millilitres."""

    arguments: ClassVar[Arguments] = add_nutrient_arguments(
        Arguments(["drink"], "drink")
        .add(Argument("title"))
        .add(
            Argument(
                "liquid",
                patterns=[re.compile(r"(\d+(?:\.\d+)?)ml")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"{x}ml",
            )
        )
    )


@dataclass
class Dish(Food):
    """A food dish or recipe."""

    ingredients: list[str] = field(default_factory=list)
    """List of ingredients."""

    weight: Weight | None = None
    """Weight of a standard serving."""

    liquid: Liquid | None = None

    @override
    def to_string(self) -> str:
        return self.title or self.id or "dish"

    @classmethod
    def from_value(cls, value: str) -> Self:
        return cls("CHRONICLE_DEFAULT_" + value, title=value)

    arguments: ClassVar[Arguments] = add_nutrient_arguments(
        Arguments(["dish"], "dish")
        .add(Argument("title"))
        .add_class_argument("weight", Weight)
        .add(
            Argument(
                "ingredients",
                patterns=[re.compile(r"\+([a-z_,]+)")],
                extractors=[lambda groups: groups(1).split(",")],
                command_printer=lambda x: "+" + ",".join(x),
            )
        )
    ).add_class_argument("liquid", Liquid)
