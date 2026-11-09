"""Tests for body figure shapes loaded from `muscles.svg`."""

from chronicle.view.dashboard import load_body_shapes


def test_body_shapes_are_loaded() -> None:
    """Both figures have body parts and muscles with groups from identifiers."""
    shapes = load_body_shapes()
    assert set(shapes) == {"front", "back"}
    for view_shapes in shapes.values():
        assert all(shape.path for shape in view_shapes)
        assert any(shape.group is None for shape in view_shapes)
    groups = {shape.group for shape in shapes["front"] if shape.group}
    assert {"chest/upper", "core/abs", "calves"} <= groups
