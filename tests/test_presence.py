"""Tests for days of presence in cities and countries."""

from datetime import date, datetime

from chronicle.event.place import PlaceEvent
from chronicle.objects.core import Airport
from chronicle.time import local_timezone
from chronicle.timeline import CommandParser
from chronicle.view.presence import Presence, get_presence

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

OBJECTS: str = """
country @am = Armenia
country @ae = "United Arab Emirates"
country @qa = Qatar
country @th = Thailand
country @uk = "United Kingdom"
city @yerevan = Yerevan in @am
city @dubai = Dubai in @ae
city @abu_dhabi = "Abu Dhabi" in @ae
city @doha = Doha in @qa
city @bangkok = Bangkok in @th
airport @evn = @yerevan
airport @dxb = @dubai
airport @doh = @doha
airport @bkk = @bangkok
home @rostomi = Rostomi
cafe @jazzve = Jazzve
"""


def get(commands: str, now: str) -> Presence:
    """Parse commands and compute presence up to the end of the `now` day."""
    parser: CommandParser = CommandParser()
    for command in (OBJECTS + commands).split("\n"):
        parser.parse_command(command)
    return get_presence(
        parser.timeline,
        datetime.fromisoformat(now + "T23:00").replace(tzinfo=local_timezone),
    )


def days(presence: Presence, id_: str) -> list[int]:
    """Get sorted days of month of presence in a city or a country."""
    places: dict[str, set[date]] = presence.cities | presence.countries
    return sorted(day.day for day in places.get(id_, set()))


def test_flight_extends_presence() -> None:
    """After a flight, the user stays at the destination."""
    presence = get(
        """
2024-01-03
12:20/15:25 flight FZ718 @evn/@dxb
2024-01-07
08:10/11:20 flight FZ717 @dxb/@evn
""",
        "2024-01-09",
    )
    assert days(presence, "am") == [3, 7, 8, 9]
    assert days(presence, "yerevan") == [3, 7, 8, 9]
    assert days(presence, "ae") == [3, 4, 5, 6, 7]
    assert days(presence, "dubai") == [3, 4, 5, 6, 7]


def test_place_event_with_country() -> None:
    """Being in a country extends presence, but the city is unknown."""
    presence = get(
        "2024-01-03 flight @evn/@dxb\n2024-01-05 place @uk", "2024-01-06"
    )
    assert days(presence, "ae") == [3, 4]
    assert days(presence, "uk") == [5, 6]
    assert days(presence, "dubai") == [3, 4]


def test_place_event_parse() -> None:
    """Place of a place event is not confused with persons."""
    parser: CommandParser = CommandParser()
    commands: str = (
        "2024-01-05 place @uk with @alice;@bob\n2024-01-06 home @undeclared"
    )
    for command in (OBJECTS + commands).split("\n"):
        parser.parse_command(command)
    first, second = parser.timeline.events
    assert isinstance(first, PlaceEvent)
    assert isinstance(second, PlaceEvent)
    assert first.place is parser.timeline.objects.objects["uk"]
    assert [person.id for person in first.persons] == ["@alice", "@bob"]
    assert second.place is None


def test_local_places_keep_location() -> None:
    """Places and trips without known city don't change the location."""
    presence = get(
        """
2024-01-03 flight @dxb/@evn
2024-01-04
10:00/10:20 taxi @rostomi/@jazzve
10:20/11:00 cafe @jazzve
""",
        "2024-01-05",
    )
    assert days(presence, "yerevan") == [3, 4, 5]
    assert not presence.unresolved


def test_intermediate_stop() -> None:
    """Intermediate stop of a round trip is counted."""
    presence = get(
        "2024-01-03 flight @evn/@dxb\n2024-01-04 bus @dubai/@abu_dhabi/@dubai",
        "2024-01-05",
    )
    assert days(presence, "abu_dhabi") == [4]
    assert days(presence, "dubai") == [3, 4, 5]
    assert days(presence, "ae") == [3, 4, 5]


def test_transit_is_not_counted() -> None:
    """Transit stop is not counted as a visited place."""
    presence = get(
        """
2024-01-03
14:00/16:10 flight @evn/@doh transit
20:05/2024-01-04T06:55 flight @doh/@bkk
""",
        "2024-01-05",
    )
    assert days(presence, "am") == [3]
    assert days(presence, "qa") == []
    assert days(presence, "th") == [4, 5]


def test_overnight_flight() -> None:
    """Origin is not counted on the day of arrival of an overnight flight."""
    presence = get(
        "2024-01-03T23:00/2024-01-04T05:00 flight @evn/@dxb", "2024-01-04"
    )
    assert days(presence, "am") == [3]
    assert days(presence, "ae") == [4]


def test_uncertain_time() -> None:
    """Event with uncertain time is treated as instant."""
    presence = get(
        "2023-12/2024-01 flight @evn/@dxb\n2024-01-03 flight @dxb/@evn",
        "2024-01-03",
    )
    assert min(presence.countries["ae"]) == date(2023, 12, 1)
    assert max(presence.countries["ae"]) == date(2024, 1, 3)
    assert days(presence, "am") == [1, 3]


def test_future_and_unknown() -> None:
    """Future events are ignored, undeclared places are reported."""
    presence = get(
        "2024-01-03 flight @evn/@dxb\n"
        "2024-01-04 bus @dubai/@nowhere\n"
        "2024-02-01 flight @dxb/@evn",
        "2024-01-05",
    )
    assert days(presence, "ae") == [3, 4, 5]
    assert days(presence, "am") == [3]
    assert presence.unresolved == {"nowhere"}


def test_airport_city() -> None:
    """Airport declaration refers to its city."""
    parser: CommandParser = CommandParser()
    for command in [*OBJECTS.split("\n"), "airport @xxx = @unknown lat: 1"]:
        parser.parse_command(command)
    objects = parser.timeline.objects.objects
    evn, xxx = objects["evn"], objects["xxx"]
    assert isinstance(evn, Airport)
    assert isinstance(xxx, Airport)
    assert evn.city is objects["yerevan"]
    assert xxx.city is None
    assert xxx.latitude == 1
