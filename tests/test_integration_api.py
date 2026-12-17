"""
End-to-end smoke test for the real Flask app: upload a synthetic ML
project as a ZIP, then run every registered analyzer against it through
the actual /api/upload and /api/analyze/<session_id> endpoints.

This is the integration-style coverage the unit test suite intentionally
left out (see README's "Tests" section) - it exercises the subprocess-based
analyzers (pylint, radon) for real, not just the pure-Python logic.

Requires `pylint` and `radon` to be installed and on PATH (they're already
project dependencies, see requirements.txt).
"""
import io
import zipfile

import pytest

import config.settings as config
from server import create_app


PROJECT_FILES = {
    "data/collect.py": (
        "import pandas as pd\n"
        "import requests\n\n"
        "def fetch_raw_data():\n"
        "    requests.get('https://example.com/data.csv')\n"
        "    df = pd.read_csv('data.csv')\n"
        "    return df\n"
    ),
    "data/clean.py": (
        "def clean_data(df):\n"
        "    df = df.dropna()\n"
        "    df = df.drop_duplicates()\n"
        "    return df\n"
    ),
    "features/build_features.py": (
        "from sklearn.preprocessing import StandardScaler\n\n"
        "def build_features(df):\n"
        "    scaler = StandardScaler()\n"
        "    return scaler.fit_transform(df)\n"
    ),
    "model/train.py": (
        "from sklearn.ensemble import RandomForestClassifier\n"
        "from sklearn.model_selection import train_test_split\n\n"
        "def train_model(features, labels):\n"
        "    x_train, x_test, y_train, y_test = train_test_split(features, labels)\n"
        "    model = RandomForestClassifier()\n"
        "    model.fit(x_train, y_train)\n"
        "    return model, x_test, y_test\n"
    ),
    "model/evaluate.py": (
        "from sklearn.metrics import accuracy_score\n\n"
        "def evaluate_model(model, x_test, y_test):\n"
        "    predictions = model.predict(x_test)\n"
        "    return accuracy_score(y_test, predictions)\n"
    ),
}


def _make_project_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, content in PROJECT_FILES.items():
            zf.writestr(path, content)
    return buf.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "SESSION_BASE_PATH", str(tmp_path))
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_upload_detects_a_complete_pipeline(client):
    resp = client.post(
        "/api/upload",
        data={"file": (io.BytesIO(_make_project_zip()), "project.zip")},
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True

    data = body["data"]
    assert "session_id" in data
    pipeline = data["auto_detected_pipeline"]
    assert pipeline["is_valid_pipeline"] is True
    assert pipeline["missing_stages"] == []


def test_full_analyze_with_every_registered_analyzer(client):
    upload_resp = client.post(
        "/api/upload",
        data={"file": (io.BytesIO(_make_project_zip()), "project.zip")},
        content_type="multipart/form-data",
    )
    session_id = upload_resp.get_json()["data"]["session_id"]

    all_analyzers = sorted(config.settings.VALID_ANALYZERS)
    analyze_resp = client.post(
        f"/api/analyze/{session_id}",
        json={"analyzers": all_analyzers},
    )

    assert analyze_resp.status_code == 200, analyze_resp.get_json()
    body = analyze_resp.get_json()
    assert body["success"] is True

    results = body["data"]["results"]
    assert set(results.keys()) == set(all_analyzers)

    for analyzer_id, result in results.items():
        assert "score" in result, f"{analyzer_id} result missing 'score'"
        assert "documentation" in result, f"{analyzer_id} result missing 'documentation'"


def test_analyze_rejects_unknown_analyzer(client):
    upload_resp = client.post(
        "/api/upload",
        data={"file": (io.BytesIO(_make_project_zip()), "project.zip")},
        content_type="multipart/form-data",
    )
    session_id = upload_resp.get_json()["data"]["session_id"]

    resp = client.post(
        f"/api/analyze/{session_id}",
        json={"analyzers": ["not_a_real_analyzer"]},
    )

    assert resp.status_code == 422
    assert resp.get_json()["success"] is False


def test_analyze_unknown_session_returns_404(client):
    resp = client.post(
        "/api/analyze/does-not-exist",
        json={"analyzers": ["pylint"]},
    )

    assert resp.status_code == 404
    assert resp.get_json()["success"] is False
