"""
Tests for CCPEvaluatorBase, the shared rule-matching logic extracted from
CCPMEvaluator/CCPPEvaluator to eliminate the duplication pylint flagged
(R0801 duplicate-code). Written as a regression guard for that refactor.
"""
import json

import pytest

from analyzers.common.ccp_evaluator import CCPEvaluatorBase


RULES = {
    "rules": [
        {"id": 1, "conditions": {"mp": False, "ms": False, "mpc": False}, "severity": "info"},
        {"id": 2, "conditions": {"mp": False, "ms": True, "mpc": False}, "severity": "low"},
        {"id": 3, "conditions": {"mp": True, "ms": True, "mpc": False}, "severity": "medium"},
        {"id": 4, "conditions": {"mp": False, "ms": False, "mpc": True}, "severity": "medium"},
        {"id": 5, "conditions": {"mp": False, "ms": True, "mpc": True}, "severity": "high"},
        {"id": 6, "conditions": {"mp": True, "ms": True, "mpc": True}, "severity": "critical"},
    ]
}


@pytest.fixture
def evaluator(tmp_path):
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(json.dumps(RULES), encoding="utf-8")
    return CCPEvaluatorBase(str(rules_path))


def test_loads_rules_from_json(evaluator):
    assert len(evaluator.rules) == 6


@pytest.mark.parametrize(
    "mp, ms, mpc, expected_rule_id",
    [
        (False, False, False, 1),
        (False, True, False, 2),
        (True, True, False, 3),
        (False, False, True, 4),
        (False, True, True, 5),
        (True, True, True, 6),
    ],
)
def test_match_rule_finds_the_exact_condition_row(evaluator, mp, ms, mpc, expected_rule_id):
    matched = evaluator._match_rule({"mp": mp, "ms": ms, "mpc": mpc})

    assert matched is not None
    assert matched["id"] == expected_rule_id


def test_match_rule_returns_none_when_no_rule_fits(evaluator):
    """A combination absent from the rule table (e.g. mp=True, ms=False) matches nothing."""
    assert evaluator._match_rule({"mp": True, "ms": False, "mpc": False}) is None


@pytest.mark.parametrize(
    "metrics",
    [
        {"mp": None, "ms": None, "mpc": None},
        {"mp": None, "ms": True, "mpc": False},
        {},
    ],
)
def test_match_rule_returns_none_for_non_ml_components(evaluator, metrics):
    """
    Files/packages with no CCP_i level (non_ml_file / non_ml_package) have
    mp/ms/mpc as None and must never match a rule - there's nothing to
    diagnose without pipeline evidence.
    """
    assert evaluator._match_rule(metrics) is None
