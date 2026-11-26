"""Tests for metric health scores."""

from chronicle.view.graph import Thresholds, compute_r


def test_full_thresholds_peak_at_goal() -> None:
    """With all five thresholds, the score is best at the goal only."""
    thresholds = Thresholds(
        hard_min=0, soft_min=10, goal=20, soft_max=30, hard_max=40
    )
    assert compute_r(20, thresholds) == 3  # noqa: PLR2004
    assert compute_r(15, thresholds) == 2.5  # noqa: PLR2004
    assert compute_r(25, thresholds) == 2.5  # noqa: PLR2004
    assert compute_r(5, thresholds) == 1.5  # noqa: PLR2004
    assert compute_r(35, thresholds) == 1.5  # noqa: PLR2004


def test_no_minimum_does_not_punish_values_below_goal() -> None:
    """Without minimum thresholds, anything up to the goal is best."""
    thresholds = Thresholds(goal=12, soft_max=25, hard_max=50)
    assert compute_r(0, thresholds) == 3  # noqa: PLR2004
    assert compute_r(6, thresholds) == 3  # noqa: PLR2004
    assert compute_r(12, thresholds) == 3  # noqa: PLR2004
    assert compute_r(18.5, thresholds) == 2.5  # noqa: PLR2004
    assert compute_r(37.5, thresholds) == 1.5  # noqa: PLR2004


def test_no_maximum_does_not_punish_values_above_goal() -> None:
    """Without maximum thresholds, anything from the goal up is best."""
    thresholds = Thresholds(hard_min=0, soft_min=10, goal=20)
    assert compute_r(5, thresholds) == 1.5  # noqa: PLR2004
    assert compute_r(20, thresholds) == 3  # noqa: PLR2004
    assert compute_r(100, thresholds) == 3  # noqa: PLR2004
