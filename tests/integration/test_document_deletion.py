import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.routes.documents import get_document_deletion_service
from app.core.database import get_db
from app.main import app
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.extraction_review import ExtractionReview
from app.models.follow_up_question import FollowUpQuestion
from app.models.knowledge_answer import KnowledgeAnswer
from app.models.knowledge_interview import KnowledgeInterview
from app.models.organization import Organization
from app.services.document_deletion_service import DocumentDeletionService


class FakeQdrant:
    def __init__(self, fail=False):
        self.deleted = []
        self.fail = fail

    def delete_vectors(self, ids):
        if self.fail:
            raise RuntimeError("qdrant down")
        self.deleted.extend(ids)


def build(db, storage, title, shared_file=None):
    org = db.scalar(select(Organization)) or Organization(name="Org")
    db.add(org)
    db.flush()
    doc = Document(organization_id=org.id, title=title, document_type="sop")
    db.add(doc)
    db.flush()
    path = shared_file or storage / f"{title}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF")
    version = DocumentVersion(document_id=doc.id, version_number=1, file_path=str(path), file_hash=f"h-{title}")
    db.add(version)
    db.flush()
    content = ExtractedContent(document_version_id=version.id, extraction_method="x", content="isi",
                               extraction_status="completed", review_status="approved")
    db.add(content)
    db.flush()
    db.add(Chunk(extracted_content_id=content.id, document_version_id=version.id, chunk_index=0,
                 content="isi", locator="l", vector_id=f"vec-{title}"))
    db.add(ExtractionReview(extracted_content_id=content.id, action="approve", reviewer="P01"))
    interview = KnowledgeInterview(document_version_id=version.id)
    db.add(interview)
    db.flush()
    question = FollowUpQuestion(knowledge_interview_id=interview.id, question_text="Kenapa?", question_order=1)
    db.add(question)
    db.flush()
    db.add(KnowledgeAnswer(follow_up_question_id=question.id, answer_text="Karena."))
    db.commit()
    return doc, path


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


@pytest.fixture
def storage(tmp_path):
    return tmp_path / "sources"


def test_delete_removes_everything_of_one_document(db_session, storage):
    keep, keep_file = build(db_session, storage, "Simpan")
    gone, gone_file = build(db_session, storage, "Hapus")
    qdrant = FakeQdrant()

    result = DocumentDeletionService(db_session, qdrant, str(storage)).delete(gone.id)

    assert result["title"] == "Hapus" and result["files_removed"] == 1
    assert qdrant.deleted == ["vec-Hapus"]
    assert not gone_file.exists() and keep_file.exists()
    assert db_session.get(Document, gone.id) is None
    for model in (DocumentVersion, ExtractedContent, Chunk, ExtractionReview,
                  KnowledgeInterview, FollowUpQuestion, KnowledgeAnswer):
        assert count(db_session, model) == 1, model.__name__


def test_shared_file_of_a_workspace_copy_is_kept(db_session, storage):
    _, shared = build(db_session, storage, "Template")
    copy, _ = build(db_session, storage, "Salinan", shared_file=shared)

    result = DocumentDeletionService(db_session, FakeQdrant(), str(storage)).delete(copy.id)

    assert result["files_removed"] == 0
    assert shared.exists()


def test_nothing_changes_when_the_index_cannot_be_updated(db_session, storage):
    doc, path = build(db_session, storage, "Hapus")
    with pytest.raises(Exception, match="indeks pencarian"):
        DocumentDeletionService(db_session, FakeQdrant(fail=True), str(storage)).delete(doc.id)
    assert db_session.get(Document, doc.id) is not None
    assert path.exists()


def test_delete_route(db_session, storage):
    doc, _ = build(db_session, storage, "Hapus")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_document_deletion_service] = lambda: DocumentDeletionService(
        db_session, FakeQdrant(), str(storage))
    try:
        client = TestClient(app)
        assert client.delete(f"/documents/{doc.id}").status_code == 204
        assert client.delete(f"/documents/{doc.id}").status_code == 404
    finally:
        app.dependency_overrides.clear()
