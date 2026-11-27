
import pytest
from sqlalchemy.exc import IntegrityError

from app.models.organization import Organization
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.chunk import Chunk
from app.repositories.chunk_repository import ChunkRepository


def create_extracted_content(db_session):
    organization = Organization(name="Test Organization")
    db_session.add(organization)
    db_session.flush()

    document = Document(
        organization_id=organization.id,
        title="Test Document",
        document_type="proposal",
    )
    db_session.add(document)
    db_session.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        file_path="test.pdf",
        file_hash="test-hash",
        processing_status="processed",
    )
    db_session.add(version)
    db_session.flush()

    extracted_content = ExtractedContent(
        document_version_id=version.id,
        extraction_method="pypdf",
        content="Test extracted content",
        extraction_status="completed",
    )
    db_session.add(extracted_content)
    db_session.commit()
    db_session.refresh(extracted_content)

    return extracted_content


def create_chunk(extracted_content_id, index, content):
    return Chunk(
        extracted_content_id=extracted_content_id,
        document_version_id=1,
        chunk_index=index,
        content=content,
        locator=f"chunk:{index}",
        vector_id=None,
    )


def test_replace_by_extracted_content_replaces_old_chunks(
    db_session,
):
    extracted = create_extracted_content(db_session)
    repository = ChunkRepository(db_session)

    old_chunks = [
        create_chunk(extracted.id, 0, "Old chunk 0"),
        create_chunk(extracted.id, 1, "Old chunk 1"),
    ]

    repository.replace_by_extracted_content(
        extracted.id,
        old_chunks,
    )

    new_chunks = [
        create_chunk(extracted.id, 0, "New chunk 0"),
        create_chunk(extracted.id, 1, "New chunk 1"),
    ]

    result = repository.replace_by_extracted_content(
        extracted.id,
        new_chunks,
    )

    assert len(result) == 2

    stored = repository.get_by_extracted_content(extracted.id)

    assert len(stored) == 2
    assert stored[0].content == "New chunk 0"
    assert stored[1].content == "New chunk 1"


def test_replace_by_extracted_content_rolls_back_on_duplicate_index(
    db_session,
):
    extracted = create_extracted_content(db_session)
    repository = ChunkRepository(db_session)

    old_chunks = [
        create_chunk(extracted.id, 0, "Original chunk 0"),
        create_chunk(extracted.id, 1, "Original chunk 1"),
    ]

    repository.replace_by_extracted_content(
        extracted.id,
        old_chunks,
    )

    invalid_chunks = [
        create_chunk(extracted.id, 0, "Duplicate chunk A"),
        create_chunk(extracted.id, 0, "Duplicate chunk B"),
    ]

    with pytest.raises(IntegrityError):
        repository.replace_by_extracted_content(
            extracted.id,
            invalid_chunks,
        )

    stored = repository.get_by_extracted_content(extracted.id)

    assert len(stored) == 2
    assert stored[0].content == "Original chunk 0"
    assert stored[1].content == "Original chunk 1"
