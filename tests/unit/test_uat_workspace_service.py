import pytest
from qdrant_client import QdrantClient

from app.core.exceptions import BusinessRuleError
from app.models.chunk import Chunk
from app.models.division import Division
from app.models.document import Document
from app.models.folder import Folder
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent, ReviewStatus
from app.models.organization import Organization
from app.models.period import Period
from app.models.program import Program
from app.services.qdrant_service import QdrantService
from app.services.uat_workspace_service import UatWorkspaceService

TEMPLATE = "Korpus FKD (uji)"


@pytest.fixture
def qdrant():
    return QdrantService(client=QdrantClient(":memory:"))


@pytest.fixture
def template(db_session, qdrant):
    org = Organization(name=TEMPLATE)
    db_session.add(org)
    db_session.flush()
    period = Period(organization_id=org.id, name="2027")
    db_session.add(period)
    db_session.flush()
    division = Division(organization_id=org.id, period_id=period.id, name="BPH Inti")
    db_session.add(division)
    db_session.flush()
    program = Program(
        organization_id=org.id, period_id=period.id, division_id=division.id,
        name="FKD 2027", status="planned",
    )
    db_session.add(program)
    db_session.flush()
    folder = Folder(organization_id=org.id, name="Kepanitiaan")
    db_session.add(folder)
    db_session.flush()
    document = Document(
        organization_id=org.id, period_id=period.id, division_id=division.id,
        program_id=program.id, folder_id=folder.id, title="D01 Struktur", document_type="struktur_panitia",
    )
    db_session.add(document)
    db_session.flush()
    version = DocumentVersion(
        document_id=document.id, version_number=1, file_path="data/d01.docx", file_hash="a" * 64,
        processing_status="ingested",
    )
    db_session.add(version)
    db_session.flush()
    content = ExtractedContent(
        document_version_id=version.id, extraction_method="docx", content="Isi D01",
        extraction_status="completed", review_status=ReviewStatus.APPROVED,
    )
    db_session.add(content)
    db_session.flush()
    vector = [0.1] * qdrant.vector_size
    vector_id = qdrant.upsert_chunk(vector=vector, payload={
        "organization_id": org.id, "extracted_content_id": content.id,
        "document_version_id": version.id, "chunk_index": 0, "content": "Isi D01",
        "locator": "paragraf 1", "page_number": None,
    })
    db_session.add(Chunk(
        extracted_content_id=content.id, document_version_id=version.id, chunk_index=0,
        content="Isi D01", locator="paragraf 1", vector_id=vector_id,
    ))
    db_session.commit()
    return org


def service(db_session, qdrant):
    return UatWorkspaceService(db_session, qdrant_service=qdrant, template_name=TEMPLATE)


def test_creates_isolated_copy_with_vectors(db_session, qdrant, template):
    result = service(db_session, qdrant).ensure("P01")

    assert result["created"] is True
    org_id = result["organization_id"]
    assert org_id != template.id
    assert db_session.get(Organization, org_id).name == f"{TEMPLATE} - P01"

    doc = db_session.query(Document).filter(Document.organization_id == org_id).one()
    assert doc.title == "D01 Struktur"
    assert db_session.get(Program, doc.program_id).organization_id == org_id
    folder = db_session.get(Folder, doc.folder_id)
    assert (folder.name, folder.organization_id) == ("Kepanitiaan", org_id)
    version = db_session.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).one()
    content = db_session.query(ExtractedContent).filter(
        ExtractedContent.document_version_id == version.id
    ).one()
    assert content.review_status == ReviewStatus.APPROVED
    chunk = db_session.query(Chunk).filter(Chunk.extracted_content_id == content.id).one()

    hits = qdrant.search(query_vector=[0.1] * qdrant.vector_size, limit=5, organization_id=org_id)
    assert [str(h.id) for h in hits] == [chunk.vector_id]
    assert hits[0].payload["document_version_id"] == version.id
    assert hits[0].payload["extracted_content_id"] == content.id

    template_hits = qdrant.search(
        query_vector=[0.1] * qdrant.vector_size, limit=5, organization_id=template.id
    )
    assert len(template_hits) == 1


def test_reuses_existing_workspace(db_session, qdrant, template):
    first = service(db_session, qdrant).ensure("P01")
    second = service(db_session, qdrant).ensure("P01")
    other = service(db_session, qdrant).ensure("P02")

    assert second == {"organization_id": first["organization_id"], "created": False}
    assert other["organization_id"] not in (first["organization_id"], template.id)
    assert db_session.query(Organization).count() == 3


def test_missing_template_is_reported(db_session, qdrant):
    with pytest.raises(BusinessRuleError):
        service(db_session, qdrant).ensure("P01")
