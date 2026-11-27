"""Graph of persons, their relations, and organizations.

Nodes are persons and organizations, edges are relations between persons
(`friends: @nina`, `parents: @mary`, see `RELATIONS`) and memberships of
persons in organizations (`org: @msu`).  Nodes are placed with the
Fruchterman-Reingold force-directed algorithm: all nodes repel each other,
connected nodes attract each other, and a weak gravity keeps disconnected
groups together.  The result is drawn as an SVG image.
"""

import html
import logging
import math
import random
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from chronicle.objects.core import (
    RELATIONS,
    Object,
    Objects,
    Organization,
    Person,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)

MEMBER: str = "member"
"""Kind of edges between a person and an organization."""

EDGE_STYLES: dict[str, tuple[str, str]] = {
    "partner": ("#e5484d", "partners"),
    "child": ("#e8833a", "parent → child"),
    "sibling": ("#d6a91f", "siblings"),
    "relative": ("#d65db1", "relatives"),
    "friend": ("#3e8ef7", "friends"),
    "colleague": ("#8e6cef", "colleagues"),
    "acquaintance": ("#9aa0a6", "acquaintances"),
    MEMBER: ("#22a699", "organization"),
}
"""Colors and legend labels of edges by kind, in the legend order."""

EDGE_WEIGHTS: dict[str, float] = {
    "partner": 3.0,
    "child": 2.0,
    "sibling": 2.0,
    "relative": 1.5,
    MEMBER: 0.5,
}
"""Attraction strengths of edges by kind: close relatives are placed closer.
The default weight is 1."""

WIDTH: float = 1200.0
"""Maximum width of the image without the legend, unless the graph is too
large to fit with `MIN_UNIT`."""

PADDING: float = 30.0
"""Space around the graph for avatars."""

NAMES_PADDING: float = 80.0
"""Space around the graph for avatars and names under them."""

MAX_UNIT: float = 65.0
"""Maximum distance between connected nodes in pixels."""

MIN_UNIT: float = 45.0
"""Minimum distance between connected nodes in pixels.  Large graphs make the
image wider instead, so that avatars do not overlap."""

AVATAR_COLORS: list[str] = [
    "#e5484d",
    "#e8833a",
    "#c29a10",
    "#46a758",
    "#0090ff",
    "#3e63dd",
    "#8e4ec6",
    "#d6409f",
    "#7d6b5d",
]
"""Background colors of person avatars, white initials are readable on all
of them in both light and dark modes.  Teal is reserved for organizations."""


@dataclass
class Node:
    """Person, organization, or a referenced but not declared object."""

    id: str
    label: str
    kind: str
    """`person`, `organization`, or `unknown`."""


@dataclass(frozen=True)
class Edge:
    """Relation between two nodes.

    For directed relations (parent → child) the source is the parent.  For
    symmetric relations, the source identifier is the smaller one, so the same
    relation declared by both persons produces equal edges.
    """

    source: str
    target: str
    kind: str


@dataclass
class PeopleGraph:
    """Persons, organizations, and relations between them."""

    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    def get_degrees(self) -> dict[str, int]:
        """Get number of edges of every node."""
        degrees: dict[str, int] = dict.fromkeys(self.nodes, 0)
        for edge in self.edges:
            degrees[edge.source] += 1
            degrees[edge.target] += 1
        return degrees


def normalize_edge(source: str, target: str, kind: str) -> Edge:
    """Get the canonical form of a relation declared by the source.

    `parents: @b` of `a` and `children: @a` of `b` both become `b → a` of kind
    `child`; `friends: @b` of `a` and `friends: @a` of `b` both become `a — b`.
    """
    inverse: str | None = RELATIONS[kind].inverse if kind in RELATIONS else None
    if inverse is None:
        first, second = sorted((source, target))
        return Edge(first, second, kind)
    if kind > inverse:
        return Edge(target, source, inverse)
    return Edge(source, target, kind)


def build_graph(
    objects: Objects,
    *,
    include_isolated: bool = False,
    include_organizations: bool = True,
) -> PeopleGraph:
    """Collect persons, organizations, and relations from declared objects.

    :param include_isolated: add persons and organizations without any
        relations
    :param include_organizations: add organizations and memberships
    """
    graph: PeopleGraph = PeopleGraph()
    edges: set[Edge] = set()

    def add_node(object_: Object | None, id_: str) -> None:
        if id_ in graph.nodes:
            return
        if isinstance(object_, Person):
            graph.nodes[id_] = Node(id_, object_.to_string(), "person")
        elif isinstance(object_, Organization):
            graph.nodes[id_] = Node(id_, object_.to_string(), "organization")
        else:
            graph.nodes[id_] = Node(id_, id_.replace("_", " "), "unknown")

    for id_, object_ in objects.objects.items():
        if isinstance(object_, Person):
            if include_isolated:
                add_node(object_, id_)
            for kind, ids in object_.relations.items():
                for other_id in ids:
                    other: Object | None = objects.objects.get(other_id)
                    if other is not None and not isinstance(other, Person):
                        logger.warning(
                            "Relation of `%s` to `%s`, which is not a person.",
                            id_,
                            other_id,
                        )
                        continue
                    if other_id == id_:
                        continue
                    add_node(object_, id_)
                    add_node(other, other_id)
                    edges.add(normalize_edge(id_, other_id, kind))
            if include_organizations:
                for organization in object_.organizations:
                    add_node(object_, id_)
                    add_node(organization, organization.id)
                    edges.add(Edge(id_, organization.id, MEMBER))
        elif (
            isinstance(object_, Organization)
            and include_organizations
            and include_isolated
        ):
            add_node(object_, id_)

    order: list[str] = list(EDGE_STYLES)
    graph.edges = sorted(
        edges,
        key=lambda x: (
            order.index(x.kind) if x.kind in order else len(order),
            x.source,
            x.target,
        ),
    )
    return graph


def get_components(graph: PeopleGraph) -> list[list[str]]:
    """Get identifiers of nodes of connected components, largest first."""
    neighbors: dict[str, set[str]] = {id_: set() for id_ in graph.nodes}
    for edge in graph.edges:
        neighbors[edge.source].add(edge.target)
        neighbors[edge.target].add(edge.source)

    components: list[list[str]] = []
    visited: set[str] = set()
    for id_ in sorted(graph.nodes):
        if id_ in visited:
            continue
        component: list[str] = []
        stack: list[str] = [id_]
        visited.add(id_)
        while stack:
            current: str = stack.pop()
            component.append(current)
            for other in sorted(neighbors[current] - visited):
                visited.add(other)
                stack.append(other)
        components.append(sorted(component))
    return sorted(components, key=lambda x: (-len(x), x[0]))


def layout_component(
    ids: list[str], edges: list[Edge], *, iterations: int, seed: int
) -> dict[str, tuple[float, float]]:
    """Place nodes of a connected component with Fruchterman-Reingold.

    The optimal distance between connected nodes is 1.

    :param iterations: number of simulation steps
    :param seed: seed for initial random positions
    """
    count: int = len(ids)
    if count == 1:
        return {ids[0]: (0.0, 0.0)}

    rng: random.Random = random.Random(seed)
    size: float = math.sqrt(count)
    x: list[float] = [rng.uniform(-size, size) / 2 for _ in ids]
    y: list[float] = [rng.uniform(-size, size) / 2 for _ in ids]
    index: dict[str, int] = {id_: i for i, id_ in enumerate(ids)}

    # Edges between the same nodes attract once, with the strongest weight.
    weights: dict[tuple[int, int], float] = {}
    for edge in edges:
        i, j = sorted((index[edge.source], index[edge.target]))
        weights[i, j] = max(
            weights.get((i, j), 0.0), EDGE_WEIGHTS.get(edge.kind, 1.0)
        )

    # Weak gravity toward the center prevents leaves from drifting away.
    gravity: float = 0.05
    temperature: float = size / 5

    for step in range(iterations):
        dx: list[float] = [0.0] * count
        dy: list[float] = [0.0] * count

        # Repulsion between all pairs of nodes.
        for i in range(count):
            for j in range(i + 1, count):
                delta_x: float = x[i] - x[j]
                delta_y: float = y[i] - y[j]
                distance: float = max(math.hypot(delta_x, delta_y), 1e-3)
                force: float = 1.0 / distance
                dx[i] += delta_x / distance * force
                dy[i] += delta_y / distance * force
                dx[j] -= delta_x / distance * force
                dy[j] -= delta_y / distance * force

        # Attraction along edges.
        for (i, j), weight in weights.items():
            delta_x = x[i] - x[j]
            delta_y = y[i] - y[j]
            distance = max(math.hypot(delta_x, delta_y), 1e-3)
            force = weight * distance * distance
            dx[i] -= delta_x / distance * force
            dy[i] -= delta_y / distance * force
            dx[j] += delta_x / distance * force
            dy[j] += delta_y / distance * force

        for i in range(count):
            dx[i] -= gravity * x[i]
            dy[i] -= gravity * y[i]

        # Move nodes, but not further than the current temperature.
        current: float = temperature * (1.0 - step / iterations)
        for i in range(count):
            length: float = math.hypot(dx[i], dy[i])
            if length > 0:
                shift: float = min(length, current)
                x[i] += dx[i] / length * shift
                y[i] += dy[i] / length * shift

    return {id_: (x[i], y[i]) for i, id_ in enumerate(ids)}


def compute_layout(
    graph: PeopleGraph, *, iterations: int = 500, seed: int = 0
) -> dict[str, tuple[float, float]]:
    """Place nodes: lay out every connected component, then pack them.

    Components are placed in rows, largest first.  Positions are in units of
    the optimal distance between connected nodes.  The result is
    deterministic for the same graph and seed.
    """
    components: list[list[str]] = get_components(graph)
    layouts: list[dict[str, tuple[float, float]]] = []
    for component in components:
        nodes: set[str] = set(component)
        edges: list[Edge] = [x for x in graph.edges if x.source in nodes]
        layouts.append(
            layout_component(component, edges, iterations=iterations, seed=seed)
        )

    gap: float = 1.0
    boxes: list[tuple[float, float, float, float]] = [
        (
            min(x for x, _ in layout.values()),
            min(y for _, y in layout.values()),
            max(x for x, _ in layout.values()),
            max(y for _, y in layout.values()),
        )
        for layout in layouts
    ]
    area: float = sum(
        (x2 - x1 + gap) * (y2 - y1 + gap) for x1, y1, x2, y2 in boxes
    )
    row_width: float = max(
        [math.sqrt(area) * 1.5] + [x2 - x1 for x1, _, x2, _ in boxes]
    )

    positions: dict[str, tuple[float, float]] = {}
    cursor_x: float = 0.0
    cursor_y: float = 0.0
    row_height: float = 0.0
    for layout, (x1, y1, x2, y2) in zip(layouts, boxes, strict=True):
        if cursor_x > 0 and cursor_x + x2 - x1 > row_width:
            cursor_x = 0.0
            cursor_y += row_height + gap
            row_height = 0.0
        for id_, (x, y) in layout.items():
            positions[id_] = (cursor_x + x - x1, cursor_y + y - y1)
        cursor_x += x2 - x1 + gap
        row_height = max(row_height, y2 - y1)
    return positions


def _scale(
    positions: dict[str, tuple[float, float]], padding: float
) -> tuple[dict[str, tuple[float, float]], float, float]:
    """Fit positions into the image, keeping proportions.

    Small graphs are not stretched more than `MAX_UNIT` per unit, large ones
    are not squeezed less than `MIN_UNIT` per unit: the image gets wider.

    :param padding: space around the graph in pixels
    :return: positions in pixels, width and height of the graph area
    """
    xs: list[float] = [x for x, _ in positions.values()]
    ys: list[float] = [y for _, y in positions.values()]
    span_x: float = max(xs) - min(xs) or 1.0
    span_y: float = max(ys) - min(ys)
    scale: float = min((WIDTH - 2 * padding) / span_x, MAX_UNIT)
    scale = max(scale, MIN_UNIT)
    scaled: dict[str, tuple[float, float]] = {
        id_: (
            padding + (x - min(xs)) * scale,
            padding + (y - min(ys)) * scale,
        )
        for id_, (x, y) in positions.items()
    }
    return scaled, span_x * scale + 2 * padding, span_y * scale + 2 * padding


def get_initials(name: str) -> str:
    """Get two letters for an avatar.

    First letters of the first two words (`John Smith` → `JS`), preferring
    capitalized words (`University of Oxford` → `UO`), or the first two
    letters of a single word (`John` → `Jo`).
    """
    words: list[str] = [
        x for x in re.split(r"[\s\-\"«»()]+", name) if x and x[0].isalnum()
    ]
    if not words:
        return "?"
    capitalized: list[str] = [x for x in words if x[0].isupper()]
    if len(capitalized) >= 2:  # noqa: PLR2004
        words = capitalized
    if len(words) >= 2:  # noqa: PLR2004
        return (words[0][0] + words[1][0]).upper()
    return words[0][0].upper() + words[0][1:2].lower()


def get_avatar_color(id_: str) -> str:
    """Get avatar color, the same for the same identifier between runs."""
    return AVATAR_COLORS[zlib.crc32(id_.encode()) % len(AVATAR_COLORS)]


def _draw_edge(
    edge: Edge,
    start: tuple[float, float],
    end: tuple[float, float],
    offset: float,
) -> str:
    """Draw an edge as a curve, bent by the offset for parallel edges."""
    (x1, y1), (x2, y2) = start, end
    length: float = math.hypot(x2 - x1, y2 - y1) or 1.0
    # Control point is shifted perpendicular to the edge.
    cx: float = (x1 + x2) / 2 - (y2 - y1) / length * offset
    cy: float = (y1 + y2) / 2 + (x2 - x1) / length * offset
    marker: str = ' marker-end="url(#arrow)"' if edge.kind == "child" else ""
    return (
        f'<path class="edge {edge.kind}" d="M {x1:.1f} {y1:.1f} '
        f'Q {cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}"{marker}/>'
    )


def _get_style() -> str:
    """Get CSS of the image for the light and dark modes."""
    edge_styles: str = "\n".join(
        f".{kind} {{ stroke: {color}; }}"
        for kind, (color, _) in EDGE_STYLES.items()
    )
    return f"""
.background {{ fill: #ffffff; }}
text {{ font-family: sans-serif; font-size: 12px; fill: #222222; }}
.label {{
  font-size: 11px; text-anchor: middle;
  paint-order: stroke; stroke: #ffffff; stroke-width: 3px;
}}
.initials {{
  fill: #ffffff; font-weight: bold; text-anchor: middle;
  dominant-baseline: central; pointer-events: none;
}}
.avatar {{ stroke: #ffffff; stroke-width: 1.5; }}
.legend text {{ font-size: 13px; }}
.edge {{ fill: none; stroke-width: 1.6; stroke-opacity: 0.8; }}
.member {{ stroke-dasharray: 4 3; stroke-width: 1.2; }}
.organization {{ fill: #22a699; }}
.unknown {{ fill: #ffffff; stroke: #888888; stroke-dasharray: 3 2; }}
.unknown + .initials {{ fill: #888888; }}
#arrow path {{ fill: {EDGE_STYLES["child"][0]}; }}
{edge_styles}
@media (prefers-color-scheme: dark) {{
  .background {{ fill: #1c1c1e; }}
  text {{ fill: #e5e5e7; }}
  .label {{ stroke: #1c1c1e; }}
  .avatar {{ stroke: #1c1c1e; }}
  .unknown {{ fill: #1c1c1e; stroke: #8e8e93; }}
  .unknown + .initials {{ fill: #8e8e93; }}
}}
"""


def draw_svg(
    graph: PeopleGraph,
    positions: dict[str, tuple[float, float]],
    *,
    show_names: bool = False,
) -> str:
    """Draw the graph with the given node positions as an SVG image.

    Nodes are avatars with initials, full names are shown on hover.

    :param show_names: also write names under avatars
    """
    legend_kinds: list[str] = [
        x for x in EDGE_STYLES if any(edge.kind == x for edge in graph.edges)
    ]
    legend_width: float = 180.0 if legend_kinds else 0.0

    if not positions:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="60">'
            f"<style>{_get_style()}</style>"
            '<rect class="background" width="100%" height="100%"/>'
            '<text x="20" y="35">No relations between persons.</text></svg>'
        )

    scaled, graph_width, height = _scale(
        positions, NAMES_PADDING if show_names else PADDING
    )
    height = max(height, 40.0 + 22.0 * len(legend_kinds))
    width: float = graph_width + legend_width
    degrees: dict[str, int] = graph.get_degrees()

    def radius(id_: str) -> float:
        return 12.0 + 1.5 * math.sqrt(degrees[id_])

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" '
        f'height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}">',
        f"<style>{_get_style()}</style>",
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z"/></marker></defs>',
        '<rect class="background" width="100%" height="100%"/>',
    ]

    # Edges between the same nodes are bent apart.
    pairs: dict[frozenset[str], list[Edge]] = {}
    for edge in graph.edges:
        pairs.setdefault(frozenset((edge.source, edge.target)), []).append(edge)
    for edges in pairs.values():
        for number, edge in enumerate(edges):
            offset: float = (number - (len(edges) - 1) / 2) * 14.0
            if edge.source > edge.target:
                offset = -offset
            start: tuple[float, float] = scaled[edge.source]
            end: tuple[float, float] = scaled[edge.target]
            # Arrows end at the node border.
            if edge.kind == "child":
                distance: float = math.dist(start, end) or 1.0
                ratio: float = (distance - radius(edge.target) - 2) / distance
                end = (
                    start[0] + (end[0] - start[0]) * ratio,
                    start[1] + (end[1] - start[1]) * ratio,
                )
            parts.append(_draw_edge(edge, start, end, offset))

    for id_, node in sorted(graph.nodes.items()):
        x, y = scaled[id_]
        r: float = radius(id_)
        title: str = f"<title>{html.escape(node.label)} (@{id_})</title>"
        parts.append(f"<g>{title}")
        if node.kind == "organization":
            parts.append(
                f'<rect class="avatar organization" x="{x - r:.1f}" '
                f'y="{y - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" '
                f'rx="{r / 3:.1f}"/>'
            )
        elif node.kind == "person":
            parts.append(
                f'<circle class="avatar" cx="{x:.1f}" cy="{y:.1f}" '
                f'r="{r:.1f}" fill="{get_avatar_color(id_)}"/>'
            )
        else:
            parts.append(
                f'<circle class="avatar unknown" cx="{x:.1f}" cy="{y:.1f}" '
                f'r="{r:.1f}"/>'
            )
        parts.append(
            f'<text class="initials" x="{x:.1f}" y="{y:.1f}" '
            f'font-size="{r * 0.8:.1f}">'
            f"{html.escape(get_initials(node.label))}</text>"
        )
        if show_names:
            parts.append(
                f'<text class="label" x="{x:.1f}" y="{y + r + 12:.1f}">'
                f"{html.escape(node.label)}</text>"
            )
        parts.append("</g>")

    if legend_kinds:
        parts.append('<g class="legend">')
        for number, kind in enumerate(legend_kinds):
            legend_x: float = graph_width + 10
            legend_y: float = 30.0 + 22.0 * number
            parts.append(
                f'<line class="edge {kind}" x1="{legend_x:.0f}" '
                f'y1="{legend_y:.0f}" x2="{legend_x + 30:.0f}" '
                f'y2="{legend_y:.0f}"/>'
                f'<text x="{legend_x + 40:.0f}" y="{legend_y + 4:.0f}">'
                f"{html.escape(EDGE_STYLES[kind][1])}</text>"
            )
        parts.append("</g>")

    parts.append("</svg>")
    return "\n".join(parts)


def write_people_graph(
    objects: Objects,
    path: Path,
    *,
    include_isolated: bool = False,
    include_organizations: bool = True,
    show_names: bool = False,
) -> None:
    """Draw the graph of persons and write it to an SVG file."""
    graph: PeopleGraph = build_graph(
        objects,
        include_isolated=include_isolated,
        include_organizations=include_organizations,
    )
    positions: dict[str, tuple[float, float]] = compute_layout(graph)
    path.write_text(
        draw_svg(graph, positions, show_names=show_names), encoding="utf-8"
    )
    logger.info(
        "Graph with %d nodes and %d edges is written to `%s`.",
        len(graph.nodes),
        len(graph.edges),
        path,
    )
