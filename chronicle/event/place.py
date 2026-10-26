"""Events representing being at some place."""

import logging
from dataclasses import dataclass, field
from typing import ClassVar

from chronicle.argument import Argument, Arguments
from chronicle.event.core import Event
from chronicle.objects.core import Object, Objects, Person, Place

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)


def load_place(value: str, objects: Objects) -> Place | None:
    """Get a declared place or create a new one from its description.

    Reference to a place that is not declared is ignored, so the event is kept.
    """
    if value.startswith("@"):
        place_id: str = value.split(" ")[0].removeprefix("@")
        found: Object | None = objects.objects.get(place_id)
        if not isinstance(found, Place):
            logger.warning("Place `@%s` is not declared.", place_id)
            return None
        return found

    place = Place.from_value(value)
    objects.set_object("CHRONICLE_DEFAULT_" + value, place)
    return place


@dataclass
class PlaceEvent(Event):
    """Event representing being at some place."""

    place: Place | None = None
    """Place where the event is occurred."""

    persons: list[Person] = field(default_factory=list)
    """Persons who the person was with."""

    arguments: ClassVar[Arguments] = (
        Arguments(["place"], "place")
        .add(
            Argument(
                "place",
                loader=load_place,
                command_printer=lambda x: f"@{x.id}",
            )
        )
        .add(
            Argument(
                "persons",
                prefix="with",
                loader=lambda value, _: [Person(x) for x in value.split(";")],
            )
        )
    )
    color: ClassVar[str] = "#CCCCCC"


@dataclass
class HomeEvent(PlaceEvent):
    """Event representing being at home."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["home"], "home"
    )
    color: ClassVar[str] = "#EEEEDD"


@dataclass
class HotelEvent(PlaceEvent):
    """Event representing being at a hotel."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["hotel"], "hotel"
    )
    color: ClassVar[str] = "#EEEEDD"


@dataclass
class BarEvent(PlaceEvent):
    """Event representing being at a bar."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["bar"], "bar"
    )
    color: ClassVar[str] = "#008800"


@dataclass
class CafeEvent(PlaceEvent):
    """Event representing being at a cafe."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["cafe"], "cafe"
    )
    color: ClassVar[str] = "#008800"


@dataclass
class CinemaEvent(PlaceEvent):
    """Event representing being at a cinema."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["cinema"], "cinema"
    )
    color: ClassVar[str] = "#008800"


@dataclass
class PharmacyEvent(PlaceEvent):
    """Event representing being at a pharmacy."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["pharmacy"], "pharmacy"
    )
    color: ClassVar[str] = "#FF8888"


@dataclass
class ClinicEvent(PlaceEvent):
    """Event representing being at a clinic."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["clinic"], "clinic"
    )
    color: ClassVar[str] = "#FF8888"


@dataclass
class ClubEvent(PlaceEvent):
    """Event representing being at a club."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["club"], "club"
    )
    color: ClassVar[str] = "#008800"


@dataclass
class TransportPlaceEvent(PlaceEvent):
    """Event representing being at a transport place."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["transport_place"], "transport_place"
    )
    color: ClassVar[str] = "#000088"


@dataclass
class PortEvent(TransportPlaceEvent):
    """Event representing being at a port."""

    arguments: ClassVar[Arguments] = TransportPlaceEvent.arguments.replace(
        ["port"], "port"
    )


@dataclass
class ShopEvent(PlaceEvent):
    """Event representing being at a shop."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["shop"], "shop"
    )
    color: ClassVar[str] = "#880088"


@dataclass
class UniversityEvent(PlaceEvent):
    """Event representing being at a university."""

    arguments: ClassVar[Arguments] = PlaceEvent.arguments.replace(
        ["university"], "university"
    )
    color: ClassVar[str] = "#CC0000"
