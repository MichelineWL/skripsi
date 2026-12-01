from types import SimpleNamespace

from app.services.retrieval_service import RetrievalService


class FakeEmbeddingService:
    def __init__(self, vector=None):
        self.vector = vector or [0.1, 0.2, 0.3]
        self.calls = []

    def embed_text(self, text):
        self.calls.append(text)
        return self.vector


class FakeQdrantService:
    def __init__(self, points=None):
        self.points = points or []
        self.calls = []

    def search(
        self,
        query_vector,
        limit,
        organization_id,
        document_version_ids=None,
    ):
        call = {
            "query_vector": query_vector,
            "limit": limit,
            "organization_id": organization_id,
        }

        if document_version_ids is not None:
            call["document_version_ids"] = document_version_ids

        self.calls.append(call)

        return self.points


def create_fake_point(
    score=0.75,
    payload=None,
):
    if payload is None:
        payload = {
            "content": "Relevant test content",
            "extracted_content_id": 10,
            "document_version_id": 20,
            "chunk_index": 2,
            "locator": "page:3",
            "page_number": 3,
        }

    return SimpleNamespace(
        score=score,
        payload=payload,
    )


def create_source(organization_id=1, **overrides):
    source = {
        "organization_id": organization_id,
        "document_id": 5,
        "document_title": "SOP Keuangan",
        "document_type": "sop",
        "version_number": 2,
        "is_latest_version": True,
        "period_id": 3,
        "period_name": "2026",
        "division_id": 4,
        "division_name": "Finance",
        "program_id": None,
        "program_name": None,
    }
    source.update(overrides)
    return source


class FakeSourceRepository:
    def __init__(self, sources=None, version_ids=None, invalid=None, unapproved=None):
        self.sources = (
            {20: create_source()} if sources is None else sources
        )
        self.version_ids = [20] if version_ids is None else version_ids
        self.invalid = invalid or []
        self.unapproved = unapproved or set()
        self.calls = []
        self.filter_calls = []

    def find_invalid_context(self, **kwargs):
        return self.invalid

    def get_version_ids(self, **kwargs):
        self.filter_calls.append(kwargs)
        return self.version_ids

    def get_unapproved_content_ids(self, content_ids):
        list(content_ids)
        return set(self.unapproved)

    def get_by_version_ids(self, version_ids):
        version_ids = list(version_ids)
        self.calls.append(version_ids)
        return {
            version_id: self.sources[version_id]
            for version_id in version_ids
            if version_id in self.sources
        }


def create_service(
    points=None,
    sources=None,
    version_ids=None,
    invalid=None,
    unapproved=None,
):
    embedding_service = FakeEmbeddingService()

    qdrant_service = FakeQdrantService(
        points=points,
    )

    source_repository = FakeSourceRepository(
        sources,
        version_ids=version_ids,
        invalid=invalid,
        unapproved=unapproved,
    )

    service = RetrievalService(
        embedding_service=embedding_service,
        qdrant_service=qdrant_service,
        source_repository=source_repository,
    )

    return {
        "service": service,
        "embedding": embedding_service,
        "qdrant": qdrant_service,
        "sources": source_repository,
    }


def test_retrieval_embeds_query():
    dependencies = create_service()
    service = dependencies["service"]

    service.search(
        query="Test retrieval query",
        organization_id=1,
        limit=3,
    )

    assert dependencies["embedding"].calls == [
        "Test retrieval query"
    ]


def test_retrieval_searches_qdrant_with_query_vector_and_organization():
    dependencies = create_service()
    service = dependencies["service"]

    service.search(
        query="Test retrieval query",
        organization_id=7,
        limit=5,
    )

    assert dependencies["qdrant"].calls == [
        {
            "query_vector": [0.1, 0.2, 0.3],
            "limit": 5,
            "organization_id": 7,
        }
    ]


def test_retrieval_maps_point_to_result():
    point = create_fake_point(
        score=0.85,
    )

    dependencies = create_service(
        points=[point],
    )

    result = dependencies["service"].search(
        query="Test retrieval query",
        organization_id=1,
        limit=3,
    )

    assert result["query"] == "Test retrieval query"
    assert result["result_count"] == 1

    retrieved = result["results"][0]

    assert retrieved["score"] == 0.85
    assert retrieved["content"] == "Relevant test content"
    assert retrieved["extracted_content_id"] == 10
    assert retrieved["document_version_id"] == 20
    assert retrieved["chunk_index"] == 2
    assert retrieved["locator"] == "page:3"
    assert retrieved["page_number"] == 3


def test_retrieval_returns_empty_results_when_no_points():
    dependencies = create_service(
        points=[],
    )

    result = dependencies["service"].search(
        query="No matching content",
        organization_id=1,
        limit=3,
    )

    assert result["query"] == "No matching content"
    assert result["result_count"] == 0
    assert result["excluded_count"] == 0
    assert result["results"] == []


def test_retrieval_attaches_source_metadata_without_organization():
    dependencies = create_service(points=[create_fake_point()])

    result = dependencies["service"].search(
        query="q",
        organization_id=1,
    )

    source = result["results"][0]["source"]

    assert source["document_title"] == "SOP Keuangan"
    assert source["version_number"] == 2
    assert source["is_latest_version"] is True
    assert source["period_name"] == "2026"
    assert source["division_name"] == "Finance"
    assert "organization_id" not in source
    assert dependencies["sources"].calls == [[20]]


def test_retrieval_excludes_result_without_traceable_source():
    orphan = create_fake_point(
        payload={
            "content": "Vektor basi",
            "document_version_id": 99,
        },
    )

    dependencies = create_service(
        points=[orphan, create_fake_point()],
    )

    result = dependencies["service"].search(
        query="q",
        organization_id=1,
    )

    assert result["result_count"] == 1
    assert result["excluded_count"] == 1
    assert result["results"][0]["document_version_id"] == 20


def test_retrieval_excludes_source_from_other_organization():
    dependencies = create_service(
        points=[create_fake_point()],
        sources={20: create_source(organization_id=2)},
    )

    result = dependencies["service"].search(
        query="q",
        organization_id=1,
    )

    assert result["result_count"] == 0
    assert result["excluded_count"] == 1
    assert result["results"] == []


def test_retrieval_preserves_qdrant_ranking_order():
    first = create_fake_point(
        score=0.9,
        payload={"content": "A", "document_version_id": 21},
    )
    second = create_fake_point(
        score=0.8,
        payload={"content": "B", "document_version_id": 20},
    )

    dependencies = create_service(
        points=[first, second],
        sources={20: create_source(), 21: create_source()},
    )

    result = dependencies["service"].search(
        query="q",
        organization_id=1,
    )

    assert [r["content"] for r in result["results"]] == ["A", "B"]


def test_retrieval_without_filters_does_not_prefilter():
    dependencies = create_service(points=[create_fake_point()])

    result = dependencies["service"].search(query="q", organization_id=1)

    assert "document_version_ids" not in dependencies["qdrant"].calls[0]
    assert dependencies["sources"].filter_calls == []
    assert result["filters"] == {
        "period_id": None,
        "division_id": None,
        "program_id": None,
        "latest_versions_only": False,
    }


def test_retrieval_context_filter_prefilters_qdrant_by_versions():
    dependencies = create_service(
        points=[create_fake_point()],
        version_ids=[20, 21],
    )

    result = dependencies["service"].search(
        query="q",
        organization_id=1,
        period_id=3,
        division_id=4,
        latest_versions_only=True,
    )

    assert dependencies["sources"].filter_calls == [
        {
            "organization_id": 1,
            "period_id": 3,
            "division_id": 4,
            "program_id": None,
            "latest_versions_only": True,
            "folder_id": None,
        }
    ]
    assert dependencies["qdrant"].calls[0][
        "document_version_ids"
    ] == [20, 21]
    assert result["filters"]["period_id"] == 3
    assert result["result_count"] == 1


def test_retrieval_filter_without_matching_versions_skips_embedding():
    dependencies = create_service(
        points=[create_fake_point()],
        version_ids=[],
    )

    result = dependencies["service"].search(
        query="q",
        organization_id=1,
        program_id=9,
    )

    assert result["result_count"] == 0
    assert result["results"] == []
    assert dependencies["embedding"].calls == []
    assert dependencies["qdrant"].calls == []


def test_retrieval_rejects_context_from_other_organization():
    import pytest

    from app.core.exceptions import BusinessRuleError

    dependencies = create_service(invalid=["period_id"])

    with pytest.raises(BusinessRuleError, match="period_id"):
        dependencies["service"].search(
            query="q",
            organization_id=1,
            period_id=99,
        )

    assert dependencies["embedding"].calls == []


def test_retrieval_requires_db_or_source_repository():
    import pytest

    with pytest.raises(ValueError):
        RetrievalService(
            embedding_service=FakeEmbeddingService(),
            qdrant_service=FakeQdrantService(),
        )

def test_retrieval_excludes_content_no_longer_approved():
    dependencies = create_service(
        points=[create_fake_point()],
        unapproved={10},
    )

    result = dependencies["service"].search(query="q", organization_id=1)

    assert result["result_count"] == 0
    assert result["excluded_count"] == 1
