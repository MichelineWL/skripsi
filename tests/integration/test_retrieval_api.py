import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.dependencies import get_retrieval_service


class FakeRetrievalService:
    def __init__(self):
        self.calls = []
        self.filter_calls = []
        self.error = None

    def search(
        self,
        query,
        organization_id,
        limit=3,
        **filters,
    ):
        if self.error is not None:
            raise self.error

        self.calls.append(
            {
                "query": query,
                "organization_id": organization_id,
                "limit": limit,
            }
        )
        self.filter_calls.append(filters)

        return {
            "query": query,
            "result_count": 1,
            "results": [
                {
                    "score": 0.85,
                    "content": "Relevant test content",
                    "extracted_content_id": 10,
                    "document_version_id": 20,
                    "chunk_index": 2,
                    "locator": "page:3",
                    "page_number": 3,
                    "source": {
                        "document_id": 5,
                        "document_title": "SOP Keuangan",
                        "document_type": "sop",
                        "version_number": 2,
                        "is_latest_version": True,
                        "period_id": 3,
                        "period_name": "2026",
                        "division_id": None,
                        "division_name": None,
                        "program_id": None,
                        "program_name": None,
                    },
                }
            ],
        }


@pytest.fixture
def retrieval_api_service():
    return FakeRetrievalService()


@pytest.fixture
def retrieval_client(
    retrieval_api_service,
):
    app.dependency_overrides[
        get_retrieval_service
    ] = lambda: retrieval_api_service

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()


def test_retrieval_search_success(
    retrieval_client,
    retrieval_api_service,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "Test retrieval query",
            "organization_id": 7,
            "limit": 3,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["query"] == "Test retrieval query"
    assert data["result_count"] == 1

    result = data["results"][0]

    assert result["score"] == 0.85
    assert result["content"] == "Relevant test content"
    assert result["extracted_content_id"] == 10
    assert result["document_version_id"] == 20
    assert result["chunk_index"] == 2
    assert result["locator"] == "page:3"
    assert result["page_number"] == 3
    assert data["excluded_count"] == 0
    assert result["source"]["document_title"] == "SOP Keuangan"
    assert result["source"]["version_number"] == 2
    assert result["source"]["is_latest_version"] is True
    assert result["source"]["division_name"] is None

    assert retrieval_api_service.calls == [
        {
            "query": "Test retrieval query",
            "organization_id": 7,
            "limit": 3,
        }
    ]


def test_retrieval_search_uses_default_limit(
    retrieval_client,
    retrieval_api_service,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "Test retrieval query",
            "organization_id": 7,
        },
    )

    assert response.status_code == 200

    assert retrieval_api_service.calls == [
        {
            "query": "Test retrieval query",
            "organization_id": 7,
            "limit": 3,
        }
    ]


def test_retrieval_search_rejects_empty_query(
    retrieval_client,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "",
            "organization_id": 7,
            "limit": 3,
        },
    )

    assert response.status_code == 422


def test_retrieval_search_rejects_missing_organization_id(
    retrieval_client,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "Test retrieval query",
            "limit": 3,
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "organization_id",
    [0, -1],
)
def test_retrieval_search_rejects_invalid_organization_id(
    retrieval_client,
    organization_id,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "Test retrieval query",
            "organization_id": organization_id,
            "limit": 3,
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "limit",
    [0, 11],
)
def test_retrieval_search_rejects_invalid_limit(
    retrieval_client,
    limit,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "Test retrieval query",
            "organization_id": 7,
            "limit": limit,
        },
    )

    assert response.status_code == 422

def test_retrieval_search_passes_context_filters(
    retrieval_client,
    retrieval_api_service,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={
            "query": "Test retrieval query",
            "organization_id": 7,
            "period_id": 2,
            "division_id": 4,
            "latest_versions_only": True,
        },
    )

    assert response.status_code == 200
    assert retrieval_api_service.filter_calls == [
        {
            "period_id": 2,
            "division_id": 4,
            "program_id": None,
            "latest_versions_only": True,
        }
    ]


def test_retrieval_search_filters_default_to_none(
    retrieval_client,
    retrieval_api_service,
):
    retrieval_client.post(
        "/retrieval/search",
        json={"query": "q", "organization_id": 7},
    )

    assert retrieval_api_service.filter_calls == [
        {
            "period_id": None,
            "division_id": None,
            "program_id": None,
            "latest_versions_only": False,
        }
    ]


@pytest.mark.parametrize("field", ["period_id", "division_id", "program_id"])
def test_retrieval_search_rejects_non_positive_context_id(
    retrieval_client,
    field,
):
    response = retrieval_client.post(
        "/retrieval/search",
        json={"query": "q", "organization_id": 7, field: 0},
    )

    assert response.status_code == 422


def test_retrieval_search_invalid_context_returns_400(
    retrieval_client,
    retrieval_api_service,
):
    from app.core.exceptions import BusinessRuleError

    retrieval_api_service.error = BusinessRuleError(
        "Context filter not found in organization: period_id."
    )

    response = retrieval_client.post(
        "/retrieval/search",
        json={"query": "q", "organization_id": 7, "period_id": 99},
    )

    assert response.status_code == 400
    assert "period_id" in response.json()["detail"]
