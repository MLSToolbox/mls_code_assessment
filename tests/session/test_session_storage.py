"""
Tests for SessionStorage. Includes a regression test for the
SessionStorage.delete_metadata() bug fixed in this session (it didn't
exist at all; SessionManager.cleanup() called it and would crash with
AttributeError if ever invoked).
"""
import os

import pytest

from session.session_storage import SessionStorage


def test_save_and_load_metadata_round_trip(tmp_path):
    base_path = str(tmp_path)
    SessionStorage.save_metadata(
        session_id="session-1",
        base_path=base_path,
        local_path="/tmp/mls_sessions/session-1",
        tree_structure={"name": "root"},
        auto_detected_pipeline={"is_valid_pipeline": True},
        ttl_minutes=60,
    )

    metadata = SessionStorage.load_metadata("session-1", base_path)

    assert metadata is not None
    assert metadata["session_id"] == "session-1"
    assert metadata["tree_structure"] == {"name": "root"}
    assert metadata["analysis_results"] == {}


def test_load_metadata_returns_none_for_unknown_session(tmp_path):
    assert SessionStorage.load_metadata("does-not-exist", str(tmp_path)) is None


def test_load_metadata_returns_none_once_expired(tmp_path):
    base_path = str(tmp_path)
    SessionStorage.save_metadata(
        session_id="expired-session",
        base_path=base_path,
        local_path="/tmp/mls_sessions/expired-session",
        tree_structure={},
        auto_detected_pipeline={},
        ttl_minutes=-1,  # already expired as soon as it's written
    )

    assert SessionStorage.load_metadata("expired-session", base_path) is None
    assert SessionStorage.exists("expired-session", base_path) is False


def test_exists_true_only_for_valid_session(tmp_path):
    base_path = str(tmp_path)
    assert SessionStorage.exists("missing", base_path) is False

    SessionStorage.save_metadata(
        session_id="valid-session",
        base_path=base_path,
        local_path="/tmp/mls_sessions/valid-session",
        tree_structure={},
        auto_detected_pipeline={},
        ttl_minutes=60,
    )
    assert SessionStorage.exists("valid-session", base_path) is True


def test_update_analysis_results_persists_results(tmp_path):
    base_path = str(tmp_path)
    SessionStorage.save_metadata(
        session_id="session-2",
        base_path=base_path,
        local_path="/tmp/mls_sessions/session-2",
        tree_structure={},
        auto_detected_pipeline={},
        ttl_minutes=60,
    )

    SessionStorage.update_analysis_results(
        "session-2", base_path, {"pylint_score": {"score": 9.5}}
    )

    metadata = SessionStorage.load_metadata("session-2", base_path)
    assert metadata["analysis_results"] == {"pylint_score": {"score": 9.5}}


def test_update_analysis_results_raises_for_unknown_session(tmp_path):
    with pytest.raises(ValueError):
        SessionStorage.update_analysis_results("missing", str(tmp_path), {})


def test_delete_metadata_removes_the_session_directory(tmp_path):
    """Regression test for the missing delete_metadata() bug."""
    base_path = str(tmp_path)
    SessionStorage.save_metadata(
        session_id="to-delete",
        base_path=base_path,
        local_path="/tmp/mls_sessions/to-delete",
        tree_structure={},
        auto_detected_pipeline={},
        ttl_minutes=60,
    )
    session_dir = os.path.join(base_path, "to-delete")
    assert os.path.isdir(session_dir)

    SessionStorage.delete_metadata("to-delete", base_path)

    assert not os.path.exists(session_dir)
    assert SessionStorage.load_metadata("to-delete", base_path) is None


def test_delete_metadata_is_safe_to_call_twice(tmp_path):
    """Deleting an already-missing session must not raise."""
    base_path = str(tmp_path)
    SessionStorage.delete_metadata("never-existed", base_path)
    SessionStorage.delete_metadata("never-existed", base_path)
