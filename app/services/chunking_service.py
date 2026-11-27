
import re

from app.models.chunk import Chunk
from app.repositories.chunk_repository import ChunkRepository
from app.repositories.extracted_content_repository import (
    ExtractedContentRepository,
)
from app.core.exceptions import (
    BusinessRuleError,
    ResourceNotFoundError,
)


class ChunkingService:
    TARGET_CHUNK_SIZE = 2500
    MAX_CHUNK_SIZE = 3500
    CHUNK_OVERLAP = 400

    SENTENCE_PATTERN = re.compile(
        r"(?<=[.!?])\s+"
    )

    def __init__(self, db):
        self.db = db
        self.chunk_repository = ChunkRepository(db)
        self.extracted_content_repository = (
            ExtractedContentRepository(db)
        )

    def build_chunks(
        self,
        extracted_content_id: int,
        remove_preamble: bool = False,
    ) -> list[Chunk]:
        extracted_content = (
            self.extracted_content_repository.get_by_id(
                extracted_content_id
            )
        )

        if extracted_content is None:
            raise ResourceNotFoundError(
                "Extracted content not found."
            )

        content = self._preprocess_content(
            extracted_content.content,
            remove_preamble=remove_preamble,
        )

        if not content:
            raise BusinessRuleError(
                "Extracted content is empty."
            )

        chunk_texts = self._split_content(content)

        if not chunk_texts:
            raise BusinessRuleError(
                "No chunks could be generated."
            )

        return [
            Chunk(
                extracted_content_id=extracted_content.id,
                document_version_id=(
                    extracted_content.document_version_id
                ),
                chunk_index=index,
                content=chunk_text,
                page_number=None,
                locator=(
                    f"extracted_content:"
                    f"{extracted_content.id}:"
                    f"chunk:{index}"
                ),
                vector_id=None,
            )
            for index, chunk_text in enumerate(chunk_texts)
        ]

    def chunk_extracted_content(
        self,
        extracted_content_id: int,
        remove_preamble: bool = False,
    ) -> list[Chunk]:
        chunks = self.build_chunks(
            extracted_content_id,
            remove_preamble=remove_preamble,
        )

        return self.chunk_repository.replace_by_extracted_content(
            extracted_content_id=extracted_content_id,
            chunks=chunks,
        )

    def get_chunks(
        self,
        extracted_content_id: int,
    ) -> list[Chunk]:
        extracted_content = (
            self.extracted_content_repository.get_by_id(
                extracted_content_id
            )
        )

        if extracted_content is None:
            raise ResourceNotFoundError(
                "Extracted content not found."
            )

        return self.chunk_repository.get_by_extracted_content(
            extracted_content_id
        )

    @staticmethod
    def _normalize_whitespace(content: str) -> str:
        """Collapse extraction-related whitespace into single spaces."""
        return re.sub(r"\s+", " ", content).strip()

    @classmethod
    def _preprocess_content(
        cls,
        content: str,
        remove_preamble: bool = False,
    ) -> str:
        content = cls._normalize_whitespace(content)

        if remove_preamble:
            content = cls._remove_document_preamble(content)

        return content

    @classmethod
    def _remove_document_preamble(
        cls,
        content: str,
    ) -> str:
        heading = "PENDAHULUAN"

        first_position = content.find(heading)

        if first_position == -1:
            return content

        second_position = content.find(
            heading,
            first_position + len(heading),
        )

        if second_position == -1:
            return content

        return content[second_position:].strip()


    @classmethod
    def _split_content(
        cls,
        content: str,
    ) -> list[str]:
        paragraphs = [
            paragraph.strip()
            for paragraph in re.split(
                r"\n\s*\n",
                content,
            )
            if paragraph.strip()
        ]

        fragments = []

        for paragraph in paragraphs:
            fragments.extend(
                cls._split_long_text(paragraph)
            )

        chunks = []
        current = ""

        for fragment in fragments:
            if not current:
                current = fragment
                continue

            candidate = f"{current}\n\n{fragment}"

            if len(candidate) <= cls.TARGET_CHUNK_SIZE:
                current = candidate
            else:
                chunks.append(current.strip())
                current = fragment

        if current:
            chunks.append(current.strip())

        return cls._apply_overlap(chunks)

    @classmethod
    def _split_long_text(
        cls,
        text: str,
    ) -> list[str]:
        text = text.strip()

        if len(text) <= cls.MAX_CHUNK_SIZE:
            return [text]

        sentences = [
            sentence.strip()
            for sentence in cls.SENTENCE_PATTERN.split(text)
            if sentence.strip()
        ]

        if len(sentences) <= 1:
            return cls._split_by_character(
                text,
                cls.MAX_CHUNK_SIZE,
            )

        result = []
        current = ""

        for sentence in sentences:
            if len(sentence) > cls.MAX_CHUNK_SIZE:
                if current:
                    result.append(current.strip())
                    current = ""

                result.extend(
                    cls._split_by_character(
                        sentence,
                        cls.MAX_CHUNK_SIZE,
                    )
                )
                continue

            candidate = (
                f"{current} {sentence}".strip()
            )

            if len(candidate) <= cls.TARGET_CHUNK_SIZE:
                current = candidate
            else:
                if current:
                    result.append(current.strip())

                current = sentence

        if current:
            result.append(current.strip())

        return result

    @staticmethod
    def _split_by_character(
        text: str,
        max_size: int,
    ) -> list[str]:
        result = []
        remaining = text.strip()

        while len(remaining) > max_size:
            split_at = remaining.rfind(
                " ",
                0,
                max_size + 1,
            )

            if split_at <= 0:
                split_at = max_size

            result.append(
                remaining[:split_at].strip()
            )

            remaining = remaining[split_at:].strip()

        if remaining:
            result.append(remaining)

        return result


    @classmethod
    def _get_sentence_overlap(
        cls,
        text: str,
        max_size: int,
    ) -> str:
        if max_size <= 0:
            return ""

        sentences = [
            sentence.strip()
            for sentence in cls.SENTENCE_PATTERN.split(
                text.strip()
            )
            if sentence.strip()
        ]

        selected = []
        selected_length = 0

        for sentence in reversed(sentences):
            added_length = (
                len(sentence)
                if not selected
                else len(sentence) + 1
            )

            if selected_length + added_length > max_size:
                break

            selected.insert(0, sentence)
            selected_length += added_length

        return " ".join(selected)


    @classmethod
    def _apply_overlap(
        cls,
        chunks: list[str],
    ) -> list[str]:
        if len(chunks) <= 1:
            return chunks

        result = [chunks[0]]

        for index in range(1, len(chunks)):
            previous_chunk = chunks[index - 1]
            current_chunk = chunks[index]

            available_size = (
                cls.MAX_CHUNK_SIZE
                - len(current_chunk)
                - 2  # separator "\n\n"
            )

            overlap = cls._get_sentence_overlap(
                previous_chunk,
                min(cls.CHUNK_OVERLAP, available_size),
            )

            merged = (
                f"{overlap}\n\n{current_chunk}"
                if overlap
                else current_chunk
            )

            if len(merged) > cls.MAX_CHUNK_SIZE:
                merged = current_chunk

            result.append(merged.strip())

        return result
