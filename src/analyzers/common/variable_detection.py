"""
Variable and file detection utilities for structural cohesion analysis.

Provides functions to identify global variables, files accessed, and
method invocations in Python AST.
"""

import ast
from typing import Set, Dict


def is_likely_global_variable(var_name: str) -> bool:
    """
    Enhanced heuristic to determine if a variable is likely a global/module-level variable.
    
    Excludes:
    - Python builtins (list, dict, str, etc.)
    - Common imports (pd, np, os, etc.)
    - ML/Data Science type references (DataFrame, Tensor, ndarray, etc.)
    - Common local variable names
    
    Includes:
    - UPPERCASE names (constants)
    - _private names
    - MixedCase starting with uppercase (but excluding known types)
    - Common ML global patterns (data, model, scaler, etc.)
    
    Args:
        var_name: Variable name to check
        
    Returns:
        True if likely a global/module-level variable, False otherwise
    """
    if not var_name:
        return False
        
    # Python builtins
    builtins = {
        'list', 'dict', 'str', 'int', 'float', 'bool', 'len', 'print', 
        'range', 'enumerate', 'zip', 'set', 'min', 'max', 'sum', 'open',
        'tuple', 'bytes', 'bytearray', 'None', 'True', 'False',
        'object', 'type', 'callable', 'isinstance', 'issubclass'
    }
    
    # Common library aliases
    common_imports = {
        'np', 'pd', 'plt', 'sns', 'tf', 'torch', 'os', 'sys', 'json',
        'cv2', 'sk', 'sklearn', 'scipy', 'sp', 'math', 're', 'time',
        'datetime', 'collections', 'itertools', 'functools', 'operator',
        'pathlib', 'logging', 'warnings', 'pickle', 'joblib'
    }
    
    # ML/Data Science type references (often used as type hints or isinstance checks)
    ml_types = {
        # Pandas
        'DataFrame', 'Series', 'Index', 'MultiIndex', 'DatetimeIndex',
        'TimedeltaIndex', 'PeriodIndex', 'CategoricalIndex',
        # NumPy
        'ndarray', 'array', 'matrix', 'recarray', 'chararray',
        'dtype', 'int32', 'int64', 'float32', 'float64',
        # PyTorch
        'Tensor', 'LongTensor', 'FloatTensor', 'DoubleTensor',
        'Parameter', 'Module', 'Sequential', 'DataLoader', 'Dataset',
        # TensorFlow/Keras
        'Variable', 'constant', 'placeholder',
        # Sklearn
        'Pipeline', 'ColumnTransformer', 'StandardScaler', 'MinMaxScaler',
        'LabelEncoder', 'OneHotEncoder', 'Imputer', 'SimpleImputer',
        'RandomForestClassifier', 'LogisticRegression', 'SVC',
        # General ML
        'Model', 'Estimator', 'Transformer', 'Predictor', 'Classifier', 'Regressor'
    }
    
    # Common local variable names
    common_locals = {
        'result', 'results', 'output', 'temp', 'tmp', 'value', 'values',
        'item', 'items', 'elem', 'element', 'row', 'col', 'idx', 'index',
        'i', 'j', 'k', 'n', 'm', 'key', 'val', 'arg', 'args', 'kwargs',
        'self', 'cls', 'obj', 'func', 'fn', 'callback', 'handler'
    }
    
    # Exclude builtins, imports, types, and common locals
    if var_name in builtins or var_name in common_imports or var_name in ml_types or var_name in common_locals:
        return False
    
    # Common ML globals (actual data/model instances, not types)
    ml_globals = {
        'data', 'df', 'model', 'config', 'X', 'y', 
        'X_train', 'X_test', 'X_val',
        'y_train', 'y_test', 'y_val',
        'train_data', 'test_data', 'val_data',
        'scaler', 'encoder', 'tokenizer', 'vectorizer',
        'params', 'hyperparams', 'settings'
    }
    if var_name in ml_globals:
        return True
        
    # UPPERCASE (constants)
    if var_name.isupper() and len(var_name) > 1:
        return True
        
    # Starts with underscore (module-private)
    if var_name.startswith('_') and not var_name.startswith('__'):
        return True
        
    # MixedCase starting with uppercase (exclude if it's a known type pattern)
    if var_name[0].isupper() and not var_name.isupper():
        # Additional check: if it ends with common type suffixes, likely a type reference
        type_suffixes = ('Type', 'Class', 'Error', 'Exception', 'Warning')
        if any(var_name.endswith(suffix) for suffix in type_suffixes):
            return False
        return True
        
    return False


def get_files_accessed(method_node: ast.FunctionDef) -> Set[str]:
    """
    Detect file paths accessed by a method (datasets, models, configs).
    
    Scans string literals for ML-related file extensions:
    - Data files: .csv, .json, .parquet, .xlsx, .feather, etc.
    - Model files: .pkl, .h5, .pt, .ckpt, .pb, .onnx, etc.
    - Config files: .yaml, .yml, .ini, .cfg, .toml, etc.
    
    Args:
        method_node: AST FunctionDef node to analyze
        
    Returns:
        Set of file paths (strings) accessed by the method
        
    Example:
        For code: open('data/train.csv'), load('model.pkl')
        Returns: {'data/train.csv', 'model.pkl'}
    """
    # ML-related file extensions (19 total)
    ml_extensions = {
        # Data formats
        '.csv', '.json', '.parquet', '.xlsx', '.feather', '.arrow',
        '.tsv', '.txt', '.xml', '.avro', '.orc',
        # Model formats
        '.pkl', '.pickle', '.joblib', '.h5', '.hdf5', '.pt', '.pth',
        '.ckpt', '.model', '.pb', '.onnx', '.tflite', '.safetensors',
        # Config formats
        '.yaml', '.yml', '.ini', '.cfg', '.toml', '.conf',
        # NumPy formats
        '.npy', '.npz'
    }
    
    files = set()
    
    for node in ast.walk(method_node):
        # Look for string literals (ast.Constant with str value)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            string_value = node.value
            # Check if string contains any ML file extension
            for ext in ml_extensions:
                if ext in string_value.lower():
                    files.add(string_value)
                    break
    
    return files


def build_import_map(tree: ast.Module) -> Dict[str, str]:
    """
    Map each locally-bound import name to its fully qualified source path.

    'from sklearn.ensemble import RandomForestClassifier' -> {'RandomForestClassifier': 'sklearn.ensemble.RandomForestClassifier'}
    'import pandas as pd' -> {'pd': 'pandas'}
    'import sklearn.ensemble' -> {'sklearn': 'sklearn'}  (bare "import a.b.c" only binds the top-level name)

    Used to resolve bare call names (e.g. `train_test_split(...)`) back to their
    source library for M_l (shared ML library calls) - see get_ml_library_calls.
    """
    import_map: Dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local_name = alias.asname or alias.name.split('.')[0]
                import_map[local_name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ''
            for alias in node.names:
                local_name = alias.asname or alias.name
                import_map[local_name] = f"{module}.{alias.name}" if module else alias.name
    return import_map


def get_ml_library_calls(
    method_node: ast.FunctionDef,
    import_map: Dict[str, str],
    ml_library_roots: Set[str]
) -> Set[str]:
    """
    M_l: pairs of functions invoking the same function from a common ML library.

    Resolves each call in the method against import_map; keeps it only if the
    resolved path's root library is a known ML library (sklearn, torch, ...).
    The full resolved path (e.g. 'sklearn.model_selection.train_test_split') is
    what gets compared between methods, not just the root library - the paper
    says "invoking the SAME function", so two methods that both happen to use
    sklearn for unrelated things should not count as connected.

    Args:
        method_node: AST FunctionDef node to analyze
        import_map: result of build_import_map() for this file
        ml_library_roots: known ML library root names (e.g. {'sklearn', 'torch'})

    Returns:
        Set of resolved call paths, restricted to known ML libraries
    """
    from analyzers.common.ast_utils import get_attribute_path

    calls: Set[str] = set()
    for node in ast.walk(method_node):
        if not isinstance(node, ast.Call):
            continue

        func = node.func
        resolved = None
        if isinstance(func, ast.Name):
            resolved = import_map.get(func.id)
        elif isinstance(func, ast.Attribute):
            path = get_attribute_path(func)
            if path:
                root = path.split('.')[0]
                if root in import_map:
                    resolved = import_map[root] + path[len(root):]
                elif root in ml_library_roots:
                    resolved = path

        if resolved and resolved.split('.')[0] in ml_library_roots:
            calls.add(resolved)

    return calls


# Variable-name heuristics for M_c/M_d. Both relation types look at the same AST
# shape (var[<string literal>] or var.attr) and are told apart only by whether the
# variable's name looks like a config/hyperparameter object or a data/dataset
# object - the paper itself notes this distinction is heuristic. A name that
# matches neither list counts as neither, which is more conservative than
# guessing.
CONFIG_LIKE_NAMES = {
    'cfg', 'config', 'configs', 'conf', 'args', 'params', 'param',
    'hyperparams', 'hyperparameters', 'settings', 'opts', 'options', 'hparams'
}

DATA_LIKE_NAMES = {
    'df', 'data', 'dataset', 'datasets', 'frame', 'dataframe',
    'X', 'y', 'X_train', 'X_test', 'X_val', 'y_train', 'y_test', 'y_val',
    'train_df', 'test_df', 'val_df', 'train_data', 'test_data', 'val_data',
    # Row/record-shaped data, as seen e.g. inside a DataFrame.apply(..., axis=1)
    # callback or when iterating over a batch of domain records rather than a
    # single all-purpose "df"/"data" object.
    'row', 'rows', 'record', 'records', 'item', 'items', 'entry', 'entries',
    'batch', 'table', 'series', 'book', 'books', 'trade', 'trades',
}

# pandas DataFrame/Series methods and properties accessed via `.attr` that are
# not themselves data columns (e.g. `books.apply(...)`, `df.iloc[0]`). Without
# this, `var.attr` accesses in DATA_LIKE_NAMES/CONFIG_LIKE_NAMES variables would
# count every function that merely calls `.apply()`/`.iloc` on its data object
# as "sharing a column" with every other such function.
PANDAS_NON_COLUMN_ATTRIBUTES = {
    'apply', 'applymap', 'map', 'agg', 'aggregate', 'groupby', 'merge', 'join',
    'concat', 'append', 'pivot', 'pivot_table', 'melt', 'rename', 'astype',
    'where', 'mask', 'query', 'sample', 'nlargest', 'nsmallest', 'cumsum',
    'cumprod', 'rolling', 'expanding', 'resample',
    'iloc', 'loc', 'at', 'iat', 'index', 'columns', 'values', 'dtypes', 'dtype',
    'shape', 'size', 'ndim', 'empty', 'T',
    'head', 'tail', 'copy', 'sort_index', 'sort_values', 'set_index',
    'reset_index', 'dropna', 'fillna', 'drop', 'isna', 'isnull', 'notna',
    'notnull', 'items', 'iterrows', 'itertuples', 'to_dict', 'to_csv',
    'to_json', 'to_numpy',
}


def _get_named_subscript_or_attribute_accesses(
    method_node: ast.FunctionDef,
    names_of_interest: Set[str]
) -> Set[str]:
    """
    Shared AST walk for M_c/M_d: finds `var[<string literal>]` (Subscript) and
    `var.attr` (Attribute) accesses where `var`'s name is in names_of_interest,
    and returns them as "var.key" strings.
    """
    accesses: Set[str] = set()
    for node in ast.walk(method_node):
        if isinstance(node, ast.Subscript):
            target = node.value
            if not (isinstance(target, ast.Name) and target.id in names_of_interest):
                continue
            key_node = node.slice
            # Python <3.9 wraps the subscript key in ast.Index; unwrap it.
            if isinstance(key_node, ast.Index):
                key_node = key_node.value
            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                accesses.add(f"{target.id}.{key_node.value}")
        elif isinstance(node, ast.Attribute):
            if node.attr in PANDAS_NON_COLUMN_ATTRIBUTES:
                continue
            if isinstance(node.value, ast.Name) and node.value.id in names_of_interest:
                accesses.add(f"{node.value.id}.{node.attr}")
    return accesses


def get_config_keys_accessed(method_node: ast.FunctionDef) -> Set[str]:
    """
    M_c: pairs of functions that access at least one common configuration key
    (e.g. a hyperparameter read via cfg["seed"] or args.lr).
    """
    return _get_named_subscript_or_attribute_accesses(method_node, CONFIG_LIKE_NAMES)


def get_data_columns_accessed(method_node: ast.FunctionDef) -> Set[str]:
    """
    M_d: pairs of functions that access at least one common data column or
    feature (e.g. df["age"]).
    """
    return _get_named_subscript_or_attribute_accesses(method_node, DATA_LIKE_NAMES)


def get_method_calls(
    method_node: ast.FunctionDef,
    all_methods: Dict[str, ast.FunctionDef]
) -> Set[str]:
    """
    Extract which other methods this method calls (for functional cohesion).
    
    Detects:
    - Direct function calls: my_function()
    - Method calls: self.my_method()
    - Qualified calls: ClassName.method_name()
    
    Args:
        method_node: AST FunctionDef node to analyze
        all_methods: Dictionary of all method names in the module
        
    Returns:
        Set of method names that this method invokes
        
    Example:
        For code in method 'execute': self.prepare(), validate()
        Returns: {'ClassName.prepare', 'validate'}
    """
    from analyzers.common.ast_utils import get_attribute_path
    
    calls = set()
    method_names = set(all_methods.keys())
    
    for node in ast.walk(method_node):
        if isinstance(node, ast.Call):
            func_name = _get_function_name(node.func)
            
            # Direct match
            if func_name in method_names:
                calls.add(func_name)
            # Match qualified name (e.g., "self.method" → "ClassName.method")
            elif '.' in func_name:
                parts = func_name.split('.')
                if len(parts) >= 2:
                    for full_name in method_names:
                        if full_name.endswith('.' + parts[-1]):
                            calls.add(full_name)
    
    return calls


def _get_function_name(func_node) -> str:
    """Extract function name from Call node."""
    from analyzers.common.ast_utils import get_attribute_path
    
    if isinstance(func_node, ast.Name):
        return func_node.id
    elif isinstance(func_node, ast.Attribute):
        return get_attribute_path(func_node)
    return ''
