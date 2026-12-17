"""
Tests for FileHandler's ZIP-safety hardening: path-traversal (zip slip)
rejection and the uncompressed-size (zip bomb) guard.
"""
import io
import os
import zipfile

import pytest

import config.settings as config
from core.exceptions import SessionError
from session.file_handler import FileHandler


def _make_zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture
def file_handler(tmp_path):
    return FileHandler(str(tmp_path))


def test_normal_zip_extracts_successfully(file_handler):
    zip_bytes = _make_zip({"normal.py": "print(1)"})

    workspace = file_handler.create_session_workspace("ok-session", zip_bytes, "zip")

    assert os.path.isfile(os.path.join(workspace, "normal.py"))


@pytest.mark.parametrize(
    "malicious_path",
    [
        "../../evil.txt",
        "../evil.txt",
        "a/../../evil.txt",
    ],
)
def test_rejects_path_traversal_entries(file_handler, malicious_path):
    zip_bytes = _make_zip({malicious_path: "pwned", "normal.py": "print(1)"})

    with pytest.raises(SessionError, match="unsafe path"):
        file_handler.create_session_workspace("evil-session", zip_bytes, "zip")


def test_rejects_zip_exceeding_uncompressed_size_limit(file_handler, monkeypatch):
    monkeypatch.setattr(config.settings, "MAX_ZIP_UNCOMPRESSED_SIZE_BYTES", 10)
    zip_bytes = _make_zip({"big.txt": "x" * 1000})

    with pytest.raises(SessionError, match="exceeds"):
        file_handler.create_session_workspace("bomb-session", zip_bytes, "zip")


def test_rejected_zip_does_not_leave_a_workspace_directory_behind(file_handler, tmp_path):
    zip_bytes = _make_zip({"../evil.txt": "pwned"})

    with pytest.raises(SessionError):
        file_handler.create_session_workspace("cleanup-session", zip_bytes, "zip")

    assert not os.path.exists(os.path.join(str(tmp_path), "cleanup-session"))
