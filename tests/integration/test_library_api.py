from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.services.library_service import display_name

import pytest


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def add_doc(db, org, title, file_path=None, review=None, indexed=False, versions=1, extraction="completed"):
    doc = Document(organization_id=org.id, title=title, document_type="sop")
    db.add(doc)
    db.flush()
    version = None
    for number in range(1, versions + 1):
        version = DocumentVersion(document_id=doc.id, version_number=number,
                                  file_path=str(file_path or f"x{number}"), file_hash=f"h{doc.id}{number}")
        db.add(version)
        db.flush()
    if version is not None and review:
        content = ExtractedContent(document_version_id=version.id, extraction_method="utf-8", content="isi",
                                   extraction_status=extraction, review_status=review)
        db.add(content)
        db.flush()
        if indexed:
            db.add(Chunk(extracted_content_id=content.id, document_version_id=version.id,
                         chunk_index=0, content="isi", locator="x"))
    db.commit()
    return doc, version


def test_display_name_strips_hash_prefix():
    assert display_name("storage/sources/3/0123456789ab_Timeline FKD.xlsx") == "Timeline FKD.xlsx"
    assert display_name(r"C:\data\Pre-Proposal.pdf") == "Pre-Proposal.pdf"


def test_list_files_reports_status_size_and_versions(client, db_session, tmp_path):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.commit()
    stored = tmp_path / "0123456789ab_Struktur.docx"
    stored.write_bytes(b"x" * 1234)

    add_doc(db_session, org, "A siap", stored, review="approved", indexed=True, versions=2)
    add_doc(db_session, org, "B review", review="needs_review")
    add_doc(db_session, org, "C belum indeks", review="approved")
    add_doc(db_session, org, "D ditolak", review="rejected")
    add_doc(db_session, org, "E tanpa berkas", versions=0)
    add_doc(db_session, org, "F gagal")

    body = client.get("/library/", params={"organization_id": org.id}).json()

    status = {row["title"]: row["status"] for row in body}
    assert status == {
        "A siap": "ready", "B review": "needs_review", "C belum indeks": "not_indexed",
        "D ditolak": "rejected", "E tanpa berkas": "no_file", "F gagal": "failed",
    }
    first = body[0]
    assert first["version_count"] == 2
    assert first["latest_version"]["file_name"] == "Struktur.docx"
    assert first["latest_version"]["extension"] == "docx"
    assert first["latest_version"]["size_bytes"] == 1234
    assert body[4]["latest_version"] is None


def test_other_organizations_are_not_listed(client, db_session):
    a, b = Organization(name="A"), Organization(name="B")
    db_session.add_all([a, b])
    db_session.commit()
    add_doc(db_session, b, "Milik B")

    assert client.get("/library/", params={"organization_id": a.id}).json() == []


def test_download_returns_original_file(client, db_session, tmp_path):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.commit()
    stored = tmp_path / "0123456789ab_Catatan.txt"
    stored.write_text("halo", encoding="utf-8")
    doc, _ = add_doc(db_session, org, "Catatan", stored)

    response = client.get(f"/library/{doc.id}/file", params={"download": True})

    assert response.status_code == 200
    assert response.content == b"halo"
    assert "Catatan.txt" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].startswith("attachment")


def test_download_missing_file_is_404(client, db_session):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.commit()
    doc, _ = add_doc(db_session, org, "Hilang", "tidak/ada.pdf")

    assert client.get(f"/library/{doc.id}/file").status_code == 404
    assert client.get("/library/999/file").status_code == 404


def test_frontend_assets_must_revalidate(client):
    assert client.get("/app.js").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/health").headers


def test_versions_are_listed_newest_first(client, db_session):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.commit()
    add_doc(db_session, org, "Timeline", "0123456789ab_Timeline.xlsx", versions=3)

    row = client.get("/library/", params={"organization_id": org.id}).json()[0]

    assert [v["version_number"] for v in row["versions"]] == [3, 2, 1]
    assert row["versions"][0]["id"] == row["latest_version"]["id"]


def test_download_specific_old_version(client, db_session, tmp_path):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.commit()
    doc = Document(organization_id=org.id, title="T", document_type="timeline")
    db_session.add(doc)
    db_session.flush()
    files = []
    for n in (1, 2):
        f = tmp_path / f"0123456789ab_Timeline_v{n}.txt"
        f.write_text(f"versi {n}", encoding="utf-8")
        v = DocumentVersion(document_id=doc.id, version_number=n, file_path=str(f), file_hash=f"h{n}")
        db_session.add(v)
        db_session.flush()
        files.append(v)
    db_session.commit()

    old = client.get(f"/library/{doc.id}/file", params={"version_id": files[0].id})
    latest = client.get(f"/library/{doc.id}/file")

    assert old.content == b"versi 1"
    assert latest.content == b"versi 2"


def test_preview_endpoint_returns_html_and_links(client, db_session, tmp_path):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.commit()
    stored = tmp_path / "0123456789ab_Catatan.txt"
    stored.write_text("isi catatan", encoding="utf-8")
    doc, version = add_doc(db_session, org, "Catatan", stored)

    body = client.get(f"/library/{doc.id}/preview").json()

    assert body["kind"] == "html" and "isi catatan" in body["html"]
    assert body["file_name"] == "Catatan.txt"
    assert body["download_url"] == f"/library/{doc.id}/file?download=true"

    pinned = client.get(f"/library/{doc.id}/preview", params={"version_id": version.id}).json()
    assert pinned["file_url"] == f"/library/{doc.id}/file?version_id={version.id}"
    assert client.get("/library/999/preview").status_code == 404
