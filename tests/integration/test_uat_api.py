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


def test_participants_get_sequential_codes_and_balanced_groups(client, store):
    results = [client.post("/uat/participants", json={"nickname": f"  Teman  {i} "}).json() for i in range(6)]
    assert [r["participant_code"] for r in results] == ["P01", "P02", "P03", "P04", "P05", "P06"]
    assert [r["group"] for r in results] == [1, 2, 3, 4, 1, 2]
    registry = store.list_participants()
    assert registry[0]["nickname"] == "Teman 0"
    # Nama panggilan tidak ikut tersimpan bersama jawaban.
    assert store.list_all() == []


def test_participant_needs_nickname(client):
    assert client.post("/uat/participants", json={"nickname": "   "}).status_code == 422


def test_participant_registry_needs_token(client, monkeypatch):
    monkeypatch.setattr(settings, "uat_export_token", "rahasia")
    assert client.get("/uat/participants").status_code == 404
    assert client.get("/uat/participants?token=rahasia").status_code == 200


def test_download_files_are_served(client):
    for name in ["Dokumen_FKD.zip", "FKD_D06_Rundown_Hari_H_FKD_2027.xlsx", "FKD_D02_Timeline_FKD_2027_v2.xlsx"]:
        assert client.get(f"/uat/berkas/{name}").status_code == 200


def test_duplicate_nickname_is_rejected_case_insensitively(client):
    assert client.post("/uat/participants", json={"nickname": "Dewi"}).status_code == 201
    dup = client.post("/uat/participants", json={"nickname": "  dewi "})
    assert dup.status_code == 409
    assert "sudah dipakai" in dup.json()["detail"]
    assert client.post("/uat/participants", json={"nickname": "Dewi2"}).json()["participant_code"] == "P02"


def test_lookup_finds_code_by_nickname(client):
    client.post("/uat/participants", json={"nickname": "Mika W"})
    found = client.get("/uat/participants/lookup", params={"nickname": "mika  w"})
    assert found.status_code == 200
    assert found.json() == {"participant_code": "P01", "nickname": "Mika W"}
    assert client.get("/uat/participants/lookup", params={"nickname": "Tidak Ada"}).status_code == 404


class FakeWorkspaces:
    def __init__(self):
        self.calls = []

    def template(self):
        class Org:
            id = 1
        return Org()

    def ensure(self, code):
        self.calls.append(code)
        return {"organization_id": 7, "created": True}


@pytest.fixture
def workspaces(client):
    from app.api.routes.uat import get_uat_workspace_service
    fake = FakeWorkspaces()
    app.dependency_overrides[get_uat_workspace_service] = lambda: fake
    return fake


def test_workspace_for_registered_participant(client, store, workspaces):
    code = store.register_participant("Rina")["participant_code"]
    response = client.post("/uat/workspaces", json={"participant_code": code.lower()})
    assert response.status_code == 200
    assert response.json()["organization_id"] == 7
    assert workspaces.calls == [code]


def test_workspace_for_unknown_participant_is_refused(client, workspaces):
    assert client.post("/uat/workspaces", json={"participant_code": "P99"}).status_code == 404
    assert workspaces.calls == []


def test_guest_uses_template(client, workspaces):
    response = client.post("/uat/workspaces", json={"participant_code": None})
    assert response.json() == {"organization_id": 1, "created": False}
