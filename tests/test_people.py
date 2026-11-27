"""Tests for the graph of persons and their relations."""

import math

from chronicle.objects.core import Objects
from chronicle.timeline import CommandParser
from chronicle.view.people import (
    MEMBER,
    Edge,
    PeopleGraph,
    build_graph,
    compute_layout,
    draw_svg,
    get_avatar_color,
    get_components,
    get_initials,
    normalize_edge,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

MIN_DISTANCE: float = 0.1
"""Minimal distance between nodes in units of the optimal distance."""


def parse(commands: str) -> Objects:
    """Parse object declarations."""
    parser: CommandParser = CommandParser()
    for command in commands.split("\n"):
        parser.parse_command(command)
    return parser.timeline.objects


DECLARATIONS: str = (
    "org @msu = MSU\n"
    "person @john = John org: @msu friends: @nina parents: @mary\n"
    "person @nina = Nina friends: @john\n"
    "person @mary = Mary children: @john\n"
    "person @alex = Alex friends: @sam\n"
    "person @sam = Sam\n"
    "person @lonely = Lonely"
)


def test_normalize_symmetric_edge() -> None:
    """Symmetric relation is the same from both sides."""
    assert normalize_edge("b", "a", "friend") == Edge("a", "b", "friend")
    assert normalize_edge("a", "b", "friend") == Edge("a", "b", "friend")


def test_normalize_directed_edge() -> None:
    """`parents:` and `children:` produce the same parent → child edge."""
    assert normalize_edge("john", "mary", "parent") == Edge(
        "mary", "john", "child"
    )
    assert normalize_edge("mary", "john", "child") == Edge(
        "mary", "john", "child"
    )


def test_build_graph() -> None:
    """Relations declared from both sides are merged."""
    graph: PeopleGraph = build_graph(parse(DECLARATIONS))
    assert set(graph.nodes) == {"john", "nina", "mary", "msu", "alex", "sam"}
    assert graph.nodes["msu"].kind == "organization"
    assert set(graph.edges) == {
        Edge("john", "nina", "friend"),
        Edge("mary", "john", "child"),
        Edge("john", "msu", MEMBER),
        Edge("alex", "sam", "friend"),
    }


def test_build_graph_options() -> None:
    """Isolated persons and organizations are optional."""
    objects: Objects = parse(DECLARATIONS)
    assert "lonely" in build_graph(objects, include_isolated=True).nodes
    graph: PeopleGraph = build_graph(objects, include_organizations=False)
    assert "msu" not in graph.nodes
    assert all(x.kind != MEMBER for x in graph.edges)


def test_undeclared_person() -> None:
    """Undeclared persons are drawn as unknown nodes."""
    graph: PeopleGraph = build_graph(parse("person @a = A friends: @b"))
    assert graph.nodes["b"].kind == "unknown"


def test_components() -> None:
    """Connected components are sorted by size."""
    graph: PeopleGraph = build_graph(parse(DECLARATIONS))
    assert get_components(graph) == [
        ["john", "mary", "msu", "nina"],
        ["alex", "sam"],
    ]


def test_layout() -> None:
    """Layout is deterministic and does not place nodes at the same point."""
    graph: PeopleGraph = build_graph(parse(DECLARATIONS), include_isolated=True)
    positions: dict[str, tuple[float, float]] = compute_layout(graph)
    assert positions == compute_layout(graph)
    assert set(positions) == set(graph.nodes)
    points: list[tuple[float, float]] = list(positions.values())
    assert all(
        math.dist(a, b) > MIN_DISTANCE
        for i, a in enumerate(points)
        for b in points[i + 1 :]
    )


def test_draw_svg() -> None:
    """Image contains names and the legend of used relations only."""
    graph: PeopleGraph = build_graph(parse(DECLARATIONS))
    svg: str = draw_svg(graph, compute_layout(graph))
    assert svg.startswith("<svg")
    assert "<title>John (@john)</title>" in svg
    assert ">Jo</text>" in svg
    assert ">John</text>" not in svg
    assert ">friends</text>" in svg
    assert ">colleagues</text>" not in svg


def test_draw_empty_svg() -> None:
    """Graph without relations is drawn with a message."""
    graph: PeopleGraph = build_graph(parse("person @a = A"))
    assert "No relations" in draw_svg(graph, compute_layout(graph))


def test_draw_svg_with_names() -> None:
    """Names under avatars are optional."""
    graph: PeopleGraph = build_graph(parse(DECLARATIONS))
    svg: str = draw_svg(graph, compute_layout(graph), show_names=True)
    assert ">John</text>" in svg


def test_initials() -> None:
    """Avatars show two letters."""
    assert get_initials("John Smith") == "JS"
    assert get_initials("John") == "Jo"
    assert get_initials("J") == "J"
    assert get_initials("Сергей Вартанов") == "СВ"
    assert get_initials("Lomonosov Moscow State University") == "LM"
    assert get_initials("University of Oxford") == "UO"
    assert get_initials("School 27") == "S2"
    assert get_initials("") == "?"


def test_avatar_color_is_stable() -> None:
    """Avatar color depends only on the identifier."""
    assert get_avatar_color("john") == get_avatar_color("john")
