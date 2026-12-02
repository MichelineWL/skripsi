"""Alur berkas saat memakai Supabase Storage (deploy), dengan Supabase tiruan
lewat httpx.MockTransport: unggah langsung dari browser, ekstraksi, unduh,
pratinjau, dan hapus."""

import json
from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.core.file_store as file_store
from app.api.routes.documents import get_document_deletion_service
from app.core.database import get_db
from app.core.file_store import SupabaseFileStore
from app.main import app
from app.models.document_version import DocumentVersion
from app.services.document_deletion_service import DocumentDeletionService

URL = "https://proj.supabase.co"
BUCKET = "sources"


class FakeSupabase:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        assert path.startswith("/storage/v1/")
        rest = path[len("/storage/v1/"):]
        if request.method == "PUT" and rest.startswith(f"object/upload/sign/{BUCKET}/"):
            assert request.url.params.get("token") == "up"
            self.objects[rest[len(f"object/upload/sign/{BUCKET}/"):]] = request.content
            return httpx.Response(200, json={"Key": rest})
        if request.method == "POST" and rest.startswith(f"object/upload/sign/{BUCKET}/"):
            key = rest[len(f"object/upload/sign/{BUCKET}/"):]
            return httpx.Response(200, json={"url": f"/object/upload/sign/{BUCKET}/{key}?token=up"})
        if request.method == "POST" and rest.startswith(f"object/sign/{BUCKET}/"):
            key = rest[len(f"object/sign/{BUCKET}/"):]
            if key not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            return httpx.Response(200, json={"signedURL": f"/object/sign/{BUCKET}/{key}?token=dl"})
        if request.method == "DELETE" and rest == f"object/{BUCKET}":
            for key in json.loads(request.content)["prefixes"]:
                self.objects.pop(key, None)
            return httpx.Response(200, json=[])
        if rest.startswith(f"object/{BUCKET}/"):
            assert request.headers["authorization"] == "Bearer service-key"
            key = rest[len(f"object/{BUCKET}/"):]
            if request.method == "POST":
                self.objects[key] = request.content
                return httpx.Response(200, json={"Key": key})
            if key not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            return httpx.Response(200, content=self.objects[key] if request.method == "GET" else b"")
        return httpx.Response(404)


@pytest.fixture
def supabase(monkeypatch):
    fake = FakeSupabase()
    client = httpx.Client(transport=httpx.MockTransport(fake.handler))
    store = SupabaseFileStore(url=URL, key="service-key", bucket=BUCKET, client=client)
    monkeypatch.setattr(file_store, "_store", store)
    fake.client = client
    return fake


class FakeQdrant:
    def delete_vectors(self, ids):
        pass


@pytest.fixture
def api(db_session, supabase):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_document_deletion_service] = lambda: DocumentDeletionService(
        db_session, qdrant_service=FakeQdrant()
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def document_id(api):
    org = api.post("/organizations/", json={"name": "Org Cloud"}).json()
    return api.post(
        "/documents/", json={"organization_id": org["id"], "title": "SOP", "document_type": "sop"}
    ).json()["id"]


def direct_upload(api, supabase, document_id, name, data):
    ticket = api.post(
        f"/documents/{document_id}/versions/upload-url", json={"filename": name, "size": len(data)}
    )
    assert ticket.status_code == 200, ticket.text
    ticket = ticket.json()
    assert ticket["direct"] is True
    # Browser mengirim berkas langsung ke Supabase.
    put = supabase.client.put(ticket["upload_url"], content=data)
    assert put.status_code == 200
    return api.post(
        f"/documents/{document_id}/versions/upload-complete",
        json={"filename": name, "upload_key": ticket["upload_key"]},
    )


def test_direct_upload_stores_in_supabase_and_extracts(api, supabase, db_session, document_id):
    response = direct_upload(api, supabase, document_id, "catatan.txt", "Rapat divisi logistik.".encode())

    assert response.status_code == 201, response.text
    body = response.json()
    assert body.get("extraction_error") is None
    assert body["extracted_characters"] > 0

    version = db_session.scalar(select(DocumentVersion))
    assert version.file_path.startswith(f"supabase://{BUCKET}/{document_id}/")
    assert version.file_size == len("Rapat divisi logistik.".encode())
    # Salinan sementara di incoming/ sudah dihapus; tinggal berkas final.
    assert list(supabase.objects) == [version.file_path.split("/", 3)[3]]


def test_direct_upload_rejects_wrong_content_and_cleans_incoming(api, supabase, document_id):
    response = direct_upload(api, supabase, document_id, "palsu.pdf", b"bukan pdf")

    assert response.status_code == 422
    assert supabase.objects == {}


def test_ticket_checks_format_and_size_before_upload(api, document_id):
    bad_type = api.post(f"/documents/{document_id}/versions/upload-url", json={"filename": "a.exe", "size": 10})
    too_big = api.post(
        f"/documents/{document_id}/versions/upload-url", json={"filename": "a.pdf", "size": 500 * 1024 * 1024}
    )

    assert bad_type.status_code == 415
    assert too_big.status_code == 413


def test_complete_rejects_key_of_other_document(api, supabase, document_id):
    supabase.objects["incoming/999/x.txt"] = b"isi"
    response = api.post(
        f"/documents/{document_id}/versions/upload-complete",
        json={"filename": "a.txt", "upload_key": "incoming/999/x.txt"},
    )

    assert response.status_code == 400
    assert "incoming/999/x.txt" in supabase.objects


def test_download_redirects_to_signed_link_and_preview_reads_file(api, supabase, document_id):
    direct_upload(api, supabase, document_id, "catatan.txt", "Isi catatan.".encode())

    download = api.get(f"/library/{document_id}/file", params={"download": True}, follow_redirects=False)
    preview = api.get(f"/library/{document_id}/preview")

    assert download.status_code == 307
    assert download.headers["location"].startswith(f"{URL}/storage/v1/object/sign/{BUCKET}/")
    assert "download=catatan.txt" in download.headers["location"]
    assert preview.status_code == 200
    assert "Isi catatan." in preview.json()["html"]


def test_library_lists_size_without_downloading(api, supabase, document_id):
    direct_upload(api, supabase, document_id, "catatan.txt", b"12345")
    org_id = api.get(f"/documents/{document_id}").json()["organization_id"]

    rows = api.get("/library/", params={"organization_id": org_id}).json()

    assert rows[0]["versions"][0]["size_bytes"] == 5


def test_delete_removes_file_from_supabase(api, supabase, document_id):
    direct_upload(api, supabase, document_id, "catatan.txt", b"hapus saya")
    assert supabase.objects

    response = api.delete(f"/documents/{document_id}")

    assert response.status_code == 204
    assert supabase.objects == {}


def test_local_storage_ticket_says_not_direct(db_session, tmp_path, monkeypatch):
    from app.core.file_store import LocalFileStore
    from app.core.dependencies import get_upload_service
    from app.services.upload_service import UploadService

    monkeypatch.setattr(file_store, "_store", LocalFileStore(tmp_path))

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_upload_service] = lambda: UploadService(db_session, storage_root=tmp_path)
    try:
        with TestClient(app) as client:
            org = client.post("/organizations/", json={"name": "Org Lokal"}).json()
            doc = client.post(
                "/documents/", json={"organization_id": org["id"], "title": "SOP", "document_type": "sop"}
            ).json()
            ticket = client.post(f"/documents/{doc['id']}/versions/upload-url", json={"filename": "a.txt", "size": 3})
    finally:
        app.dependency_overrides.clear()

    assert ticket.json() == {"direct": False, "upload_url": None, "upload_key": None}
