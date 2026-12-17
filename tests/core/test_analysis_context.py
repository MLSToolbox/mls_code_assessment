"""
Tests for AnalysisContext's own responsibility (file/AST/metric caching)
plus a check that its pipeline-scope methods still work end-to-end now
that they delegate to PipelineScope internally - this is a regression
guard for that extraction, not a re-test of PipelineScope's own logic
(covered in tests/analyzers/pipeline/test_pipeline_scope.py).
"""
import os

from core.analysis_context import AnalysisContext


def test_get_file_ast_parses_and_caches(tmp_path):
    (tmp_path / "sample.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    ctx = AnalysisContext("session-1", str(tmp_path))

    tree = ctx.get_file_ast("sample.py")

    assert tree is not None
    assert ctx.get_file_source("sample.py") == "def f():\n    return 1\n"
    # Calling again must hit the cache, not re-read from disk.
    os.remove(tmp_path / "sample.py")
    assert ctx.get_file_ast("sample.py") is tree


def test_get_file_ast_returns_none_for_missing_file(tmp_path):
    ctx = AnalysisContext("session-1", str(tmp_path))
    assert ctx.get_file_ast("does_not_exist.py") is None


def test_file_metrics_round_trip(tmp_path):
    ctx = AnalysisContext("session-1", str(tmp_path))

    assert ctx.has_file_metric("a.py", "cc") is False
    ctx.set_file_metric("a.py", "cc", 7)
    assert ctx.has_file_metric("a.py", "cc") is True
    assert ctx.get_file_metric("a.py", "cc") == 7


def test_global_metrics_round_trip(tmp_path):
    ctx = AnalysisContext("session-1", str(tmp_path))

    assert ctx.get_global_metric("api_score") is None
    ctx.set_global_metric("api_score", 8.5)
    assert ctx.get_global_metric("api_score") == 8.5


def test_clear_cache_resets_everything(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    ctx = AnalysisContext("session-1", str(tmp_path))
    ctx.get_file_ast("a.py")
    ctx.set_global_metric("m", 1)

    ctx.clear_cache()

    assert ctx._file_cache == {}
    assert ctx.get_global_metric("m") is None


def test_pipeline_scope_methods_delegate_correctly(tmp_path):
    """
    Regression test for the AnalysisContext -> PipelineScope extraction:
    every pipeline/scope method on AnalysisContext must behave exactly as
    it did when the logic lived inline.
    """
    metadata = {
        "file_stages": {
            "collect.py": ["data_collection"],
            "train.py": ["model_training"],
        }
    }
    ctx = AnalysisContext("session-1", str(tmp_path), pipeline_metadata=metadata)

    assert ctx.get_stage_assignments() == {
        "collect.py": ["data_collection"],
        "train.py": ["model_training"],
    }
    assert ctx.get_all_ml_files() == ["collect.py", "train.py"]
    assert ctx.get_python_files() == ["collect.py", "train.py"]
    assert ctx.get_scan_mode() == "pipeline_scope"
    assert ctx.get_pipeline_metadata()["is_valid_pipeline"] is False
    assert ctx.get_ml_files_by_stage("data_collection") == {
        "data_collection": ["collect.py"]
    }


def test_mixed_content_overrides_are_normalized_and_looked_up(tmp_path):
    ctx = AnalysisContext(
        "session-1",
        str(tmp_path),
        mixed_content_overrides={"src\\mixed.py": True, "clean.py": False},
    )

    assert ctx.get_mixed_content_override("src/mixed.py") is True
    assert ctx.get_mixed_content_override("clean.py") is False
    assert ctx.get_mixed_content_override("unseen.py") is None
