
import logging
import math
import re
import threading
import time

from collections import deque

from google import genai

from app.core.config import settings
from app.core.exceptions import BusinessRuleError
from app.core.gemini_errors import BILLING_DEPLETED_MESSAGE, is_billing_depleted


logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self, client=None):
        if client is not None:
            self.client = client
        else:
            if not settings.gemini_api_key:
                raise BusinessRuleError(
                    "Gemini API key is not configured."
                )

            self.client = genai.Client(
                api_key=settings.gemini_api_key
            )

        self.model = settings.gemini_embedding_model

        # Rolling window untuk estimasi token per menit.
        self.token_budget = settings.embedding_tokens_per_minute
        self.request_history = deque()
        self.rate_limit_lock = threading.Lock()

    def embed_text(self, text: str) -> list[float]:
        normalized_text = self._validate_text(text)

        response = self._request_with_retry(
            [normalized_text],
            single_text=True,
        )

        return self._extract_vectors(
            response,
            expected_count=1,
        )[0]

    def embed_texts(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        if not isinstance(texts, list) or not texts:
            raise BusinessRuleError(
                "Embedding inputs must be a non-empty list."
            )

        normalized_texts = [
            self._validate_text(text)
            for text in texts
        ]

        response = self._request_with_retry(
            normalized_texts
        )

        return self._extract_vectors(
            response,
            expected_count=len(normalized_texts),
        )

    def _validate_text(self, text: str) -> str:
        if not isinstance(text, str):
            raise BusinessRuleError(
                "Embedding input must be a string."
            )

        normalized = text.strip()

        if not normalized:
            raise BusinessRuleError(
                "Embedding input cannot be empty."
            )

        return normalized

    def _estimate_tokens(self, texts: list[str]) -> int:
        # Estimasi konservatif berbasis karakter.
        # Bukan hitungan token resmi dari Google.
        return sum(
            max(1, math.ceil(len(text) / 3))
            for text in texts
        )

    def _wait_for_token_budget(
        self,
        texts: list[str],
    ) -> None:
        estimated_tokens = self._estimate_tokens(texts)

        if estimated_tokens > self.token_budget:
            raise BusinessRuleError(
                "Embedding batch exceeds the configured "
                "token budget."
            )

        while True:
            with self.rate_limit_lock:
                now = time.monotonic()

                while (
                    self.request_history
                    and now - self.request_history[0][0] >= 60
                ):
                    self.request_history.popleft()

                used_tokens = sum(
                    tokens
                    for _, tokens in self.request_history
                )

                if used_tokens + estimated_tokens <= self.token_budget:
                    self.request_history.append(
                        (now, estimated_tokens)
                    )
                    return

                oldest_time = self.request_history[0][0]
                wait_seconds = max(
                    0.1,
                    60 - (now - oldest_time),
                )

            logger.info(
                "Embedding token budget reached. "
                "Waiting %.2f seconds.",
                wait_seconds,
            )

            time.sleep(wait_seconds)

    def _is_rate_limit_error(self, exc: Exception) -> bool:
        code = getattr(exc, "code", None)
        status_code = getattr(exc, "status_code", None)
        status = getattr(exc, "status", None)

        error_text = str(exc).upper()

        return (
            code == 429
            or status_code == 429
            or status == 429
            or "429" in error_text
            or "RESOURCE_EXHAUSTED" in error_text
        )

    def _retry_delay(
        self,
        exc: Exception,
        attempt: int,
    ) -> float:
        error_text = str(exc)

        match = re.search(
            r"retry in\s+([\d.]+)\s*s",
            error_text,
            re.IGNORECASE,
        )

        if match:
            return float(match.group(1))

        # Exponential backoff: 2, 4, 8, 16, ...
        return min(2 ** attempt, 60)


    def _request_with_retry(
        self,
        texts: list[str],
        single_text: bool = False,
    ):
        max_attempts = settings.embedding_retry_max_attempts

        if max_attempts < 1:
            raise BusinessRuleError(
                "Embedding retry attempts must be positive."
            )

        contents = texts[0] if single_text else texts

        for attempt in range(1, max_attempts + 1):
            self._wait_for_token_budget(texts)

            try:
                return self.client.models.embed_content(
                    model=self.model,
                    contents=contents,
                )

            except Exception as exc:
                if is_billing_depleted(exc):
                    logger.error("Gemini prepaid credits depleted (embedding).")
                    raise BusinessRuleError(BILLING_DEPLETED_MESSAGE) from exc
                if (
                    not self._is_rate_limit_error(exc)
                    or attempt >= max_attempts
                ):
                    logger.exception(
                        "Gemini embedding request failed. "
                        "Model: %s, attempt: %d/%d",
                        self.model,
                        attempt,
                        max_attempts,
                    )

                    raise BusinessRuleError(
                        "Embedding generation failed."
                    ) from exc

                delay = self._retry_delay(
                    exc,
                    attempt,
                )

                logger.warning(
                    "Gemini rate limit reached. "
                    "Retrying in %.2f seconds "
                    "(attempt %d/%d).",
                    delay,
                    attempt,
                    max_attempts,
                )

                time.sleep(delay)

        raise BusinessRuleError(
            "Embedding generation failed."
        )

    def _extract_vectors(
        self,
        response,
        expected_count: int,
    ) -> list[list[float]]:
        if not response or not response.embeddings:
            raise BusinessRuleError(
                "Gemini returned no embeddings."
            )

        if len(response.embeddings) != expected_count:
            raise BusinessRuleError(
                "Gemini returned an unexpected number "
                "of embeddings."
            )

        results = []

        for item in response.embeddings:
            if not item.values:
                raise BusinessRuleError(
                    "Gemini returned an empty embedding."
                )

            results.append(
                [float(value) for value in item.values]
            )

        return results
