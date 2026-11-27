from unittest.mock import MagicMock, call, patch
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import BusinessRuleError
from app.services.embedding_service import EmbeddingService

from app.core.config import settings

def create_mock_client(embedding_values=None):
    client = MagicMock()

    if embedding_values is None:
        embedding_values = [0.1, 0.2, 0.3]

    response = SimpleNamespace(
        embeddings=[
            SimpleNamespace(values=embedding_values)
        ]
    )

    client.models.embed_content.return_value = response

    return client


def test_embed_text_returns_float_vector():
    client = create_mock_client(
        embedding_values=[0.1, 0.2, 0.3]
    )
    service = EmbeddingService(client=client)

    result = service.embed_text("Test document")

    assert result == [0.1, 0.2, 0.3]
    assert all(isinstance(value, float) for value in result)


def test_embed_text_calls_gemini_with_configured_model():
    client = create_mock_client()
    service = EmbeddingService(client=client)

    service.embed_text("Test document")

    client.models.embed_content.assert_called_once_with(
        model=service.model,
        contents="Test document",
    )


def test_embed_text_strips_whitespace():
    client = create_mock_client()
    service = EmbeddingService(client=client)

    service.embed_text("  Test document  ")

    client.models.embed_content.assert_called_once_with(
        model=service.model,
        contents="Test document",
    )


def test_embed_text_rejects_empty_input():
    service = EmbeddingService(
        client=create_mock_client()
    )

    with pytest.raises(BusinessRuleError):
        service.embed_text("   ")


def test_embed_text_rejects_non_string_input():
    service = EmbeddingService(
        client=create_mock_client()
    )

    with pytest.raises(BusinessRuleError):
        service.embed_text(None)


def test_embed_text_rejects_empty_embedding_response():
    client = MagicMock()
    client.models.embed_content.return_value = (
        SimpleNamespace(embeddings=[])
    )

    service = EmbeddingService(client=client)

    with pytest.raises(BusinessRuleError):
        service.embed_text("Test document")


def test_embed_text_rejects_empty_vector():
    client = MagicMock()
    client.models.embed_content.return_value = (
        SimpleNamespace(
            embeddings=[
                SimpleNamespace(values=[])
            ]
        )
    )

    service = EmbeddingService(client=client)

    with pytest.raises(BusinessRuleError):
        service.embed_text("Test document")


def test_embed_text_wraps_provider_error():
    client = MagicMock()
    client.models.embed_content.side_effect = (
        RuntimeError("API connection failed")
    )

    service = EmbeddingService(client=client)

    with pytest.raises(
        BusinessRuleError,
        match="Embedding generation failed.",
    ):
        service.embed_text("Test document")


def test_embed_texts_returns_vectors_in_input_order():
    client = MagicMock()
    client.models.embed_content.return_value = (
        SimpleNamespace(
            embeddings=[
                SimpleNamespace(values=[0.1, 0.2, 0.3]),
                SimpleNamespace(values=[0.4, 0.5, 0.6]),
            ]
        )
    )

    service = EmbeddingService(client=client)

    result = service.embed_texts(
        ["First chunk", "Second chunk"]
    )

    assert result == [
        [0.1, 0.2, 0.3],
        [0.4, 0.5, 0.6],
    ]

    client.models.embed_content.assert_called_once_with(
        model=service.model,
        contents=["First chunk", "Second chunk"],
    )


def test_embed_texts_rejects_empty_input():
    service = EmbeddingService(
        client=create_mock_client()
    )

    with pytest.raises(BusinessRuleError):
        service.embed_texts([])


def test_embed_texts_rejects_mismatched_response_count():
    client = MagicMock()
    client.models.embed_content.return_value = (
        SimpleNamespace(
            embeddings=[
                SimpleNamespace(values=[0.1, 0.2, 0.3])
            ]
        )
    )

    service = EmbeddingService(client=client)

    with pytest.raises(
        BusinessRuleError,
        match="unexpected number of embeddings",
    ):
        service.embed_texts(
            ["First chunk", "Second chunk"]
        )


def test_embed_text_retries_on_429():
    client = create_mock_client()
    client.models.embed_content.side_effect = [
        RuntimeError("429 RESOURCE_EXHAUSTED"),
        client.models.embed_content.return_value,
    ]

    service = EmbeddingService(client=client)

    with patch(
        "app.services.embedding_service.time.sleep"
    ) as mocked_sleep:
        result = service.embed_text("Test document")

    assert result == [0.1, 0.2, 0.3]
    assert client.models.embed_content.call_count == 2
    mocked_sleep.assert_called_once()


def test_embed_text_does_not_retry_non_429_error():
    client = MagicMock()
    client.models.embed_content.side_effect = (
        RuntimeError("API connection failed")
    )

    service = EmbeddingService(client=client)

    with patch(
        "app.services.embedding_service.time.sleep"
    ) as mocked_sleep:
        with pytest.raises(
            BusinessRuleError,
            match="Embedding generation failed.",
        ):
            service.embed_text("Test document")

    assert client.models.embed_content.call_count == 1
    mocked_sleep.assert_not_called()


def test_embed_text_stops_after_max_retry_attempts():
    client = MagicMock()
    client.models.embed_content.side_effect = (
        RuntimeError("429 RESOURCE_EXHAUSTED")
    )

    service = EmbeddingService(client=client)

    with patch(
        "app.services.embedding_service.time.sleep"
    ):
        with pytest.raises(BusinessRuleError):
            service.embed_text("Test document")

    assert (
        client.models.embed_content.call_count
        == settings.embedding_retry_max_attempts
    )



def test_rate_limiter_waits_when_token_budget_is_exceeded():
    service = EmbeddingService(
        client=create_mock_client()
    )

    service.token_budget = 10
    service.request_history.append(
        (100.0, 10)
    )

    with patch(
        "app.services.embedding_service.time.monotonic",
        side_effect=[100.0, 160.0],
    ):
        with patch(
            "app.services.embedding_service.time.sleep"
        ) as mocked_sleep:
            service._wait_for_token_budget(["abc"])

    mocked_sleep.assert_called_once()
    assert len(service.request_history) == 1
