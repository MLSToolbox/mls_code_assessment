"""
Shared file-path normalization, used by both AnalysisContext (file caching)
and PipelineScope (pipeline metadata/scope) so the two agree on what a
"normalized" relative path looks like without duplicating the logic.
"""
import os


def normalize_file_path(file_path: str, local_path: str) -> str:
    """
    Normalize a file path to a forward-slash relative path under local_path.

    Args:
        file_path: Path to normalize (absolute or relative, '/' or '\\').
        local_path: The project root paths are made relative to.

    Returns:
        A forward-slash relative path, or "" if file_path is empty/invalid.
    """
    if not isinstance(file_path, str) or not file_path:
        return ""

    normalized = file_path.replace("\\", "/")
    if os.path.isabs(normalized):
        normalized = os.path.relpath(normalized, local_path)

    normalized = os.path.normpath(normalized).replace("\\", "/")
    if normalized in (".", ""):
        return ""
    return normalized.lstrip("/")
