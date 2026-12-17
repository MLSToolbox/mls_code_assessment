"""
Tests for the shared CCP_i formula: CCP_i(C) = 5 - MP - MS - 2*MPC.

These lock in the paper's definition so CCPM/CCPP can never silently
drift from it or from each other.
"""
import pytest

from analyzers.common.ccp_calculator import calculate_ccp, LEVEL_TO_LABEL


@pytest.mark.parametrize(
    "unique_phases, unique_stages, has_mixed_content, expected_level, expected_label",
    [
        # Single phase, single stage, no mixed content -> best possible score.
        (1, 1, False, 5, "very_high"),
        # Spans multiple stages within one phase.
        (1, 2, False, 4, "high"),
        # Spans multiple phases (and therefore multiple stages).
        (2, 2, False, 3, "medium"),
        # Mixed content alone costs 2 levels.
        (1, 1, True, 3, "medium"),
        # Multiple stages + mixed content.
        (1, 2, True, 2, "low"),
        # Worst case: multiple phases/stages + mixed content.
        (2, 2, True, 1, "very_low"),
    ],
)
def test_calculate_ccp_known_combinations(
    unique_phases, unique_stages, has_mixed_content, expected_level, expected_label
):
    result = calculate_ccp(unique_phases, unique_stages, has_mixed_content)

    assert result["ccp_level"] == expected_level
    assert result["cohesion_level"] == expected_label
    assert result["mp"] is (unique_phases >= 2)
    assert result["ms"] is (unique_stages >= 2)
    assert result["mpc"] is has_mixed_content


def test_calculate_ccp_binary_indicators_are_actual_bools():
    """
    mp/ms/mpc must be real bools, not truthy ints - the evaluators match
    rule conditions with `!=`, which would misbehave against 0/1 ints
    loaded from JSON as booleans.
    """
    result = calculate_ccp(3, 5, True)

    assert result["mp"] is True
    assert result["ms"] is True
    assert result["mpc"] is True


def test_calculate_ccp_phases_without_stages_is_not_a_real_case_but_is_still_clamped():
    """
    MP=1 is only supposed to happen when MS=1 too (spanning phases implies
    spanning stages), but calculate_ccp() doesn't enforce that invariant -
    it's the caller's job to supply consistent phase/stage counts. It should
    still produce a level inside [1, 5] for any combination it's given.
    """
    result = calculate_ccp(unique_phases=2, unique_stages=1, has_mixed_content=False)

    assert 1 <= result["ccp_level"] <= 5
    assert result["cohesion_level"] == LEVEL_TO_LABEL[result["ccp_level"]]


def test_calculate_ccp_level_never_leaves_valid_range():
    """Sweep every combination of inputs and confirm the 1-5 clamp holds."""
    for phases in range(0, 5):
        for stages in range(0, 5):
            for mixed in (True, False):
                result = calculate_ccp(phases, stages, mixed)
                assert 1 <= result["ccp_level"] <= 5
                assert result["cohesion_level"] in LEVEL_TO_LABEL.values()
