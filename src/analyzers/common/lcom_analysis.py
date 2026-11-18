"""
LCOM (Lack of Cohesion of Methods) analysis utilities.

Provides graph-based analysis to detect disconnected method groups
and identify methods without connections.
"""

from typing import Dict, FrozenSet, List, Set, Union


def _connected_components(
    adjacency: Dict[str, Union[List[str], Set[str]]],
    methods: List[str]
) -> List[List[str]]:
    """
    Shared DFS traversal used by count_components() and get_connected_pairs():
    groups methods into connected components (not just a count), so both the
    size and the membership of each component are available to callers.
    """
    visited = set()
    components: List[List[str]] = []

    def dfs(node: str, component: List[str]):
        visited.add(node)
        component.append(node)
        for neighbor in adjacency.get(node, []):
            if neighbor not in visited:
                dfs(neighbor, component)

    for method in methods:
        if method not in visited:
            component: List[str] = []
            dfs(method, component)
            components.append(component)

    return components


def count_components(adjacency: Dict[str, Union[List[str], Set[str]]], methods: List[str]) -> int:
    """
    Count disconnected components in a method connectivity graph using DFS.

    Each component represents a group of methods that are connected to each other
    but isolated from other groups. If n_components > 1, the module likely violates
    the Single Responsibility Principle and should be split.

    Args:
        adjacency: Graph where adjacency[method] = list/set of connected methods
        methods: List of all method names in the module

    Returns:
        Number of disconnected components (groups)

    Example:
        methods = ['f1', 'f2', 'f3', 'f4']
        adjacency = {
            'f1': ['f2'],
            'f2': ['f1'],
            'f3': ['f4'],
            'f4': ['f3']
        }
        Returns: 2 (two disconnected groups: {f1, f2} and {f3, f4})
    """
    return len(_connected_components(adjacency, methods))


def get_connected_pairs(
    adjacency: Dict[str, Union[List[str], Set[str]]],
    methods: List[str]
) -> Set[FrozenSet[str]]:
    """
    Transitive closure of a single relation-type's connectivity graph.

    Returns every pair of methods that falls in the same connected component,
    not just the pairs with a direct edge - e.g. if A-B and B-C are directly
    connected, (A, C) is included too even though A and C share nothing
    directly. This is what LCC+_ML (see analyzers/scpm) calls closing a
    connection type "transitively" before it gets unioned with the other
    relation types - each type must be closed on its own, not pooled with the
    others first, or unrelated types would bridge pairs that don't actually
    share anything.

    Args:
        adjacency: Graph for ONE relation type (e.g. shared variables only)
        methods: List of all method names in the module

    Returns:
        Set of connected pairs, each as a 2-element frozenset of method names
    """
    pairs: Set[FrozenSet[str]] = set()
    for component in _connected_components(adjacency, methods):
        if len(component) < 2:
            continue
        for i in range(len(component)):
            for j in range(i + 1, len(component)):
                pairs.add(frozenset((component[i], component[j])))
    return pairs


def identify_disconnected_methods(
    adjacency: Dict[str, Union[List[str], Set[str]]], 
    methods: List[str]
) -> List[str]:
    """
    Identify methods that have no connections to any other method.
    
    These methods are candidates for:
    - Extraction to separate modules (if they serve different purposes)
    - Better integration (if they should collaborate with others)
    
    Args:
        adjacency: Graph where adjacency[method] = list/set of connected methods
        methods: List of all method names in the module
        
    Returns:
        List of method names that have no connections
        
    Example:
        methods = ['f1', 'f2', 'f3']
        adjacency = {
            'f1': ['f2'],
            'f2': ['f1'],
            'f3': []  # f3 is disconnected
        }
        Returns: ['f3']
    """
    disconnected = []
    
    for method in methods:
        # Check if this method has any connections
        connections = adjacency.get(method, [])
        if not connections:
            disconnected.append(method)
    
    return disconnected
