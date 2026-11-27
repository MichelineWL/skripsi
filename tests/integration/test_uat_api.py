import pytest
from fastapi.testclient import TestClient

from app.api.routes.uat import get_uat_response_service
from app.core.config import settings
from app.main import app
from app.services.uat_response_service import UatResponseService


@pytest.fixture
def store(tmp_path):
    return UatResponseService(str(tmp_path / "uat" / "responses.jsonl"))


@pytest.fixture
def client(store):
    app.dependency_overrides[get_uat_response_service] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def payload(**overrides):
    body = {
        "participant_code": "p07",
        "group": 2,
        "consent": True,
        "form_version": "uat-fkd-2026-11-27",
        "answers": {"A1.jawaban": "Untuk porsi konsumsi", "A1.batas": ["belum_lengkap"], "kuesioner1.K1": "4"},
    }
    body.update(overrides)
    return body


def test_submission_is_saved_with_uppercase_code(client, store):
    response = client.post("/uat/responses", json=payload())
    assert response.status_code == 201
    assert response.json()["id"]
    records = store.list_all()
    assert len(records) == 1
    assert records[0]["participant_code"] == "P07"
    assert records[0]["answers"]["A1.jawaban"] == "Untuk porsi konsumsi"


@pytest.mark.parametrize(
    "overrides",
    [{"consent": False}, {"group": 5}, {"participant_code": "Budi Santoso"}, {"participant_code": ""}],
)
def test_invalid_submission_is_rejected(client, store, overrides):
    assert client.post("/uat/responses", json=payload(**overrides)).status_code == 422
    assert store.list_all() == []


def test_oversized_answers_are_rejected(client):
    big = {"catatan": "x" * 250_000}
    assert client.post("/uat/responses", json=payload(answers=big)).status_code == 422


def test_export_is_hidden_without_token(client, monkeypatch):
    monkeypatch.setattr(settings, "uat_export_token", "")
    assert client.get("/uat/responses").status_code == 404
    monkeypatch.setattr(settings, "uat_export_token", "rahasia")
    assert client.get("/uat/responses").status_code == 404
    assert client.get("/uat/responses?token=salah").status_code == 404


def test_export_json_and_csv_with_token(client, monkeypatch):
    monkeypatch.setattr(settings, "uat_export_token", "rahasia")
    client.post("/uat/responses", json=payload())
    client.post("/uat/responses", json=payload(participant_code="P08", answers={"C1.status": "ya"}))

    data = client.get("/uat/responses?token=rahasia").json()
    assert [r["participant_code"] for r in data] == ["P07", "P08"]

    csv_text = client.get("/uat/responses.csv?token=rahasia").text
    header = csv_text.splitlines()[0].split(",")
    assert "participant_code" in header and "A1.jawaban" in header and "C1.status" in header
    assert '"[""belum_lengkap""]"' in csv_text


def test_form_page_is_served(client):
    response = client.get("/uat/")
    assert response.status_code == 200
    assert "uat.js" in response.text
