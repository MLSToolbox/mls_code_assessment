import ast
import os
import json
from typing import Dict, List, Set, FrozenSet, Tuple, Optional, Any

from core.analysis_result import AnalysisResult
from analyzers.base_analyzer import BaseAnalyzer
from analyzers.scpm.scpm_evaluator import SCPMEvaluator
from analyzers.pipeline.pipeline_schema import get_pipeline_schema
from config.settings import settings
from analyzers.common import (
    extract_methods,
    get_attribute_path,
    count_components,
    identify_disconnected_methods,
    get_connected_pairs,
    is_likely_global_variable,
    get_files_accessed,
    build_import_map,
    get_ml_library_calls,
    get_config_keys_accessed,
    get_data_columns_accessed
)


class SCPMAnalyzer(BaseAnalyzer):
    """
    Analyzer for SCPM (Structural Cohesion of Pipeline Modules) metric.

    Implements LCC+_ML from the paper: for a module with n functions, a pair of
    functions counts as connected if it belongs to at least one of 5 relation
    sets, each closed transitively on its own before the union:
    - M_v: share a class attribute / module-level variable
    - M_f: access a common data/model file
    - M_l: invoke the same function from a common ML library
    - M_c: access the same configuration key / hyperparameter
    - M_d: access the same data column / feature

        SCPM(M) = |M_v ∪ M_f ∪ M_l ∪ M_c ∪ M_d| / (n * (n-1) / 2)

    Includes LCOM analysis to detect disconnected groups of methods.
    """

    def __init__(self, session_id: str, local_path: str, context=None):
        super().__init__(session_id, local_path, context)

        # ML-related file extensions for shared file detection
        self.ml_file_extensions = {
            # Data files
            '.csv', '.tsv', '.txt', '.json', '.xml', '.parquet', '.feather',
            '.xlsx', '.xls', '.orc', '.avro', '.arrow',
            # Model files
            '.pkl', '.pickle', '.joblib', '.h5', '.hdf5', '.pt', '.pth',
            '.ckpt', '.pb', '.model', '.weights', '.bin', '.onnx',
            # NumPy arrays
            '.npy', '.npz',
            # Config files
            '.yaml', '.yml', '.ini', '.cfg', '.conf', '.toml'
        }

        # Known ML library roots for M_l, flattened from every pipeline stage's
        # curated "imports" list (pipeline_stages.json) - the same catalog the
        # rest of the project already uses as its single source of truth for
        # "is this import ML-related", instead of hand-maintaining a second one.
        schema = get_pipeline_schema()
        self.ml_library_roots: Set[str] = {
            imp.split('.')[0]
            for stage_config in schema.stages.values()
            for imp in stage_config.get('imports', [])
        }

        # Initialize evaluator for rule-based diagnostics
        self.evaluator = SCPMEvaluator()

        # A function that only defines-and-returns a nested class (a class
        # factory, e.g. a model builder) isn't itself a pipeline method -
        # toggle in settings.ANALYZER_CONFIG['scpm'] without code changes.
        self.exclude_class_factory_functions = settings.ANALYZER_CONFIG.get(
            'scpm', {}
        ).get('exclude_class_factory_functions', True)
    
    @property
    def analyzer_id(self) -> str:
        return "scpm"
    
    @staticmethod
    def _is_special_method(method_name: str) -> bool:
        """
        Check if a method is a Python special/magic method that should be excluded
        from disconnection analysis.
        
        Special methods like __init__, __str__, etc. serve specific purposes and
        don't need structural connections to other methods.
        """
        # Extract just the method name (remove ClassName. prefix if present)
        simple_name = method_name.split('.')[-1]
        return simple_name.startswith('__') and simple_name.endswith('__')
    
    def analyze(self) -> AnalysisResult:
        """
        Analyze SCPM cohesion for all Python files.
        
        Returns:
            AnalysisResult with SCPM scores per file
        """
        results = {
            'files': {},
            'summary': {
                'total_files': 0,
                'very_high_cohesion': 0,  # 0.8-1.0
                'high_cohesion': 0,       # 0.6-0.79
                'medium_cohesion': 0,     # 0.4-0.59
                'low_cohesion': 0,        # 0.2-0.39
                'very_low_cohesion': 0,   # 0.0-0.19
                'single_method_files': 0, # Files with 0 or 1 method
                'average_scpm': 0.0,
                'modules_with_multiple_components': 0  # LCOM analysis result
            }
        }
        
        python_files = self.context.get_python_files()
        results['summary']['total_files'] = len(python_files)
        
        scpm_scores = []
        
        for py_file in python_files:
            tree = self.context.get_file_ast(py_file)
            source = self.context.get_file_source(py_file)
            
            if tree is None or source is None:
                continue
            
            file_result = self._analyze_file(tree, py_file)
            results['files'][py_file] = file_result
           
            self.context.set_file_metric(py_file, 'scpm', file_result)
            
            scpm = file_result['scpm']
            if scpm is None:
                results['summary']['single_method_files'] += 1
            else:
                scpm_scores.append(scpm)
                cohesion_level = file_result['cohesion_level']
                
                # Categorize by cohesion level
                if cohesion_level == 'very_high':
                    results['summary']['very_high_cohesion'] += 1
                elif cohesion_level == 'high':
                    results['summary']['high_cohesion'] += 1
                elif cohesion_level == 'medium':
                    results['summary']['medium_cohesion'] += 1
                elif cohesion_level == 'low':
                    results['summary']['low_cohesion'] += 1
                elif cohesion_level == 'very_low':
                    results['summary']['very_low_cohesion'] += 1
                
                # Count modules with multiple disconnected components
                if file_result['n_components'] > 1:
                    results['summary']['modules_with_multiple_components'] += 1
        
        if scpm_scores:
            results['summary']['average_scpm'] = sum(scpm_scores) / len(scpm_scores)
            score = results['summary']['average_scpm'] * 10  # Scale to 0-10
        else:
            score = 0
            
        messages = self._generate_messages(results)
        
        return self._create_result(
            score=round(score, 2),
            messages=messages,
            module_count=results['summary']['total_files'],
            details=results,
           
        )
    
    # Relation types that make up LCC+_ML, in the order they're evaluated.
    # Each maps a name (used for the breakdown/evidence dict keys) to the method
    # extracted per-method set for that relation - built fresh per file in
    # _analyze_file since M_l/M_c/M_d depend on that file's own methods/imports.
    _RELATION_TYPES = ('variables', 'files', 'library_calls', 'config', 'data_columns')
    _RELATION_ABBREVIATIONS = {
        'variables': 'MV',
        'files': 'MF',
        'library_calls': 'ML',
        'config': 'MC',
        'data_columns': 'MD',
    }

    def _analyze_file(self, tree: ast.Module, file_path: str) -> Dict:
        """
        Analyze SCPM for a single file, implementing LCC+_ML (see class docstring).

        Each of the 5 relation types is closed transitively on its own (methods
        connected directly or indirectly through THAT type count as connected),
        and only then are the 5 closed pair-sets unioned. This is deliberately
        NOT the same as pooling all 5 types into one graph and closing that: if
        A-B share a variable and B-C share a file (two different types), (A, C)
        must NOT count as connected just because B bridges them - see
        get_connected_pairs() in analyzers/common/lcom_analysis.py.
        """
        methods = self._extract_methods(tree)
        n_methods = len(methods)

        if n_methods <= 1:
            return {
                'scpm': None,
                'n_methods': n_methods,
                'n_possible_pairs': 0,
                'n_shared_pairs': 0,
                'shared_pairs': [],
                'shared_pairs_relations': [],
                'cohesion_level': 'not_applicable',
                'n_components': 0,
                'disconnected_methods': [],
                'n_disconnected_methods': 0,
                'shared_variable_count': 0,
                'shared_file_count': 0,
                'shared_library_call_count': 0,
                'shared_config_key_count': 0,
                'shared_data_column_count': 0,
                'shared_vars': [],
                'shared_files': [],
                'shared_library_calls': [],
                'shared_config_keys': [],
                'shared_data_columns': [],
                'breakdown': {
                    'pairs_via_variables': 0,
                    'pairs_via_files': 0,
                    'pairs_via_library_calls': 0,
                    'pairs_via_config': 0,
                    'pairs_via_data_columns': 0,
                },
                'legacy': {
                    'scpm': None,
                    'n_methods': n_methods,
                    'n_possible_pairs': 0,
                    'n_shared_pairs': 0,
                    'shared_pairs': [],
                    'cohesion_level': 'not_applicable',
                    'n_components': 0,
                    'disconnected_methods': [],
                    'n_disconnected_methods': 0,
                    'shared_variable_count': 0,
                    'shared_file_count': 0,
                    'shared_vars': [],
                    'shared_files': [],
                    'shared_type': None,
                    'breakdown': {
                        'pairs_via_variables': 0,
                        'pairs_via_files': 0,
                    }
                }
            }

        method_names = list(methods.keys())
        import_map = build_import_map(tree)

        # Per-method sets for each of the 5 relation types.
        method_items: Dict[str, Dict[str, Set[str]]] = {name: {} for name in self._RELATION_TYPES}
        for name, node in methods.items():
            method_items['variables'][name] = self._get_variables_accessed(node)
            method_items['files'][name] = self._get_files_accessed(node)
            method_items['library_calls'][name] = get_ml_library_calls(node, import_map, self.ml_library_roots)
            method_items['config'][name] = get_config_keys_accessed(node)
            method_items['data_columns'][name] = get_data_columns_accessed(node)

        total_pairs = (n_methods * (n_methods - 1)) // 2

        pairs_by_type: Dict[str, Set[FrozenSet[str]]] = {}
        evidence_by_type: Dict[str, Set[str]] = {}

        for relation_type in self._RELATION_TYPES:
            items = method_items[relation_type]
            direct_adjacency = {name: set() for name in method_names}
            shared_items: Set[str] = set()

            for i, method_a in enumerate(method_names):
                for method_b in method_names[i + 1:]:
                    shared = items[method_a] & items[method_b]
                    if shared:
                        direct_adjacency[method_a].add(method_b)
                        direct_adjacency[method_b].add(method_a)
                        shared_items.update(shared)

            pairs_by_type[relation_type] = self._get_connected_pairs(direct_adjacency, method_names)
            evidence_by_type[relation_type] = shared_items

        # M_con = M_v ∪ M_f ∪ M_l ∪ M_c ∪ M_d
        connected_pairs: Set[FrozenSet[str]] = set()
        for pairs in pairs_by_type.values():
            connected_pairs |= pairs

        scpm = len(connected_pairs) / total_pairs if total_pairs > 0 else 0

        # Reporting adjacency built directly from M_con, so "disconnected method"
        # stays exactly M_all \ M_con as the paper defines it - consistent with
        # the score instead of a separately-pooled direct-edge graph.
        report_adjacency = {name: set() for name in method_names}
        for pair in connected_pairs:
            method_a, method_b = tuple(pair)
            report_adjacency[method_a].add(method_b)
            report_adjacency[method_b].add(method_a)

        # LCOM analysis: find disconnected components (excluding special methods)
        # Special methods like __init__ shouldn't count as separate structural groups
        regular_methods = [m for m in method_names if not self._is_special_method(m)]
        n_components = self._count_components(report_adjacency, regular_methods) if regular_methods else 0

        # Identify completely disconnected methods (excluding special methods like __init__)
        all_disconnected = self._identify_disconnected_methods(report_adjacency, method_names)
        disconnected_methods = [m for m in all_disconnected if not self._is_special_method(m)]

        # Categorize cohesion level
        cohesion_level = self._categorize_cohesion(scpm)

        # Built together (not as two separate comprehensions over the same
        # set) so shared_pairs[i] and shared_pairs_relations[i] always refer
        # to the same pair - which relation type(s), out of the 5 unioned
        # above, actually connect it.
        shared_pairs_list: List[Tuple[str, str]] = []
        shared_pairs_relations: List[List[str]] = []
        for pair in connected_pairs:
            shared_pairs_list.append(tuple(pair))
            shared_pairs_relations.append([
                self._RELATION_ABBREVIATIONS[relation_type]
                for relation_type in self._RELATION_TYPES
                if pair in pairs_by_type[relation_type]
            ])

        file_result = {
            'scpm': round(scpm, 3),
            'n_methods': n_methods,
            'n_possible_pairs': total_pairs,
            'n_shared_pairs': len(connected_pairs),
            'shared_pairs': shared_pairs_list,
            'shared_pairs_relations': shared_pairs_relations,
            'cohesion_level': cohesion_level,
            'n_components': n_components,
            'disconnected_methods': disconnected_methods,
            'n_disconnected_methods': len(disconnected_methods),
            'shared_variable_count': len(evidence_by_type['variables']),
            'shared_file_count': len(evidence_by_type['files']),
            'shared_library_call_count': len(evidence_by_type['library_calls']),
            'shared_config_key_count': len(evidence_by_type['config']),
            'shared_data_column_count': len(evidence_by_type['data_columns']),
            'shared_vars': sorted(evidence_by_type['variables'])[:10],
            'shared_files': sorted(evidence_by_type['files'])[:10],
            'shared_library_calls': sorted(evidence_by_type['library_calls'])[:10],
            'shared_config_keys': sorted(evidence_by_type['config'])[:10],
            'shared_data_columns': sorted(evidence_by_type['data_columns'])[:10],
            'breakdown': {
                'pairs_via_variables': len(pairs_by_type['variables']),
                'pairs_via_files': len(pairs_by_type['files']),
                'pairs_via_library_calls': len(pairs_by_type['library_calls']),
                'pairs_via_config': len(pairs_by_type['config']),
                'pairs_via_data_columns': len(pairs_by_type['data_columns']),
            },
            # Pre-rework SCPM, computed from the same per-method variable/file
            # sets, so the Results UI can offer a "Compare with previous
            # version" view. See _compute_legacy_scpm for what's different.
            'legacy': self._compute_legacy_scpm(method_items, method_names, total_pairs)
        }

        return file_result
    
    def _compute_legacy_scpm(
        self,
        method_items: Dict[str, Dict[str, Set[str]]],
        method_names: List[str],
        total_pairs: int
    ) -> Dict:
        """
        Pre-rework SCPM: a pair counts as connected if it directly shares at
        least one variable OR file - no per-type transitive closure, and
        library calls/config keys/data columns aren't considered at all.
        Kept side-by-side with the current LCC+_ML result (not used for the
        module's actual score) purely so the Results UI can show a
        before/after comparison for this rework.
        """
        method_vars = method_items['variables']
        method_files = method_items['files']

        shared_pairs = 0
        shared_pair_list = []
        shared_via_vars: Set[Tuple[str, str]] = set()
        shared_via_files: Set[Tuple[str, str]] = set()
        all_shared_vars: Set[str] = set()
        all_shared_files: Set[str] = set()
        adjacency = {name: set() for name in method_names}

        for i, method_a in enumerate(method_names):
            for method_b in method_names[i + 1:]:
                shared_vars = method_vars[method_a] & method_vars[method_b]
                shared_files = method_files[method_a] & method_files[method_b]

                if shared_vars or shared_files:
                    shared_pairs += 1
                    shared_pair_list.append((method_a, method_b))
                    adjacency[method_a].add(method_b)
                    adjacency[method_b].add(method_a)

                    if shared_vars:
                        shared_via_vars.add((method_a, method_b))
                        all_shared_vars.update(shared_vars)
                    if shared_files:
                        shared_via_files.add((method_a, method_b))
                        all_shared_files.update(shared_files)

        scpm = shared_pairs / total_pairs if total_pairs > 0 else 0

        regular_methods = [m for m in method_names if not self._is_special_method(m)]
        n_components = self._count_components(adjacency, regular_methods) if regular_methods else 0

        all_disconnected = self._identify_disconnected_methods(adjacency, method_names)
        disconnected_methods = [m for m in all_disconnected if not self._is_special_method(m)]

        return {
            'scpm': round(scpm, 3),
            'n_methods': len(method_names),
            'n_possible_pairs': total_pairs,
            'n_shared_pairs': shared_pairs,
            'shared_pairs': shared_pair_list,
            'cohesion_level': self._categorize_cohesion(scpm),
            'n_components': n_components,
            'disconnected_methods': disconnected_methods,
            'n_disconnected_methods': len(disconnected_methods),
            'shared_variable_count': len(all_shared_vars),
            'shared_file_count': len(all_shared_files),
            'shared_vars': sorted(all_shared_vars)[:10],
            'shared_files': sorted(all_shared_files)[:10],
            'shared_type': self._determine_shared_type(all_shared_vars, all_shared_files),
            'breakdown': {
                'pairs_via_variables': len(shared_via_vars),
                'pairs_via_files': len(shared_via_files)
            }
        }

    def _determine_shared_type(self, shared_vars: Set[str], shared_files: Set[str]) -> Optional[str]:
        """Predominant kind of sharing under the legacy (pre-LCC+_ML) SCPM algorithm."""
        if not shared_vars and not shared_files:
            return None

        class_attrs = sum(1 for v in shared_vars if v.startswith('self.'))
        global_vars = sum(1 for v in shared_vars if v.startswith('global.'))
        files = len(shared_files)

        total = class_attrs + global_vars + files
        if total == 0:
            return None

        if class_attrs / total > 0.5:
            return 'class_attributes'
        elif global_vars / total > 0.5:
            return 'global_variables'
        elif files / total > 0.5:
            return 'files'
        else:
            return 'mixed'

    def _count_components(self, adjacency: Dict[str, Set[str]], methods: List[str]) -> int:
        """Count disconnected components using DFS (LCOM analysis)."""
        return count_components(adjacency, methods)
    
    def _identify_disconnected_methods(self, adjacency: Dict[str, Set[str]], methods: List[str]) -> List[str]:
        """Identify methods with no structural connections."""
        return identify_disconnected_methods(adjacency, methods)

    def _get_connected_pairs(self, adjacency: Dict[str, Set[str]], methods: List[str]) -> Set[FrozenSet[str]]:
        """Transitive closure of a single relation type's graph (see get_connected_pairs)."""
        return get_connected_pairs(adjacency, methods)

    def _get_files_accessed(self, method_node: ast.FunctionDef) -> Set[str]:
        """Detect file paths accessed by the method."""
        return get_files_accessed(method_node)

    def _extract_methods(self, tree: ast.Module) -> Dict[str, ast.FunctionDef]:
        """Extract all methods from the AST, with qualified names."""
        return extract_methods(
            tree,
            exclude_class_factory_functions=self.exclude_class_factory_functions
        )

    def _get_variables_accessed(self, method_node: ast.FunctionDef) -> Set[str]:
        """Extract shared variables accessed in a method."""
        variables = set()
        params = {arg.arg for arg in method_node.args.args}
        
        for node in ast.walk(method_node):
            if isinstance(node, ast.Attribute):
                attr_path = self._get_attribute_path(node)
                if attr_path and attr_path.startswith('self.'):
                    variables.add(attr_path)
            
            elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Load, ast.Store)):
                var_name = node.id
                if var_name in params or var_name == 'self':
                    continue
                
                if isinstance(node.ctx, ast.Load):
                    if self._is_likely_global_variable(var_name):
                        variables.add(f"global.{var_name}")
        
        return variables

    def _get_attribute_path(self, node: ast.Attribute) -> str:
        """Extract full attribute path."""
        return get_attribute_path(node)
    
    def _is_likely_global_variable(self, var_name: str) -> bool:
        """Determine if a variable is likely a global/module-level variable."""
        return is_likely_global_variable(var_name)

    def _categorize_cohesion(self, score: float) -> str:
        """
        Categorize SCPM score into 5 granular levels.
        
        Ranges match SCPM requirements:
        - [0.8-1.0]: very_high
        - [0.6-0.8): high  
        - [0.4-0.6): medium
        - [0.2-0.4): low
        - [0.0-0.2): very_low
        """
        if score >= 0.8: return 'very_high'
        if score >= 0.6: return 'high'
        if score >= 0.4: return 'medium'
        if score >= 0.2: return 'low'
        return 'very_low'

    def _generate_messages(self, results: Dict) -> List[Dict[str, Any]]:
        """
        Generate messages using rule-based evaluator (scpm_evaluator.py).
        
        Returns structured messages with file-level diagnoses and recommendations.
        """
        messages = []
        
        # Generate messages for each file using evaluator
        for file_path, file_data in results['files'].items():
            if file_data.get('scpm') is not None:
                message = self.evaluator.evaluate_file(file_path, file_data)
                if message:
                    messages.append(message)
        
        return messages
