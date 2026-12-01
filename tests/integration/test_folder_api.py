import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.organization import Organization
from app.repositories.source_repository import SourceRepository


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def orgs(db_session):
    a, b = Organization(name="Org A"), Organization(name="Org B")
    db_session.add_all([a, b])
    db_session.commit()
    return a, b


def make_doc(db, org, title, folder_id=None):
    doc = Document(organization_id=org.id, title=title, document_type="sop", folder_id=folder_id)
    db.add(doc)
    db.flush()
    version = DocumentVersion(document_id=doc.id, version_number=1, file_path="x", file_hash=f"h{doc.id}")
    db.add(version)
    db.commit()
    return doc, version


def test_create_list_rename_and_delete_folder(client, db_session, orgs):
    org, _ = orgs
    created = client.post("/folders/", json={"organization_id": org.id, "name": "  Acara   FKD "})
    assert created.status_code == 201, created.text
    folder = created.json()
    assert folder["name"] == "Acara FKD"

    doc, _ = make_doc(db_session, org, "Rundown", folder_id=folder["id"])
    make_doc(db_session, org, "Tanpa folder")

    listed = client.get(f"/folders/?organization_id={org.id}").json()
    assert [(f["name"], f["document_count"]) for f in listed] == [("Acara FKD", 1)]

    renamed = client.put(f"/folders/{folder['id']}", json={"name": "Keuangan"})
    assert renamed.json()["name"] == "Keuangan"

    deleted = client.delete(f"/folders/{folder['id']}")
    assert deleted.json() == {"moved_documents": 1}
    db_session.refresh(doc)
    assert doc.folder_id is None
    assert client.get(f"/folders/?organization_id={org.id}").json() == []


def test_folder_names_are_unique_per_organization(client, orgs):
    a, b = orgs
    assert client.post("/folders/", json={"organization_id": a.id, "name": "Keuangan"}).status_code == 201
    duplicate = client.post("/folders/", json={"organization_id": a.id, "name": "keuangan"})
    assert duplicate.status_code == 400
    assert "sudah ada" in duplicate.json()["detail"]
    # Organisasi lain boleh memakai nama yang sama.
    assert client.post("/folders/", json={"organization_id": b.id, "name": "Keuangan"}).status_code == 201


def test_move_document_between_folders(client, db_session, orgs):
    a, b = orgs
    folder = client.post("/folders/", json={"organization_id": a.id, "name": "Acara"}).json()
    other = client.post("/folders/", json={"organization_id": b.id, "name": "Lain"}).json()
    doc, _ = make_doc(db_session, a, "Rundown")

    moved = client.put(f"/documents/{doc.id}/folder", json={"folder_id": folder["id"]})
    assert moved.status_code == 200
    assert moved.json()["folder_id"] == folder["id"]

    # Folder organisasi lain ditolak.
    assert client.put(f"/documents/{doc.id}/folder", json={"folder_id": other["id"]}).status_code == 400

    out = client.put(f"/documents/{doc.id}/folder", json={"folder_id": None})
    assert out.json()["folder_id"] is None
    assert client.put("/documents/999/folder", json={"folder_id": None}).status_code == 404


def test_new_document_can_be_created_in_a_folder(client, orgs):
    a, b = orgs
    folder = client.post("/folders/", json={"organization_id": a.id, "name": "Acara"}).json()
    created = client.post("/documents/", json={
        "organization_id": a.id, "title": "Rundown", "document_type": "sop", "folder_id": folder["id"],
    })
    assert created.status_code == 201, created.text
    assert created.json()["folder_id"] == folder["id"]

    wrong = client.post("/documents/", json={
        "organization_id": b.id, "title": "X", "document_type": "sop", "folder_id": folder["id"],
    })
    assert wrong.status_code == 400

    library = client.get(f"/library/?organization_id={a.id}").json()
    assert library[0]["folder_id"] == folder["id"]


def test_source_repository_filters_versions_by_folder(client, db_session, orgs):
    a, _ = orgs
    folder = client.post("/folders/", json={"organization_id": a.id, "name": "Acara"}).json()
    _, inside = make_doc(db_session, a, "Rundown", folder_id=folder["id"])
    make_doc(db_session, a, "Lain")

    repo = SourceRepository(db_session)
    assert repo.get_version_ids(organization_id=a.id, folder_id=folder["id"]) == [inside.id]
    assert repo.find_invalid_context(organization_id=a.id, folder_id=999) == ["folder_id"]


def test_pending_review_titles_lists_unreviewed_documents(db_session, orgs):
    from app.models.extracted_content import ExtractedContent

    a, b = orgs
    for org, title, status in ((a, "Foto", "needs_review"), (a, "Lama", "approved"), (b, "Lain", "needs_review")):
        _, version = make_doc(db_session, org, title)
        db_session.add(ExtractedContent(document_version_id=version.id, extraction_method="x", content="isi",
                                        extraction_status="completed", review_status=status))
    db_session.commit()

    assert SourceRepository(db_session).pending_review_titles(a.id) == (["Foto"], 1)
