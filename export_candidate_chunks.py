import json
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.chunk import Chunk
from app.models.extracted_content import ExtractedContent
from app.models.document_version import DocumentVersion
from app.models.document import Document


ORG_ID = 2
EXTRACTED_CONTENT_ID = 3
EXPECTED_CHUNKS = 103

OUTPUT_PATH = Path("evaluation/candidate_chunks.jsonl")


def main():
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    statement = (
        select(
            Chunk.id,
            Chunk.extracted_content_id,
            Chunk.document_version_id,
            Chunk.chunk_index,
            Chunk.content,
            Chunk.locator,
            Chunk.page_number,
            Document.organization_id,
            Document.id.label("document_id"),
            Document.title,
            Document.document_type,
            Document.period_id,
            Document.program_id,
            Document.division_id,
            DocumentVersion.version_number,
            DocumentVersion.file_hash,
            ExtractedContent.extraction_method,
        )
        .join(
            ExtractedContent,
            Chunk.extracted_content_id
            == ExtractedContent.id,
        )
        .join(
            DocumentVersion,
            Chunk.document_version_id
            == DocumentVersion.id,
        )
        .join(
            Document,
            DocumentVersion.document_id
            == Document.id,
        )
        .where(
            Document.organization_id == ORG_ID,
            Chunk.extracted_content_id
            == EXTRACTED_CONTENT_ID,
        )
        .order_by(Chunk.chunk_index)
    )

    with SessionLocal() as db:
        rows = db.execute(statement).all()

    records = []

    for row in rows:
        record = {
            "chunk_id": row.id,
            "extracted_content_id": row.extracted_content_id,
            "document_version_id": row.document_version_id,
            "chunk_index": row.chunk_index,
            "content": row.content,
            "locator": row.locator,
            "page_number": row.page_number,
            "organization_id": row.organization_id,
            "document_id": row.document_id,
            "document_title": row.title,
            "document_type": row.document_type,
            "period_id": row.period_id,
            "program_id": row.program_id,
            "division_id": row.division_id,
            "version_number": row.version_number,
            "file_hash": row.file_hash,
            "extraction_method": row.extraction_method,
        }

        records.append(record)

    if len(records) != EXPECTED_CHUNKS:
        raise RuntimeError(
            f"Expected {EXPECTED_CHUNKS} chunks, "
            f"found {len(records)}. Export aborted."
        )

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
    ) as file:
        for record in records:
            file.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                )
                + "\n"
            )

    print("Candidate chunk export completed.")
    print(f"Records: {len(records)}")
    print(f"Output: {OUTPUT_PATH}")
    print(f"Organization ID: {ORG_ID}")
    print(
        f"Extracted content ID: "
        f"{EXTRACTED_CONTENT_ID}"
    )


if __name__ == "__main__":
    main()