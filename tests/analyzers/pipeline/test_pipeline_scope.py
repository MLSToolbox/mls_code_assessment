"""
Tests for PipelineScope, extracted out of AnalysisContext so pipeline
metadata normalization and scope queries could be tested on their own,
without needing a full AnalysisContext (file cache, tree metadata, etc).
"""
import pytest

from analyzers.pipeline.pipeline_scope import PipelineScope


def test_empty_metadata_yields_empty_scope():
    scope = PipelineScope(local_path="/project", pipeline_metadata=None)

    assert scope.get_metadata() is None
    assert scope.get_stage_assignments() == {}
    assert scope.get_all_ml_files() == []
    assert scope.get_scan_mode() == "empty_scope"


def test_file_stages_are_normalized_and_sorted():
    metadata = {
        "file_stages": {
            "src\\collect.py": ["data_collection"],
            "src/train.py": ["model_training", "model_training"],  # duplicate stage
        }
    }
    scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)

    assignments = scope.get_stage_assignments()
    assert assignments == {
        "src/collect.py": ["data_collection"],
        "src/train.py": ["model_training"],
    }


def test_missing_stages_and_is_valid_pipeline():
    metadata = {
        "file_stages": {
            "collect.py": ["data_collection"],
            "train.py": ["model_training"],
            # no model_evaluation file -> pipeline incomplete
        }
    }
    scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)

    result = scope.get_metadata()
    assert result["missing_stages"] == ["model_evaluation"]
    assert result["is_valid_pipeline"] is False
    assert result["files_analyzed"] == 2


def test_complete_pipeline_is_valid():
    metadata = {
        "file_stages": {
            "collect.py": ["data_collection"],
            "train.py": ["model_training"],
            "eval.py": ["model_evaluation"],
        }
    }
    scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)

    result = scope.get_metadata()
    assert result["missing_stages"] == []
    assert result["is_valid_pipeline"] is True


def test_invalid_stage_name_raises_value_error():
    metadata = {"file_stages": {"file.py": ["not_a_real_stage"]}}

    with pytest.raises(ValueError, match="Invalid stage"):
        PipelineScope(local_path="/project", pipeline_metadata=metadata)


def test_non_list_stage_assignment_raises_value_error():
    metadata = {"file_stages": {"file.py": "data_collection"}}  # should be a list

    with pytest.raises(ValueError, match="Invalid stage assignments"):
        PipelineScope(local_path="/project", pipeline_metadata=metadata)


def test_get_ml_files_by_stage_filters_correctly():
    metadata = {
        "file_stages": {
            "collect.py": ["data_collection"],
            "train.py": ["model_training"],
            "shared.py": ["data_collection", "model_training"],
        }
    }
    scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)

    assert scope.get_ml_files_by_stage("data_collection") == {
        "data_collection": ["collect.py", "shared.py"]
    }
    assert scope.get_ml_files_by_stage("not_a_real_stage") == {}

    grouped = scope.get_ml_files_by_stage()
    assert grouped["data_collection"] == ["collect.py", "shared.py"]
    assert grouped["model_training"] == ["shared.py", "train.py"]


def test_files_with_no_stages_are_excluded_from_ml_files():
    metadata = {
        "file_stages": {
            "collect.py": ["data_collection"],
            "unrelated.py": [],  # present but no stage -> not ML scope
        }
    }
    scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)

    assert scope.get_all_ml_files() == ["collect.py"]


def test_scan_mode_reflects_manual_override_flag():
    metadata = {"file_stages": {"collect.py": ["data_collection"]}}

    auto_scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)
    assert auto_scope.get_scan_mode() == "pipeline_scope"

    manual_scope = PipelineScope(
        local_path="/project", pipeline_metadata=metadata, manual_override_applied=True
    )
    assert manual_scope.get_scan_mode() == "manual_override_scope"


def test_builds_file_stages_from_detected_stages_when_file_stages_missing():
    """
    When pipeline_metadata only has detected_stages (the raw auto-detection
    shape) and no file_stages key yet, PipelineScope must derive file_stages
    from it instead of treating the pipeline as empty.
    """
    metadata = {
        "detected_stages": {
            "data_collection": [
                {"file": "collect.py", "evidences": [{"method": "import", "value": "requests"}]}
            ]
        }
    }
    scope = PipelineScope(local_path="/project", pipeline_metadata=metadata)

    assert scope.get_stage_assignments() == {"collect.py": ["data_collection"]}
    result = scope.get_metadata()
    assert result["detected_stages"]["data_collection"][0]["evidences"] == [
        {"method": "import", "value": "requests"}
    ]
