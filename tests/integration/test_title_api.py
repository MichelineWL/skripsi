import json

import pytest
from fastapi.testclient import TestClient

from app.api.routes.titles import get_title_service
from app.core.database import get_db
from app.main import app
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.services.title_service import GeminiTitleGenerator, TitleService, clean_suggestion, is_generic_title


@pytest.mark.parametrize("name", [
    "WhatsApp Image 2026-12-01 at 13.05.22",
    "WhatsApp Image 2026-12-01 at 13.05.22.jpeg",
    "IMG_20261201_130522",
    "IMG-20261201-WA0003",
    "PXL_20261201_060522",
    "Screenshot 2026-12-01 130522",
    "CamScanner 01-12-2026 13.05",
    "Scan 1",
    "Untitled",
    "Dokumen tanpa judul",
    "document",
    "20261201_130522",
    "01-12-2026",
    "",
])
def test_generic_names_are_detected(name):
    assert is_generic_title(name)


@pytest.mark.parametrize("name", [
    "Catatan Rapat Divisi Logistik",
    "Rundown FKD 2027",
    "SOP Peminjaman Barang",
    "LPJ Konsumsi",
    "Dokumen Sponsorship FKD",
])
def test_descriptive_names_are_kept(name):
    assert not is_generic_title(name)


def test_clean_suggestion_strips_quotes_and_extension():
    assert clean_suggestion('  "Notulen  Rapat Logistik.pdf" ') == "Notulen Rapat Logistik"


class FakeGenerator:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.reply


@pytest.fixture
def setup(db_session):
    org = Organization(name="Org A")
    db_session.add(org)
    db_session.flush()
    doc = Document(organization_id=org.id, title="WhatsApp Image 2026-12-01 at 13.05", document_type="notulen")
    db_session.add(doc)
    db_session.flush()
    version = DocumentVersion(document_id=doc.id, version_number=1, file_path="x", file_hash="h1")
    db_session.add(version)
    db_session.flush()
    db_session.add(ExtractedContent(
        document_version_id=version.id, extraction_method="gemini-ocr-paged",
        content="Catatan Rapat Divisi Logistik - Konsumsi FKD 2027\nNasi kotak | 440",
        extraction_status="completed", review_status="needs_review",
    ))
    db_session.commit()
    return doc


@pytest.fixture
def client(db_session):
    generator = GeminiTitleGenerator(FakeGenerator(json.dumps({"title": "Catatan Rapat Logistik Konsumsi FKD 2027"})))
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_title_service] = lambda: TitleService(db_session, generator)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_suggestion_uses_the_read_content(client, setup):
    response = client.post(f"/documents/{setup.id}/title-suggestion")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generic"] is True
    assert body["suggestion"] == "Catatan Rapat Logistik Konsumsi FKD 2027"


def test_rename_and_library_flag(client, db_session, setup):
    library = client.get(f"/library/?organization_id={setup.organization_id}").json()
    assert library[0]["generic_title"] is True

    renamed = client.put(f"/documents/{setup.id}/title", json={"title": "  Catatan   Rapat Logistik "})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Catatan Rapat Logistik"
    library = client.get(f"/library/?organization_id={setup.organization_id}").json()
    assert library[0]["generic_title"] is False

    assert client.put("/documents/999/title", json={"title": "X"}).status_code == 404
    assert client.put(f"/documents/{setup.id}/title", json={"title": "   "}).status_code == 400


def test_no_suggestion_without_read_content(client, db_session, setup):
    doc = Document(organization_id=setup.organization_id, title="Scan 1", document_type="sop")
    db_session.add(doc)
    db_session.commit()
    response = client.post(f"/documents/{doc.id}/title-suggestion")
    assert response.status_code == 400
    assert "belum terbaca" in response.json()["detail"]


def test_generic_model_reply_is_rejected():
    generator = GeminiTitleGenerator(FakeGenerator(json.dumps({"title": "IMG_2026"})))
    with pytest.raises(Exception, match="saran nama"):
        generator.generate("sop", "isi")
