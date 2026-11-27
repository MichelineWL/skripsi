import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_review_service
from app.main import app
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.services.extraction_service import ExtractionService
from app.services.review_service import ReviewService


class FakeQdrant:
    def __init__(self, fail=False):
        self.deleted = []
        self.fail = fail

    def delete_vectors(self, vector_ids):
        if self.fail:
            raise RuntimeError("qdrant down")
        self.deleted.extend(vector_ids)

    def close(self):
        pass


@pytest.fixture
def qdrant():
    return FakeQdrant()


@pytest.fixture
def client(db_session, qdrant):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_review_service] = lambda: ReviewService(
        db_session,
        qdrant_service_factory=lambda: qdrant,
    )

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def make_content(db, content, method="utf-8", org_name="Org A"):
    org = db.query(Organization).filter_by(name=org_name).first()
    if org is None:
        org = Organization(name=org_name)
        db.add(org)
        db.flush()
    document = Document(organization_id=org.id, title=f"Dok {org_name}", document_type="sop")
    db.add(document)
    db.flush()
    version = DocumentVersion(
        document_id=document.id, version_number=1, file_path="x", file_hash="h", processing_status="completed"
    )
    db.add(version)
    db.flush()
    extracted = ExtractedContent(
        document_version_id=version.id,
        extraction_method=method,
        content=content,
        extraction_status="completed",
    )
    db.add(extracted)
    db.commit()
    return org.id, extracted


def add_chunks(db, extracted, vector_ids):
    for index, vector_id in enumerate(vector_ids):
        db.add(
            Chunk(
                extracted_content_id=extracted.id,
                document_version_id=extracted.document_version_id,
                chunk_index=index,
                content="potongan",
                locator=f"extracted_content:{extracted.id}:chunk:{index}",
                vector_id=vector_id,
            )
        )
    db.commit()


LONG_TEXT = "Prosedur pencairan dana kegiatan. " * 10


def test_new_content_waits_for_review(client, db_session):
    org_id, extracted = make_content(db_session, LONG_TEXT)

    queue = client.get("/reviews/", params={"organization_id": org_id, "status": "needs_review"}).json()

    assert [item["id"] for item in queue] == [extracted.id]
    assert queue[0]["chunk_count"] == 0


def test_queue_is_scoped_to_organization(client, db_session):
    make_content(db_session, LONG_TEXT, org_name="Org A")
    other_org, _ = make_content(db_session, LONG_TEXT, org_name="Org B")

    queue = client.get("/reviews/", params={"organization_id": other_org}).json()

    assert {item["document_title"] for item in queue} == {"Dok Org B"}


def test_approve_records_reviewer_and_history(client, db_session):
    _, extracted = make_content(db_session, LONG_TEXT)

    body = client.post(f"/reviews/{extracted.id}/approve", json={"reviewer": "Rina", "note": "ok"}).json()

    assert body["review_status"] == "approved"
    assert body["reviewed_by"] == "Rina"
    assert [h["action"] for h in body["history"]] == ["approve"]


def test_correction_keeps_raw_text(client, db_session):
    _, extracted = make_content(db_session, "Dana cair H-7 sebelum acara.")

    body = client.post(
        f"/reviews/{extracted.id}/approve",
        json={"reviewer": "Rina", "corrected_content": "Dana cair H-7 sebelum acara utama."},
    ).json()

    assert body["content"] == "Dana cair H-7 sebelum acara."
    assert body["reviewed_content"] == "Dana cair H-7 sebelum acara utama."
    assert body["has_correction"] is True
    assert [h["action"] for h in body["history"]] == ["approve", "correct"]


def test_correction_equal_to_raw_is_not_stored(client, db_session):
    _, extracted = make_content(db_session, LONG_TEXT)

    body = client.post(
        f"/reviews/{extracted.id}/approve",
        json={"reviewer": "Rina", "corrected_content": LONG_TEXT},
    ).json()

    assert body["reviewed_content"] is None


def test_correction_that_changes_page_count_is_rejected(client, db_session):
    _, extracted = make_content(db_session, "Hal 1\fHal 2", method=ExtractionService.PAGED_PDF_METHOD)

    response = client.post(
        f"/reviews/{extracted.id}/approve",
        json={"reviewer": "Rina", "corrected_content": "Hal 1 dan 2"},
    )

    assert response.status_code == 422
    assert "halaman" in response.json()["detail"]
    db_session.refresh(extracted)
    assert extracted.review_status == "needs_review"


def test_reject_requires_note(client, db_session):
    _, extracted = make_content(db_session, LONG_TEXT)

    response = client.post(f"/reviews/{extracted.id}/reject", json={"reviewer": "Rina", "note": "  "})

    assert response.status_code == 422


def test_reject_unpublishes_indexed_chunks(client, db_session, qdrant):
    _, extracted = make_content(db_session, LONG_TEXT)
    client.post(f"/reviews/{extracted.id}/approve", json={"reviewer": "Rina"})
    add_chunks(db_session, extracted, ["v1", "v2"])

    body = client.post(
        f"/reviews/{extracted.id}/reject", json={"reviewer": "Rina", "note": "salah dokumen"}
    ).json()

    assert body["review_status"] == "rejected"
    assert body["chunk_count"] == 0
    assert qdrant.deleted == ["v1", "v2"]
    assert "unpublish" in [h["action"] for h in body["history"]]


def test_correcting_indexed_content_unpublishes_stale_chunks(client, db_session, qdrant):
    _, extracted = make_content(db_session, "Teks lama")
    client.post(f"/reviews/{extracted.id}/approve", json={"reviewer": "Rina"})
    add_chunks(db_session, extracted, ["v1"])

    body = client.post(
        f"/reviews/{extracted.id}/approve",
        json={"reviewer": "Rina", "corrected_content": "Teks baru"},
    ).json()

    assert body["chunk_count"] == 0
    assert qdrant.deleted == ["v1"]


def test_vector_cleanup_failure_is_reported_not_fatal(db_session):
    _, extracted = make_content(db_session, LONG_TEXT)
    service = ReviewService(db_session, qdrant_service_factory=lambda: FakeQdrant(fail=True))
    service.approve(extracted.id, reviewer="Rina")
    add_chunks(db_session, extracted, ["v1"])

    body = service.reject(extracted.id, reviewer="Rina", note="duplikat")

    assert body["review_status"] == "rejected"
    assert body["chunk_count"] == 0
    assert body["cleanup_warning"]


def test_unknown_content_returns_404(client):
    assert client.get("/reviews/999").status_code == 404


def test_unknown_status_filter_returns_422(client, db_session):
    org_id, _ = make_content(db_session, LONG_TEXT)

    assert client.get("/reviews/", params={"organization_id": org_id, "status": "x"}).status_code == 422


def test_ingest_endpoint_refuses_unreviewed_content(client, db_session):
    _, extracted = make_content(db_session, LONG_TEXT)
    version = db_session.get(DocumentVersion, extracted.document_version_id)

    response = client.post(
        f"/documents/{version.document_id}/versions/{version.id}"
        f"/extracted-contents/{extracted.id}/ingest"
    )

    assert response.status_code == 400
    assert "belum disetujui" in response.json()["detail"]


# ---------- validasi struktur & peringatan ----------


def test_docx_block_count_must_stay():
    method = ExtractionService.DOCX_METHOD
    ReviewService.validate_structure(method, "A\n\nB", "A diperbaiki\n\nB")
    with pytest.raises(Exception, match="blok"):
        ReviewService.validate_structure(method, "A\n\nB", "A B")


def test_xlsx_row_numbers_must_stay():
    method = ExtractionService.XLSX_METHOD
    original = "General\n1\tNama: Rina\n2\tNama: Budi"
    ReviewService.validate_structure(method, original, "General\n1\tNama: Rina S.\n2\tNama: Budi")
    with pytest.raises(Exception, match="baris"):
        ReviewService.validate_structure(method, original, "General\n1\tNama: Rina\n3\tNama: Budi")


def test_warnings_for_empty_pdf_pages_and_broken_chars():
    content = f"{LONG_TEXT}\f\f{LONG_TEXT}�"
    warnings = ReviewService.quality_warnings(ExtractionService.PAGED_PDF_METHOD, content)

    assert any("hlm. 2" in w for w in warnings)
    assert any("karakter rusak" in w for w in warnings)


def test_warnings_for_short_and_legacy_text():
    warnings = ReviewService.quality_warnings("pypdf", "pendek")

    assert any("Format ekstraksi lama" in w for w in warnings)
    assert any("sangat pendek" in w for w in warnings)


def test_clean_docx_has_no_warnings():
    assert ReviewService.quality_warnings(ExtractionService.DOCX_METHOD, LONG_TEXT) == []
