"""View sport statistics."""

from collections import defaultdict

from chronicle.event.sport import SportEvent
from chronicle.objects.core import Place
from chronicle.timeline import Timeline

_MIN_EXERCISE_RATIO: float = 0.2


def _all_sport_subclasses(
    cls: type[SportEvent],
) -> list[type[SportEvent]]:
    result: list[type[SportEvent]] = []
    for sub in cls.__subclasses__():
        result.append(sub)
        result.extend(_all_sport_subclasses(sub))
    return result


class SportViewer:
    """Viewer for sport statistics."""

    def __init__(
        self, timeline: Timeline, exercises: set[str] | None = None
    ) -> None:
        """Initialize the viewer.

        :param exercises: commands of exercises to show, `None` for all
        """
        self.timeline: Timeline = timeline
        self.exercises: set[str] | None = exercises

        self.places: list[Place] = [
            obj
            for obj in timeline.objects.objects.values()
            if isinstance(obj, Place) and obj.equipment
        ]

        self.by_group: dict[str, dict[str, dict[str, float]]] = defaultdict(
            lambda: {p.id: {} for p in self.places}
        )
        self.name_to_command: dict[str, str] = {}

        for class_ in self._classes():
            command: str = class_.arguments.command
            name: str = command.replace("_", " ")
            self.name_to_command[name] = command
            for place in self.places:
                if (
                    "all" in place.equipment
                    or class_.equipment <= place.equipment
                ):
                    for group, ratio in sorted(class_.muscle_groups.items()):
                        if ratio >= _MIN_EXERCISE_RATIO:
                            self.by_group[group][place.id][name] = ratio

    def linked(self, names: dict[str, float]) -> str:
        return "".join(
            f'<span style="opacity: {ratio};">'
            f'<a href="#ex-{self.name_to_command[name]}">{name}</a> '
            f"({ratio:.1f}),</span> "
            for name, ratio in sorted(names.items(), key=lambda x: -x[1])
            if ratio > _MIN_EXERCISE_RATIO
        )[:-9]

    def _classes(self) -> list[type[SportEvent]]:
        """Return sport event classes to show, sorted by command."""
        return sorted(
            (
                class_
                for class_ in _all_sport_subclasses(SportEvent)
                if self.exercises is None
                or class_.arguments.command in self.exercises
            ),
            key=lambda c: c.arguments.command,
        )

    def get_html_exercises(self) -> str:
        rows: list[str] = []
        for class_ in self._classes():
            id_: str = class_.arguments.command
            name: str = class_.get_name()
            groups: str = ", ".join(
                sorted(f"{x}: {y}" for x, y in class_.muscle_groups.items())
            )
            equipment: str = ", ".join(sorted(class_.equipment))
            rows.append(
                f'<tr id="ex-{id_}"><td>{name}</td>'
                f"<td>{groups}</td>"
                f"<td>{equipment}</td></tr>"
            )
        header: str = (
            "<thead><tr><th>Exercise</th>"
            "<th>Muscle groups</th>"
            "<th>Equipment</th></tr></thead>"
        )
        return f"<table>{header}<tbody>{''.join(rows)}</tbody></table>"

    def get_subgroup_row(self, group: str) -> str:
        place_exercises = self.by_group[group]
        cells: str = "".join(
            f"<td>{self.linked(place_exercises[p.id])}</td>"
            for p in self.places
        )
        return f"<td>{group}</td>{cells}"

    def get_html_exercises_by_subgroup(self) -> str:
        rows: list[str] = [
            ("<tr>" + self.get_subgroup_row(group) + "</tr>")
            for group in sorted(self.by_group)
        ]
        place_headers: str = "".join(
            f"<th>{p.name or p.id}</th>" for p in self.places
        )
        header: str = f"<tr><th>Muscle subgroup</th>{place_headers}</tr>"
        return f"<table>{header}{''.join(rows)}</table>"
