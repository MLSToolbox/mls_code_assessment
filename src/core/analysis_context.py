import ast
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from analyzers.common.package_utils import transverse_tree_to_get_packages_and_files, extract_file_features
from analyzers.common.path_utils import normalize_file_path
from analyzers.pipeline.pipeline_scope import PipelineScope

logger = logging.getLogger(__name__)


@dataclass
class FileFeatures:
    """Extracted features from a file's AST."""
    definitions: Set[str] = field(default_factory=set)
    imports: List[ast.AST] = field(default_factory=list)
    calls: List[ast.Call] = field(default_factory=list)
    attributes: Set[str] = field(default_factory=set)
    names: Set[str] = field(default_factory=set)
    name_nodes: List[ast.Name] = field(default_factory=list)
    constants: Set[str] = field(default_factory=set)
    files_accessed: Set[str] = field(default_factory=set)
@dataclass
class FileAnalysisCache:
    """Cache for a single file analysis."""

    file_path: str
    ast_tree: Optional[ast.Module] = None
    source_code: Optional[str] = None
    metrics: Dict[str, Any] = field(default_factory=dict)
    features: Optional[FileFeatures] = None


class AnalysisContext:
    """
    Shared context for analyzers.

    - Caches AST/source/metric data per file.
    - Exposes pipeline-scoped file discovery, delegating the actual
      pipeline-metadata normalization and scope logic to PipelineScope
      (kept separate so this class only has to worry about caching).
    """

    def __init__(
        self,
        session_id: str,
        local_path: str,
        pipeline_metadata: Optional[Dict[str, Any]] = None,
        tree_metadata: Optional[Dict[str, Any]] = None,
        manual_override_applied: bool = False,
        mixed_content_overrides: Optional[Dict[str, bool]] = None,
    ):
        self.session_id = session_id
        self.local_path = local_path
        self._file_cache: Dict[str, FileAnalysisCache] = {}
        self._global_metrics: Dict[str, Any] = {}
        self._packages_and_files: Optional[List[Any]] = None
        self._tree_metadata: Optional[Dict[str, Any]] = tree_metadata
        self._python_files_cache: Optional[List[str]] = None  # Cache for file discovery
        self._pipeline_scope = PipelineScope(local_path, pipeline_metadata, manual_override_applied)
        self._mixed_content_overrides: Dict[str, bool] = {}
        for raw_path, value in (mixed_content_overrides or {}).items():
            normalized = self._normalize_file_path(raw_path)
            if normalized:
                self._mixed_content_overrides[normalized] = bool(value)

    def get_file_ast(self, file_path: str) -> Optional[ast.Module]:
        normalized_path = self._normalize_file_path(file_path)
        if normalized_path not in self._file_cache:
            self._file_cache[normalized_path] = FileAnalysisCache(normalized_path)

        cache = self._file_cache[normalized_path]
        if cache.ast_tree is None:
            try:
                cache.source_code = self._read_file(normalized_path)
                cache.ast_tree = ast.parse(cache.source_code, filename=normalized_path)
            except (SyntaxError, FileNotFoundError, UnicodeDecodeError) as e:
                logger.warning("Could not parse %s: %s", normalized_path, e)
                return None

        return cache.ast_tree

    def get_file_features(self, file_path: str) -> Optional[FileFeatures]:
        normalized_path = self._normalize_file_path(file_path)
        if normalized_path not in self._file_cache:
            self._file_cache[normalized_path] = FileAnalysisCache(normalized_path)
        cache = self._file_cache[normalized_path]
        if cache.features is not None:
            return cache.features
        tree = self.get_file_ast(normalized_path)
        if not tree:
            cache.features = FileFeatures()
            return cache.features

        raw_features = extract_file_features(tree)
        features = FileFeatures(**raw_features)

        cache.features = features
        return features

    def get_file_source(self, file_path: str) -> Optional[str]:
        normalized_path = self._normalize_file_path(file_path)
        if normalized_path not in self._file_cache:
            self._file_cache[normalized_path] = FileAnalysisCache(normalized_path)

        cache = self._file_cache[normalized_path]
        if cache.source_code is None:
            try:
                cache.source_code = self._read_file(normalized_path)
            except (FileNotFoundError, UnicodeDecodeError) as e:
                logger.warning("Could not read %s: %s", normalized_path, e)
                return None

        return cache.source_code

    def set_file_metric(self, file_path: str, metric_name: str, value: Any) -> None:
        normalized_path = self._normalize_file_path(file_path)
        if normalized_path not in self._file_cache:
            self._file_cache[normalized_path] = FileAnalysisCache(normalized_path)

        self._file_cache[normalized_path].metrics[metric_name] = value

    def _get_packages_and_files_from_tree(self) -> List[Any]:
        dir_list = []
        transverse_tree_to_get_packages_and_files(self._tree_metadata, dir_list=dir_list)
        return dir_list

    def set_packages_and_files(self, packages_and_files: List[Any]) -> None:
        self._packages_and_files = packages_and_files

    def get_packages_and_files(self) -> Optional[List[Any]]:
        if self._packages_and_files is None:
            self._packages_and_files = self._get_packages_and_files_from_tree()
        return self._packages_and_files

    def get_file_metric(self, file_path: str, metric_name: str) -> Optional[Any]:
        normalized_path = self._normalize_file_path(file_path)
        if normalized_path in self._file_cache:
            return self._file_cache[normalized_path].metrics.get(metric_name)
        return None

    def set_global_metric(self, metric_name: str, value: Any) -> None:
        self._global_metrics[metric_name] = value

    def get_global_metric(self, metric_name: str) -> Optional[Any]:
        return self._global_metrics.get(metric_name)

    def has_file_metric(self, file_path: str, metric_name: str) -> bool:
        normalized_path = self._normalize_file_path(file_path)
        if normalized_path in self._file_cache:
            return metric_name in self._file_cache[normalized_path].metrics
        return False

    def _read_file(self, file_path: str) -> str:
        full_path = file_path if os.path.isabs(file_path) else os.path.join(self.local_path, file_path)
        with open(full_path, "r", encoding="utf-8") as f:
            return f.read()

    def get_python_files(self) -> List[str]:
        """
        Get files inside ML pipeline scope.

        Scope rule: only files with at least one stage assignment in file_stages.
        """
        if self._python_files_cache is not None:
            return self._python_files_cache

        self._python_files_cache = self._pipeline_scope.get_all_ml_files()
        return self._python_files_cache

    def get_scan_mode(self) -> str:
        return self._pipeline_scope.get_scan_mode()

    def _get_filtered_all_python_files(self) -> List[str]:
        excluded_patterns = [
            "__init__.py",
            "__pycache__",
            ".pyc",
            ".pyo",
            "venv/",
            ".venv/",
            "env/",
            "site-packages/",
            "dist/",
            "build/",
            ".pytest_cache/",
            ".tox/",
        ]

        python_files: List[str] = []
        for root, dirs, files in os.walk(self.local_path):
            dirs[:] = [d for d in dirs if not any(excl.rstrip("/") in d for excl in excluded_patterns)]

            for file in files:
                if not file.endswith(".py"):
                    continue
                if any(pattern in file or pattern in root for pattern in excluded_patterns):
                    continue

                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, self.local_path)
                python_files.append(self._normalize_file_path(rel_path))

        return sorted(set(python_files))

    def get_all_python_files(self) -> List[str]:
        return self._get_filtered_all_python_files()

    def clear_cache(self) -> None:
        self._file_cache.clear()
        self._global_metrics.clear()
        self._python_files_cache = None
        self._packages_and_files = None

    def get_pipeline_metadata(self) -> Optional[Dict[str, Any]]:
        return self._pipeline_scope.get_metadata()

    def get_mixed_content_override(self, file_path: str) -> Optional[bool]:
        """
        User-provided override for a file's mixed-content (MPC) classification,
        or None if the user hasn't overridden it (defer to the automatic
        ML-content detection).
        """
        normalized_path = self._normalize_file_path(file_path)
        return self._mixed_content_overrides.get(normalized_path)

    def get_tree_metadata(self) -> Optional[Dict[str, Any]]:
        """
        Get tree structure metadata.

        Returns:
            Tree structure metadata from TreeGenerator or None if not available
        """
        return self._tree_metadata

    def get_stage_assignments(self) -> Dict[str, List[str]]:
        """Return normalized file->stages assignments from pipeline metadata."""
        return self._pipeline_scope.get_stage_assignments()

    def get_ml_files_by_stage(self, stage: Optional[str] = None) -> Dict[str, List[str]]:
        return self._pipeline_scope.get_ml_files_by_stage(stage)

    def get_all_ml_files(self) -> List[str]:
        return self._pipeline_scope.get_all_ml_files()

    def _normalize_file_path(self, file_path: str) -> str:
        return normalize_file_path(file_path, self.local_path)
