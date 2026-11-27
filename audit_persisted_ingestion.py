from collections import Counter
from sqlalchemy import select
from app.core.database import SessionLocal
from app.models.chunk import Chunk
from app.services.qdrant_service import QdrantService
from qdrant_client.models import Filter, FieldCondition, MatchValue

EXTRACTED_CONTENT_ID = 3
DOCUMENT_VERSION_ID = 2
DOCUMENT_ID = 2
ORGANIZATION_ID = 2

db = SessionLocal()
qdrant = QdrantService()

try:
    # 1. Read persisted chunks from DB
    chunks = db.scalars(
        select(Chunk)
        .where(
            Chunk.extracted_content_id == EXTRACTED_CONTENT_ID
        )
        .order_by(Chunk.chunk_index)
    ).all()

    db_vector_ids = [
        chunk.vector_id for chunk in chunks if chunk.vector_id
    ]

    db_id_counts = Counter(db_vector_ids)

    # 2. Read matching vectors from Qdrant using payload filters
    qfilter = Filter(
        must=[
            FieldCondition(
                key="organization_id",
                match=MatchValue(value=ORGANIZATION_ID),
            ),
            FieldCondition(
                key="extracted_content_id",
                match=MatchValue(value=EXTRACTED_CONTENT_ID),
            ),
            FieldCondition(
                key="document_version_id",
                match=MatchValue(value=DOCUMENT_VERSION_ID),
            ),
        ]
    )

    points, next_page = qdrant.client.scroll(
        collection_name=qdrant.collection_name,
        scroll_filter=qfilter,
        limit=1000,
        with_payload=True,
        with_vectors=False,
    )

    qdrant_ids = [str(point.id) for point in points]
    qdrant_id_set = set(qdrant_ids)
    db_id_set = set(db_vector_ids)

    missing_in_qdrant = db_id_set - qdrant_id_set
    extra_in_qdrant = qdrant_id_set - db_id_set

    # 3. Metadata consistency checks
    metadata_mismatches = []

    for point in points:
        payload = point.payload or {}

        if payload.get("organization_id") != ORGANIZATION_ID:
            metadata_mismatches.append(
                (str(point.id), "organization_id")
            )

        if payload.get("extracted_content_id") != EXTRACTED_CONTENT_ID:
            metadata_mismatches.append(
                (str(point.id), "extracted_content_id")
            )

        if payload.get("document_version_id") != DOCUMENT_VERSION_ID:
            metadata_mismatches.append(
                (str(point.id), "document_version_id")
            )

    # 4. Report
    print("\n========== DB AUDIT ==========")
    print("Extracted content ID:", EXTRACTED_CONTENT_ID)
    print("DB chunks:", len(chunks))
    print("Chunks with vector_id:", len(db_vector_ids))
    print("Unique DB vector IDs:", len(db_id_set))
    print("Duplicate DB vector IDs:", sum(
        count > 1 for count in db_id_counts.values()
    ))

    print("\n========== QDRANT AUDIT ==========")
    print("Filtered Qdrant points:", len(points))
    print("Unique Qdrant IDs:", len(qdrant_id_set))
    print("More pages available:", next_page is not None)

    print("\n========== CONSISTENCY ==========")
    print("DB vector IDs missing in Qdrant:", len(missing_in_qdrant))
    print("Extra Qdrant vectors:", len(extra_in_qdrant))
    print("Metadata mismatches:", len(metadata_mismatches))

    if missing_in_qdrant:
        print("Missing IDs sample:", list(missing_in_qdrant)[:10])

    if extra_in_qdrant:
        print("Extra IDs sample:", list(extra_in_qdrant)[:10])

    if metadata_mismatches:
        print("Mismatch sample:", metadata_mismatches[:10])

    # 5. Sample stored chunks
    print("\n========== CHUNK SAMPLES ==========")

    if chunks:
        sample_indices = sorted(
            set([0, len(chunks) // 2, len(chunks) - 1])
        )

        for index in sample_indices:
            chunk = chunks[index]
            print(
                f"\nChunk index={chunk.chunk_index}, "
                f"DB ID={chunk.id}, "
                f"length={len(chunk.content)}, "
                f"vector_id={chunk.vector_id}"
            )
            print(chunk.content[:500])

    # 6. Basic pass/fail
    audit_pass = (
        len(chunks) == 103
        and len(db_vector_ids) == 103
        and len(db_id_set) == 103
        and len(points) == 103
        and len(qdrant_id_set) == 103
        and len(missing_in_qdrant) == 0
        and len(extra_in_qdrant) == 0
        and len(metadata_mismatches) == 0
        and sum(count > 1 for count in db_id_counts.values()) == 0
    )

    print("\n========== FINAL RESULT ==========")
    print("AUDIT PASS" if audit_pass else "AUDIT NEEDS INVESTIGATION")

finally:
    db.close()
    qdrant.close()