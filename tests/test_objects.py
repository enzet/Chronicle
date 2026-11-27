"""Tests for objects."""

import pytest

from chronicle.errors import (
    ChronicleError,
    ChronicleObjectNotFoundError,
    ChronicleObjectTypeError,
    ChronicleParseError,
    ChronicleUnknownTypeError,
)
from chronicle.event.art import ReadEvent
from chronicle.event.common import CookEvent
from chronicle.objects.clothes import Clothes, Coat, Shoes
from chronicle.objects.core import (
    Airport,
    ArtObject,
    Audiobook,
    Ballet,
    Book,
    City,
    Concert,
    Country,
    Dish,
    Drink,
    Lake,
    Mountain,
    Object,
    Objects,
    Opera,
    Organization,
    Paper,
    Person,
    Place,
    Podcast,
    Project,
    Sea,
    Service,
    Standup,
    Text,
    Thing,
    Video,
    camel_to_snake,
)
from chronicle.timeline import CommandParser, Timeline
from chronicle.value import Language, ProgrammingLanguage

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def parse(commands: str) -> Timeline:
    """Parse commands and return timeline."""
    parser: CommandParser = CommandParser()
    for command in commands.split("\n"):
        parser.parse_command(command)
    return parser.timeline


# `camel_to_snake`.


def test_camel_to_snake_simple() -> None:
    """`camel_to_snake` converts a simple CamelCase name."""
    assert camel_to_snake("Book") == "book"


def test_camel_to_snake_two_words() -> None:
    """`camel_to_snake` converts a two-word CamelCase name."""
    assert camel_to_snake("BookObject") == "book_object"


def test_camel_to_snake_three_words() -> None:
    """`camel_to_snake` converts a three-word CamelCase name."""
    assert camel_to_snake("ArtObject") == "art_object"


# Objects collection.


def test_objects_empty() -> None:
    """`Objects` starts with no objects."""
    objects: Objects = Objects()
    assert objects.objects == {}


def test_objects_get_existing() -> None:
    """`get_object` returns an existing object by id."""
    book = Book("idiot", title="Idiot")
    objects: Objects = Objects({"idiot": book})
    assert objects.get_object("idiot") is book


def test_objects_get_with_at_prefix() -> None:
    """`get_object` strips the `@` prefix from the id."""
    book = Book("idiot", title="Idiot")
    objects: Objects = Objects({"idiot": book})
    assert objects.get_object("@idiot") is book


def test_objects_get_missing_raises() -> None:
    """`get_object` raises `ChronicleObjectNotFoundError` for unknown id."""
    objects: Objects = Objects()
    with pytest.raises(ChronicleObjectNotFoundError):
        objects.get_object("missing")


def test_objects_get_with_default() -> None:
    """`get_object` stores and returns a default when object is missing."""
    book = Book("new", title="New Book")
    objects: Objects = Objects()
    result = objects.get_object("new", default=book)
    assert result is book
    assert objects.has_object("new")


def test_objects_has_object_true() -> None:
    """`has_object` returns True for an existing object."""
    objects: Objects = Objects({"x": Book("x")})
    assert objects.has_object("x")


def test_objects_has_object_false() -> None:
    """`has_object` returns False for a missing object."""
    objects: Objects = Objects()
    assert not objects.has_object("x")


def test_objects_set_object() -> None:
    """`set_object` adds a new object to the collection."""
    objects: Objects = Objects()
    book = Book("b", title="B")
    objects.set_object("b", book)
    assert objects.get_object("b") is book


def test_objects_parse_command_book() -> None:
    """`parse_command` registers a Book from a declaration command."""
    objects: Objects = Objects()
    command: str = "book @idiot = Idiot .ru"
    tokens: list[str] = list[str](command.split())
    objects.parse_command(command, tokens)
    assert objects.has_object("idiot")
    book = objects.get_object("idiot")
    assert isinstance(book, Book)
    assert book.title == "Idiot"


def test_objects_parse_command_unknown_prefix_raises() -> None:
    """`parse_command` raises for an unknown prefix."""
    objects: Objects = Objects()
    with pytest.raises(ChronicleUnknownTypeError):
        objects.parse_command("unknown @x = foo", ["unknown", "@x", "=", "foo"])


def test_objects_get_classes() -> None:
    """`get_classes` returns a list that includes `Object` and subclasses."""
    classes = Objects.get_classes(Object)
    assert Object in classes
    assert Book in classes
    assert Place in classes
    assert Thing in classes


# `Object.get_type`.


def test_object_get_type_book() -> None:
    """`get_type` returns the correct type string for `Book`."""
    assert Book("b").get_type() == "book"


def test_object_get_type_art_object() -> None:
    """`get_type` returns the correct type string for `ArtObject`."""
    assert ArtObject("a").get_type() == "art_object"


def test_object_get_type_video() -> None:
    """`get_type` returns the correct type string for `Video`."""
    assert Video("v").get_type() == "video"


# `Object.__hash__`.


def test_object_hash_uses_id() -> None:
    """Two objects with the same id have the same hash."""
    assert hash(Object("abc")) == hash(Object("abc"))


def test_object_hash_different_ids() -> None:
    """Two objects with different ids have different hashes."""
    assert hash(Object("a")) != hash(Object("b"))


# Book.


def test_book_to_string_with_title() -> None:
    """`to_string` returns the book title."""
    assert Book("b", title="Idiot").to_string() == "Idiot"


def test_book_to_string_without_title() -> None:
    """`to_string` returns a placeholder when title is None."""
    assert Book("b").to_string() == "(Unknown book)"


def test_book_hash_with_title_and_author() -> None:
    """`__hash__` uses title + author when both are set."""
    b1 = Book("x", title="Idiot", author="Dostoevsky")
    b2 = Book("y", title="Idiot", author="Dostoevsky")
    assert hash(b1) == hash(b2)


def test_book_hash_title_only() -> None:
    """`__hash__` uses title only when author is missing."""
    b1 = Book("x", title="Idiot")
    b2 = Book("y", title="Idiot")
    assert hash(b1) == hash(b2)


def test_book_from_value() -> None:
    """`from_value` creates a Book with the given title."""
    book = Book.from_value("Idiot")
    assert book.title == "Idiot"


def test_book_volume_is_float() -> None:
    """`__post_init__` asserts that volume is float when set."""
    book = Book("b", volume=300.0)
    assert book.volume == 300.0  # noqa: PLR2004


# Audiobook.


def test_audiobook_to_string_with_book() -> None:
    """`to_string` returns the book title from the embedded book."""
    book = Book("b", title="Idiot")
    audio = Audiobook("a", book=book)
    assert audio.to_string() == "Idiot"


def test_audiobook_to_string_without_book() -> None:
    """`to_string` returns 'Audiobook' when book is None."""
    assert Audiobook("a").to_string() == "Audiobook"


def test_audiobook_from_value() -> None:
    """`from_value` creates an Audiobook whose embedded book has the title."""
    audio = Audiobook.from_value("Idiot")
    assert audio.book is not None
    assert audio.book.title == "Idiot"


def test_audiobook_get_language_from_book() -> None:
    """`get_language` returns the language from the embedded book."""
    book = Book("b", language=Language("ru"))
    audio = Audiobook("a", book=book)
    assert audio.get_language() == Language("ru")


def test_audiobook_get_language_own() -> None:
    """`get_language` falls back to own language when book has none."""
    book = Book("b")
    audio = Audiobook("a", book=book, language=Language("en"))
    assert audio.get_language() == Language("en")


def test_audiobook_get_language_none() -> None:
    """`get_language` returns None when neither the book nor language is set."""
    assert Audiobook("a").get_language() is None


# Video


def test_video_from_value() -> None:
    """`from_value` creates a Video with id and title equal to the value."""
    v = Video.from_value("Elite")
    assert v.id == "Elite"
    assert v.title == "Elite"


def test_video_hash() -> None:
    """Two `Video` objects should have equal hashes."""
    v1 = Video("v1", title="Elite", language=Language("es"), wikidata_id=0)
    v2 = Video("v2", title="Elite", language=Language("es"), wikidata_id=0)
    assert hash(v1) == hash(v2)


# Person.


def test_person_from_value() -> None:
    """`from_value` creates a Person with the given name."""
    p = Person.from_value("Alice")
    assert p.name == "Alice"


def test_person_organizations_and_relations() -> None:
    """Person refers to declared organizations and to friends."""
    timeline: Timeline = parse(
        'org @msu = "Lomonosov Moscow State University"\n'
        'org @school27 = "School 27"\n'
        "person @john = John org: @msu friends: @nina,@dasha\n"
        "person @peter = Peter org: @msu,@school27\n"
        "person @nina = Nina friends: @john\n"
        "person @dasha = Dasha"
    )
    objects: Objects = timeline.objects
    john: Person = objects.get_object("john")
    peter: Person = objects.get_object("peter")
    msu: Organization = objects.get_object("msu")

    assert msu.name == "Lomonosov Moscow State University"
    assert john.organizations == [msu]
    assert peter.organizations == [msu, objects.get_object("school27")]
    assert john.relations == {"friend": ["nina", "dasha"]}
    assert [x.name for x in john.get_related(objects)] == ["Nina", "Dasha"]
    assert john.to_command() == "John org: @msu friends: @nina,@dasha"
    assert peter.to_command() == "Peter org: @msu,@school27"


@pytest.mark.parametrize(
    "command",
    [
        "person @alice = Alice org: @bob",
        "person @alice = Alice org: @unknown",
        "person @alice = Alice org: msu",
        "person @alice = Alice friends: bob",
    ],
)
def test_person_wrong_references(command: str) -> None:
    """Organizations should be declared, references should start with `@`."""
    with pytest.raises(ChronicleError):
        parse(f"person @bob = Bob\n{command}")


def test_person_friend_is_not_person() -> None:
    """Friends should be persons."""
    timeline: Timeline = parse(
        "org @msu = MSU\nperson @alice = Alice friends: @msu"
    )
    alice: Person = timeline.objects.get_object("alice")
    with pytest.raises(ChronicleObjectTypeError):
        alice.get_related(timeline.objects)


def test_person_relations_round_trip() -> None:
    """All relation kinds are parsed and written back."""
    command: str = (
        "John friends: @a,@b partner: @c relatives: @d parents: @e,@f "
        "children: @g siblings: @h colleagues: @i knows: @j"
    )
    timeline: Timeline = parse(f"person @john = {command}")
    john: Person = timeline.objects.get_object("john")
    assert john.relations["parent"] == ["e", "f"]
    assert john.relations["acquaintance"] == ["j"]
    assert john.to_command() == command


# Service.


def test_service_from_value() -> None:
    """`from_value` creates a Service with the given name."""
    s = Service.from_value("Duolingo")
    assert s.name == "Duolingo"


# Podcast.


def test_podcast_to_string_with_title() -> None:
    """`to_string` returns the podcast title."""
    assert Podcast("p", title="Inner French").to_string() == "Inner French"


def test_podcast_to_string_without_title() -> None:
    """`to_string` returns 'Podcast' when title is None."""
    assert Podcast("p").to_string() == "Podcast"


def test_podcast_from_value() -> None:
    """`from_value` creates a Podcast with the given title."""
    p = Podcast.from_value("Inner French")
    assert p.title == "Inner French"


# Ballet / Opera / Concert / Standup.


def test_ballet_to_string() -> None:
    """`to_string` returns the ballet title."""
    assert Ballet("b", title="Swan Lake").to_string() == "Swan Lake"


def test_ballet_to_string_no_title() -> None:
    """`to_string` returns 'Ballet' when title is None."""
    assert Ballet("b").to_string() == "Ballet"


def test_opera_to_string() -> None:
    """`to_string` returns the opera title."""
    assert Opera("o", title="Carmen").to_string() == "Carmen"


def test_concert_to_string() -> None:
    """`to_string` includes title and artist."""
    c = Concert("c", title="World Tour", artist="The Beatles")
    assert c.to_string() == "World Tour by The Beatles"


def test_standup_to_string() -> None:
    """`to_string` includes title and artist."""
    s = Standup("s", title="Live", artist="Dave Chappelle")
    assert s.to_string() == "Live by Dave Chappelle"


# Project.


def test_project_parse() -> None:
    """Parsing a project declaration registers it in the timeline."""
    timeline = parse("project @linux = Linux .c")
    objects = timeline.objects.objects
    assert isinstance(objects["linux"], Project)
    assert objects["linux"].title == "Linux"
    assert objects["linux"].language == ProgrammingLanguage("c")


def test_objects_parse_tags() -> None:
    """Objects of any class accept tags."""
    timeline = parse(
        """
        project @linux = Linux .c !work
        coat @coat = Coat !winter,warm
        person @alice = Alice !friend
        dish @soup = Soup !home
        """
    )
    objects = timeline.objects.objects
    assert objects["linux"].tags == {"work"}
    assert objects["coat"].tags == {"winter", "warm"}
    assert objects["alice"].tags == {"friend"}
    assert objects["soup"].tags == {"home"}
    assert objects["linux"].to_command() == "Linux .c !work"


def test_object_classes_have_one_tags_argument() -> None:
    """Every object class has exactly one tags argument."""
    for class_ in Objects.get_classes(Object):
        keys = [x.key for x in class_.arguments.arguments]
        assert keys.count("tags") == 1, class_.__name__


def test_thing_parse_rose_color() -> None:
    """Rose is not a web color name, but is supported as a thing color."""
    timeline = parse("thing @scarf = rose Scarf")
    scarf = timeline.objects.objects["scarf"]
    assert isinstance(scarf, Thing)
    assert scarf.name == "Scarf"
    assert scarf.color is not None
    assert scarf.color.hex_l == "#ffbbbb"


# Place subclasses.


def test_city_parse() -> None:
    """Parsing a city declaration registers it with a country reference."""
    timeline = parse("country @fr = France\ncity @paris = Paris in @fr")
    objects = timeline.objects.objects
    assert isinstance(objects["paris"], City)
    assert objects["paris"].name == "Paris"
    assert isinstance(objects["paris"].country, Country)
    assert objects["paris"].country.name == "France"


def test_mountain_parse() -> None:
    """Parsing a mountain declaration captures height."""
    timeline = parse("mountain @everest = Everest 8849m")
    objects = timeline.objects.objects
    assert isinstance(objects["everest"], Mountain)
    assert objects["everest"].name == "Everest"
    assert objects["everest"].height == 8849.0  # noqa: PLR2004


def test_lake_and_sea_parse() -> None:
    """Parsing lake and sea declarations registers them as places."""
    timeline = parse("lake @sevan = Sevan lat: 40.3 lon: 45.3\nsea @red = Red")
    objects = timeline.objects.objects
    assert isinstance(objects["sevan"], Lake)
    assert objects["sevan"].name == "Sevan"
    assert objects["sevan"].latitude == 40.3  # noqa: PLR2004
    assert isinstance(objects["red"], Sea)
    assert objects["red"].name == "Red"


def test_airport_parse() -> None:
    """Parsing an airport declaration registers it."""
    timeline = parse("airport @cdg = CDG")
    objects = timeline.objects.objects
    assert isinstance(objects["cdg"], Airport)


# Clothes.


def test_clothes_parse_with_size() -> None:
    """Parsing a clothes declaration captures size."""
    timeline = parse('clothes @shirt = "My Shirt" M')
    objects = timeline.objects.objects
    assert isinstance(objects["shirt"], Clothes)
    assert objects["shirt"].name == "My Shirt"
    assert objects["shirt"].size == "M"


def test_clothes_parse_with_article() -> None:
    """Parsing a clothes declaration captures article number."""
    timeline = parse('coat @coat1 = "Winter Coat" article: ABC123')
    objects = timeline.objects.objects
    assert isinstance(objects["coat1"], Coat)
    assert objects["coat1"].art == "ABC123"


def test_shoes_parse() -> None:
    """Parsing a shoes declaration registers a Shoes object."""
    timeline = parse('shoes @nikes = "Nike Air" L')
    objects = timeline.objects.objects
    assert isinstance(objects["nikes"], Shoes)
    assert objects["nikes"].size == "L"


# Dish.


def test_dish_parse_title_only() -> None:
    """Parsing a dish declaration with title registers it."""
    timeline = parse("dish @borsch = Borsch")
    objects = timeline.objects.objects
    assert isinstance(objects["borsch"], Dish)
    assert objects["borsch"].title == "Borsch"
    assert objects["borsch"].ingredients == []


def test_dish_parse_with_ingredients() -> None:
    """Parsing a dish declaration with ingredients captures the list."""
    timeline = parse("dish @borsch = Borsch +beetroot,cabbage,potato")
    objects = timeline.objects.objects
    assert isinstance(objects["borsch"], Dish)
    assert objects["borsch"].ingredients == ["beetroot", "cabbage", "potato"]


def test_dish_parse_single_ingredient() -> None:
    """Parsing a dish with one ingredient captures it as a one-element list."""
    timeline = parse("dish @tea = Tea +water")
    objects = timeline.objects.objects
    assert isinstance(objects["tea"], Dish)
    assert objects["tea"].ingredients == ["water"]


# CookEvent with Dish.


def test_cook_event_inline_dish() -> None:
    """Cook event with an inline dish name registers a Dish object."""
    timeline = parse("2000-01-01\ncook Borsch")
    events = timeline.events
    assert len(events) == 1
    event = events[0]
    assert isinstance(event, CookEvent)
    assert isinstance(event.food, Dish)
    assert event.food.title == "Borsch"


def test_cook_event_dish_reference() -> None:
    """Cook event using a pre-defined dish object reference."""
    timeline = parse(
        "dish @borsch = Borsch +beetroot,cabbage,potato\n"
        "2000-01-01\n"
        "cook @borsch"
    )
    events = timeline.events
    assert len(events) == 1
    event = events[0]
    assert isinstance(event, CookEvent)
    assert isinstance(event.food, Dish)
    assert event.food.title == "Borsch"
    assert event.food.ingredients == ["beetroot", "cabbage", "potato"]


# `get_commands` round-trip.


def test_get_commands_book() -> None:
    """`get_commands` produces a reconstructable command for a Book."""
    timeline = parse("book idiot = Idiot 600.0p .ru")
    commands = timeline.objects.get_commands()
    assert len(commands) == 1
    assert "idiot" in commands[0]
    assert "Idiot" in commands[0]


def test_person_messenger_prefixes() -> None:
    """Person declaration uses full messenger prefixes."""
    timeline = parse(
        "person @alice = Alice telegram: alice whatsapp: 123 "
        "instagram: alice.photos"
    )
    alice = timeline.objects.objects["alice"]
    assert isinstance(alice, Person)
    assert alice.social == {
        "telegram": "alice",
        "whatsapp": "123",
        "instagram": "alice.photos",
    }
    assert alice.get_social_link("Instagram") == (
        "https://www.instagram.com/alice.photos/"
    )
    assert alice.get_social_link("Telegram") == "https://t.me/alice"
    assert alice.get_social_link("Mastodon") is None


@pytest.mark.parametrize(
    ("declaration", "network", "link"),
    [
        (
            "facebook: bob.smith",
            "Facebook",
            "https://www.facebook.com/bob.smith",
        ),
        ("x: bob", "X", "https://x.com/bob"),
        (
            "mastodon: bob@mastodon.social",
            "Mastodon",
            "https://mastodon.social/@bob",
        ),
        (
            "bluesky: bob.bsky.social",
            "Bluesky",
            "https://bsky.app/profile/bob.bsky.social",
        ),
        ("github: bob", "GitHub", "https://github.com/bob"),
    ],
)
def test_person_social_links(declaration: str, network: str, link: str) -> None:
    """Social identifiers give links to user pages."""
    person = parse(f"person @bob = Bob {declaration}").objects.objects["bob"]
    assert isinstance(person, Person)
    assert person.get_social_link(network) == link


def test_person_mastodon_without_instance() -> None:
    """Mastodon handle without an instance gives no link."""
    person = parse("person @bob = Bob mastodon: bob").objects.objects["bob"]
    assert isinstance(person, Person)
    assert person.get_social_link("Mastodon") is None


def test_person_social_round_trip() -> None:
    """Social identifiers are written back with their prefixes."""
    timeline = parse("person @bob = Bob whatsapp: 123 telegram: bob")
    assert timeline.objects.objects["bob"].to_command() == (
        "Bob telegram: bob whatsapp: 123"
    )


def test_person_social_prefix_twice() -> None:
    """The same social network prefix cannot be used twice."""
    with pytest.raises(ChronicleParseError, match="used twice"):
        parse("person @bob = Bob telegram: bob telegram: robert")


def test_thing_full_prefixes() -> None:
    """Thing declaration uses `expires:`, `temperature:`, and `retired:`."""
    timeline = parse(
        "thing @card = Card expires: 2030-03 temperature: cold\n"
        "thing @old = Old retired: 2024-01-01\n"
        "thing @older = Older retired"
    )
    objects = timeline.objects.objects
    assert objects["card"].expired is not None
    assert objects["card"].temperature == "cold"
    assert objects["old"].retired
    assert objects["older"].retired


@pytest.mark.parametrize(
    "command",
    [
        "thing @x = X exp: 2030-03",
        "thing @x = X temp: cold",
        "person @x = X tg: x",
        "coat @x = X art: ABC123",
        "thing @x = X retired:2024-01-01",
    ],
)
def test_old_prefixes_are_rejected(command: str) -> None:
    """Abbreviated and attached prefixes are no longer accepted."""
    with pytest.raises(ChronicleParseError):
        parse(command)


def test_cook_event_drink_reference() -> None:
    """Cook event accepts drinks too."""
    timeline = parse('drink @tea = "Black tea"\n2000-01-01\ncook @tea')
    event = timeline.events[0]
    assert isinstance(event, CookEvent)
    assert isinstance(event.food, Drink)
    assert event.to_command() == "cook @tea"


# Texts: books, papers, and texts of unknown kind.


def test_read_text_kinds() -> None:
    """Read event accepts books, papers, and inline texts."""
    timeline = parse(
        "book @idiot = Idiot .ru\n"
        'paper @attention = "Attention Is All You Need" .en\n'
        "2000-01-01\n"
        "read @idiot\n"
        "read @attention 1/15p\n"
        'read "Some article"'
    )
    texts = [event.text for event in timeline.events]
    assert all(isinstance(event, ReadEvent) for event in timeline.events)
    assert [type(x) for x in texts] == [Book, Paper, Text]
    assert timeline.events[1].to_command() == "read @attention 1/15p"
    assert timeline.events[1].get_language() == Language("en")


def test_read_wrong_object() -> None:
    """Read event does not accept objects that are not texts."""
    with pytest.raises(ChronicleObjectTypeError, match="expected `Text`"):
        parse("person @alice = Alice\n2000-01-01\nread @alice")


def test_text_subclasses_are_hashable() -> None:
    """Books and papers are hashable and equal by value, as texts."""
    assert hash(Book("a", title="Idiot")) == hash(Text("b", title="Idiot"))
    assert Paper("p").to_string() == "(Unknown paper)"
    assert {Book("a", title="X"): 1}[Book("a", title="X")] == 1


def test_write_links_social_page() -> None:
    """Writing using a messenger links the person page in it."""
    timeline = parse(
        "person @bob = Bob instagram: bob.photos\n"
        "service @instagram = Instagram\n"
        "2026-01-01\n"
        "write with @bob using @instagram"
    )
    assert (
        '<a href="https://www.instagram.com/bob.photos/">Bob</a>'
        in timeline.events[0].to_html(timeline.objects)
    )


def test_person_email_and_phone() -> None:
    """Person may have e-mail and phone number."""
    timeline: Timeline = Timeline()
    CommandParser(timeline).parse_command(
        'person @alice = "Alice" alice@example.com +12025550123 '
        "mastodon: alice@mastodon.social"
    )
    alice = timeline.objects.get_object("alice")
    assert isinstance(alice, Person)
    assert alice.email == "alice@example.com"
    assert alice.phone == "+12025550123"
    assert alice.social == {"mastodon": "alice@mastodon.social"}
    assert Person.arguments.to_command_parts(alice) == [
        "Alice",
        "mastodon: alice@mastodon.social",
        "alice@example.com",
        "+12025550123",
    ]
