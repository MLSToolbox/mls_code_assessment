"""
Common utilities for analyzer implementations.

This package provides reusable components for AST analysis, variable detection,
LCOM analysis, and other shared functionality across different metrics.
"""

from analyzers.common.ast_utils import extract_methods, get_attribute_path
from analyzers.common.lcom_analysis import count_components, identify_disconnected_methods, get_connected_pairs
from analyzers.common.variable_detection import (
    is_likely_global_variable,
    get_files_accessed,
    get_method_calls,
    build_import_map,
    get_ml_library_calls,
    get_config_keys_accessed,
    get_data_columns_accessed
)
from analyzers.common.package_utils import  find_connected_groups,transverse_tree_to_get_packages_and_files
from analyzers.common.ccp_calculator import calculate_ccp
from analyzers.common.ccp_evaluator import CCPEvaluatorBase
from analyzers.common.path_utils import normalize_file_path

__all__ = [
    'extract_methods',
    'get_attribute_path',
    'count_components',
    'identify_disconnected_methods',
    'get_connected_pairs',
    'is_likely_global_variable',
    'get_files_accessed',
    'get_method_calls',
    'build_import_map',
    'get_ml_library_calls',
    'get_config_keys_accessed',
    'get_data_columns_accessed',
    'find_connected_groups',
    'transverse_tree_to_get_packages_and_files',
    'calculate_ccp',
    'CCPEvaluatorBase',
    'normalize_file_path'
]
