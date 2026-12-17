"""
Tests for the LCOM graph utilities that back SCPM: component counting,
transitive-closure pair expansion, and disconnected-method detection.
"""
from analyzers.common.lcom_analysis import (
    count_components,
    get_connected_pairs,
    identify_disconnected_methods,
)


def test_empty_graph_has_no_components_pairs_or_disconnected_methods():
    assert count_components({}, []) == 0
    assert get_connected_pairs({}, []) == set()
    assert identify_disconnected_methods({}, []) == []


def test_single_isolated_method_is_its_own_component_and_disconnected():
    methods = ["a"]
    adjacency = {"a": []}

    assert count_components(adjacency, methods) == 1
    assert get_connected_pairs(adjacency, methods) == set()
    assert identify_disconnected_methods(adjacency, methods) == ["a"]


def test_directly_connected_pair_forms_one_component_no_disconnected():
    methods = ["a", "b"]
    adjacency = {"a": ["b"], "b": ["a"]}

    assert count_components(adjacency, methods) == 1
    assert get_connected_pairs(adjacency, methods) == {frozenset({"a", "b"})}
    assert identify_disconnected_methods(adjacency, methods) == []


def test_two_separate_pairs_are_two_components_with_no_cross_pairs():
    """
    a-b and c-d, with nothing linking the two pairs: must be counted as
    2 separate components, and (a,c)/(a,d)/(b,c)/(b,d) must NOT appear
    as connected pairs even though all 4 methods are in the same module.
    """
    methods = ["a", "b", "c", "d"]
    adjacency = {"a": ["b"], "b": ["a"], "c": ["d"], "d": ["c"]}

    assert count_components(adjacency, methods) == 2
    assert get_connected_pairs(adjacency, methods) == {
        frozenset({"a", "b"}),
        frozenset({"c", "d"}),
    }
    assert identify_disconnected_methods(adjacency, methods) == []


def test_transitive_chain_closes_the_non_adjacent_pair():
    """
    a-b and b-c (but no direct a-c edge): (a, c) must still show up as a
    connected pair because they're in the same connected component. This
    is the exact transitive-closure behavior SCPM's per-relation-type
    closing step depends on.
    """
    methods = ["a", "b", "c"]
    adjacency = {"a": ["b"], "b": ["a", "c"], "c": ["b"]}

    assert count_components(adjacency, methods) == 1
    assert get_connected_pairs(adjacency, methods) == {
        frozenset({"a", "b"}),
        frozenset({"b", "c"}),
        frozenset({"a", "c"}),
    }
    assert identify_disconnected_methods(adjacency, methods) == []


def test_mixed_connected_and_disconnected_methods():
    """One connected pair plus one isolated method in the same module."""
    methods = ["a", "b", "c"]
    adjacency = {"a": ["b"], "b": ["a"], "c": []}

    assert count_components(adjacency, methods) == 2
    assert get_connected_pairs(adjacency, methods) == {frozenset({"a", "b"})}
    assert identify_disconnected_methods(adjacency, methods) == ["c"]


def test_adjacency_missing_entries_are_treated_as_no_connections():
    """A method with no key in the adjacency dict at all (not just an empty list)."""
    methods = ["a", "b"]
    adjacency = {"a": ["b"], "b": ["a"]}
    methods_with_extra = methods + ["c"]

    assert count_components(adjacency, methods_with_extra) == 2
    assert identify_disconnected_methods(adjacency, methods_with_extra) == ["c"]
