import io
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_upload_service
from app.main import app
from app.services.upload_service import UploadService


@pytest.fixture
def storage_root(tmp_path):
    return tmp_path / "sources"


@pytest.fixture
def api_client(db_session, storage_root):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_upload_service] = lambda: UploadService(
        db_session,
        storage_root=storage_root,
        max_bytes=64 * 1024,
    )

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def document_id(api_client):
    org = api_client.post("/organizations/", json={"name": "Org Unggah"}).json()
    response = api_client.post(
        "/documents/",
        json={"organization_id": org["id"], "title": "SOP", "document_type": "sop"},
    )
    return response.json()["id"]


def upload(client, document_id, name, data, **params):
    return client.post(
        f"/documents/{document_id}/versions/upload",
        files={"file": (name, data)},
        params=params,
    )


def docx_bytes(*paragraphs):
    document = DocxDocument()
    for text in paragraphs:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_upload_txt_creates_version_and_extracts(api_client, document_id, storage_root):
    response = upload(api_client, document_id, "catatan.txt", "Dana kegiatan cair H-7.".encode())

    assert response.status_code == 201
    body = response.json()
    assert body["version"]["version_number"] == 1
    assert body["version"]["processing_status"] == "completed"
    assert body["extracted_content_id"] is not None
    assert body["extraction_error"] is None

    stored = list((storage_root / str(document_id)).iterdir())
    assert len(stored) == 1
    assert stored[0].name.endswith("_catatan.txt")


def test_upload_docx_is_extracted_with_blocks(api_client, document_id):
    response = upload(api_client, document_id, "sop.docx", docx_bytes("Langkah 1", "Langkah 2"))

    assert response.status_code == 201
    assert response.json()["extraction_method"] == "python-docx-blocks"


def test_second_upload_becomes_next_version(api_client, document_id):
    upload(api_client, document_id, "a.txt", b"versi satu")
    response = upload(api_client, document_id, "a.txt", b"versi dua")

    assert response.json()["version"]["version_number"] == 2


def test_identical_file_is_rejected_with_409(api_client, document_id):
    upload(api_client, document_id, "a.txt", b"isi sama")
    response = upload(api_client, document_id, "b.txt", b"isi sama")

    assert response.status_code == 409
    assert "versi 1" in response.json()["detail"]


def test_unsupported_extension_returns_415(api_client, document_id):
    assert upload(api_client, document_id, "gambar.png", b"\x89PNG").status_code == 415


def test_too_large_returns_413(api_client, document_id, storage_root):
    response = upload(api_client, document_id, "besar.txt", b"a" * (64 * 1024 + 1))

    assert response.status_code == 413
    assert not storage_root.exists()


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("palsu.pdf", b"bukan pdf"),
        ("palsu.docx", b"PK\x03\x04bukan zip"),
        ("palsu.xlsx", docx_bytes("docx yang diganti namanya")),
        ("biner.txt", b"\x00\x01\x02"),
        ("kosong.txt", b""),
    ],
)
def test_content_not_matching_format_returns_422(api_client, document_id, name, data):
    assert upload(api_client, document_id, name, data).status_code == 422


def test_path_traversal_name_stays_inside_storage(api_client, document_id, storage_root):
    response = upload(api_client, document_id, "..\\..\\evil.txt", b"isi")

    assert response.status_code == 201
    stored_path = response.json()["version"]["file_path"]
    assert storage_root.resolve() in Path(stored_path).resolve().parents
    assert stored_path.endswith("_evil.txt")


def test_unknown_document_returns_404(api_client):
    assert upload(api_client, 9999, "a.txt", b"isi").status_code == 404


def test_extraction_failure_keeps_version_as_failed(api_client, document_id):
    # PDF dengan signature valid tetapi tidak dapat dibaca parser.
    response = upload(api_client, document_id, "rusak.pdf", b"%PDF-1.4 rusak")

    assert response.status_code == 201
    body = response.json()
    assert body["version"]["processing_status"] == "failed"
    assert body["extraction_error"]


def test_upload_without_extract(api_client, document_id):
    response = upload(api_client, document_id, "a.txt", b"isi", extract="false")

    assert response.json()["version"]["processing_status"] == "uploaded"
    assert response.json()["extracted_content_id"] is None


def test_safe_filename():
    assert UploadService.safe_filename("../../x y.pdf", ".pdf") == "x_y.pdf"
    assert UploadService.safe_filename("..pdf", ".pdf") == "berkas.pdf"
    assert UploadService.safe_filename(None, ".txt") == "berkas.txt"
