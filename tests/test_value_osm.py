"""Tests for OSM value type."""

import pytest

from chronicle.errors import ChronicleValueError
from chronicle.objects.core import Place
from chronicle.timeline import CommandParser, Timeline
from chronicle.value import OSM

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def test_osm_from_prefixed() -> None:
    """`from_prefixed` parses all three OSM fields into an OSM instance."""
    result = OSM.from_prefixed("way/123456/3")
    assert isinstance(result, OSM)
    assert result.type == "way"
    assert result.id == 123456  # noqa: PLR2004
    assert result.version == 3  # noqa: PLR2004


def test_osm_from_prefixed_node() -> None:
    """`from_prefixed` handles 'node' type."""
    result = OSM.from_prefixed("node/42/1")
    assert result.type == "node"
    assert result.id == 42  # noqa: PLR2004
    assert result.version == 1


def test_osm_from_prefixed_no_match_raises() -> None:
    """`from_prefixed` raises `ChronicleValueError` for a malformed value."""
    with pytest.raises(ChronicleValueError):
        OSM.from_prefixed("way/123456")


def test_osm_to_command() -> None:
    """OSM value is written with a separate `osm:` prefix."""
    assert OSM("way", 123456, 3).to_command() == "osm: way/123456/3"


def test_osm_place_declaration() -> None:
    """Place declaration takes OSM object after a separate `osm:` prefix."""
    timeline = Timeline()
    CommandParser(timeline).parse_command("place @cafe = Cafe osm: way/12/3")
    place = timeline.objects.objects["cafe"]
    assert isinstance(place, Place)
    assert place.osm == OSM("way", 12, 3)
