
import re
from dataclasses import dataclass

from app.models.chunk import Chunk
from app.repositories.chunk_repository import ChunkRepository
from app.repositories.extracted_content_repository import (
    ExtractedContentRepository,
)
from app.services.extraction_service import ExtractionService
from app.core.exceptions import (
    BusinessRuleError,
    ResourceNotFoundError,
)


@dataclass(frozen=True)
class ChunkDraft:
    """Teks chunk beserta rentang lokasi sumbernya (jika diketahui).

    Satuan lokasi bergantung format: halaman (PDF), blok (DOCX),
    atau baris dalam sheet `scope` (XLSX).
    """

    content: str
    start: int | None = None
    end: int | None = None
    scope: str | None = None


# Satuan locator per metode ekstraksi: (tunggal, jamak).
LOCATOR_UNITS = {
    ExtractionService.PAGED_PDF_METHOD: ("page", "pages"),
    ExtractionService.OCR_METHOD: ("page", "pages"),
    ExtractionService.DOCX_METHOD: ("block", "blocks"),
    ExtractionService.XLSX_METHOD: ("row", "rows"),
}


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

        method = extracted_content.extraction_method

        if method in LOCATOR_UNITS:
            if method in ExtractionService.PAGED_METHODS:
                drafts = self._split_paged_content(
                    extracted_content.effective_content,
                    remove_preamble=remove_preamble,
                    keep_lines=method == ExtractionService.OCR_METHOD,
                )
            elif method == ExtractionService.DOCX_METHOD:
                drafts = self._split_block_content(
                    extracted_content.effective_content
                )
            else:
                drafts = self._split_sheet_content(
                    extracted_content.effective_content
                )

            if not drafts:
                raise BusinessRuleError(
                    "Extracted content is empty."
                )
        else:
            # Konten lama (tanpa penanda halaman) tetap diproses
            # dengan jalur yang sama seperti baseline.
            content = self._preprocess_content(
                extracted_content.effective_content,
                remove_preamble=remove_preamble,
            )

            if not content:
                raise BusinessRuleError(
                    "Extracted content is empty."
                )

            drafts = self._split_units([(content, None)])

        if not drafts:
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
                content=draft.content,
                # Nomor halaman hanya bermakna untuk PDF.
                page_number=(
                    draft.start
                    if method in ExtractionService.PAGED_METHODS
                    else None
                ),
                locator=self._build_locator(
                    extracted_content.id,
                    index,
                    draft,
                    units=LOCATOR_UNITS.get(
                        method,
                        ("page", "pages"),
                    ),
                ),
                vector_id=None,
            )
            for index, draft in enumerate(drafts)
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
    def _build_locator(
        extracted_content_id: int,
        index: int,
        draft: ChunkDraft,
        units: tuple[str, str] = ("page", "pages"),
    ) -> str:
        locator = (
            f"extracted_content:{extracted_content_id}:"
            f"chunk:{index}"
        )

        if draft.scope is not None:
            # Nama sheet Excel tidak boleh memuat ":".
            locator = f"{locator}:sheet:{draft.scope}"

        if draft.start is None:
            return locator

        singular, plural = units

        if draft.start == draft.end:
            return f"{locator}:{singular}:{draft.start}"

        return f"{locator}:{plural}:{draft.start}-{draft.end}"

    @staticmethod
    def _normalize_whitespace(content: str) -> str:
        """Collapse extraction-related whitespace into single spaces."""
        return re.sub(r"\s+", " ", content).strip()

    @staticmethod
    def _normalize_lines(content: str) -> str:
        """Rapikan spasi per baris tetapi pertahankan baris baru.

        Halaman PDF dan hasil OCR memuat tabel satu baris per baris
        ("a | b | c"); jika baris dilebur, tabel tidak terbaca lagi.
        """
        lines = (re.sub(r"\s+", " ", line).strip() for line in content.splitlines())
        return "\n".join(line for line in lines if line)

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

    @staticmethod
    def _find_preamble_end(content: str) -> int:
        """Posisi kemunculan kedua heading PENDAHULUAN, atau 0."""
        heading = "PENDAHULUAN"

        first_position = content.find(heading)

        if first_position == -1:
            return 0

        second_position = content.find(
            heading,
            first_position + len(heading),
        )

        if second_position == -1:
            return 0

        return second_position

    @classmethod
    def _remove_document_preamble(
        cls,
        content: str,
    ) -> str:
        position = cls._find_preamble_end(content)

        if position == 0:
            return content

        return content[position:].strip()

    @classmethod
    def _split_paged_content(
        cls,
        content: str,
        remove_preamble: bool = False,
        keep_lines: bool = False,
    ) -> list[ChunkDraft]:
        # pypdf sering memecah kalimat menjadi banyak baris, jadi baris
        # dilebur; hasil OCR barisnya rapi (tabel per baris), jadi dipertahankan.
        normalize = cls._normalize_lines if keep_lines else cls._normalize_whitespace
        separator = ExtractionService.PAGE_SEPARATOR

        start = (
            cls._find_preamble_end(content)
            if remove_preamble
            else 0
        )

        # Halaman yang terpotong oleh penghapusan preamble tetap
        # dihitung agar nomor halaman sesuai dokumen asli.
        first_page = content.count(separator, 0, start) + 1

        units = []

        for offset, page_text in enumerate(
            content[start:].split(separator)
        ):
            normalized = normalize(page_text)

            if normalized:
                units.append((normalized, first_page + offset))

        return cls._split_units(units)

    @classmethod
    def _split_block_content(
        cls,
        content: str,
    ) -> list[ChunkDraft]:
        """DOCX: blok bernomor 1.. sesuai urutan pada konten ekstraksi."""
        blocks = [
            block.strip()
            for block in content.split(
                ExtractionService.BLOCK_SEPARATOR
            )
            if block.strip()
        ]

        return cls._split_units(
            [
                (block, number)
                for number, block in enumerate(blocks, start=1)
            ]
        )

    @classmethod
    def _parse_sheets(
        cls,
        content: str,
    ) -> list[tuple[str, list[tuple[int, str]]]]:
        sheets = []

        for section in content.split(
            ExtractionService.SHEET_SEPARATOR
        ):
            lines = [
                line for line in section.split("\n") if line.strip()
            ]

            if len(lines) < 2:
                continue

            rows = []

            for line in lines[1:]:
                number, _, text = line.partition(
                    ExtractionService.ROW_NUMBER_SEPARATOR
                )

                if number.strip().isdigit() and text.strip():
                    rows.append((int(number), text.strip()))

            if rows:
                sheets.append((lines[0].strip(), rows))

        return sheets

    @classmethod
    def _split_sheet_content(
        cls,
        content: str,
    ) -> list[ChunkDraft]:
        """XLSX: baris digabung per sheet tanpa overlap.

        Baris adalah record utuh; nama sheet dicantumkan di awal setiap
        chunk agar konteksnya tidak hilang saat retrieval.
        """
        drafts = []

        for sheet_name, rows in cls._parse_sheets(content):
            header = f"Sheet: {sheet_name}"

            lines = []

            for number, text in rows:
                prefix = f"Baris {number}: "
                max_text = (
                    cls.MAX_CHUNK_SIZE - len(header) - len(prefix) - 1
                )

                for piece in cls._split_by_character(text, max_text):
                    lines.append((number, prefix + piece))

            current = []
            current_length = len(header)

            def flush():
                if current:
                    drafts.append(
                        ChunkDraft(
                            content="\n".join(
                                [header, *(line for _, line in current)]
                            ),
                            start=current[0][0],
                            end=current[-1][0],
                            scope=sheet_name,
                        )
                    )

            for number, line in lines:
                added = len(line) + 1

                if (
                    current
                    and current_length + added > cls.TARGET_CHUNK_SIZE
                ):
                    flush()
                    current = []
                    current_length = len(header)

                current.append((number, line))
                current_length += added

            flush()

        return drafts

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

        drafts = cls._split_units(
            [(paragraph, None) for paragraph in paragraphs]
        )

        return [draft.content for draft in drafts]

    @classmethod
    def _split_units(
        cls,
        units: list[tuple[str, int | None]],
    ) -> list[ChunkDraft]:
        """Gabungkan unit teks (paragraf/halaman) menjadi chunk.

        Setiap fragmen membawa nomor halamannya sehingga rentang
        halaman chunk, termasuk teks overlap, dapat dihitung.
        """
        fragments = []

        for text, page in units:
            text = text.strip()

            if not text:
                continue

            for fragment in cls._split_long_text(text):
                fragments.append((fragment, page))

        groups = []
        current = []
        current_length = 0

        for fragment in fragments:
            if not current:
                current = [fragment]
                current_length = len(fragment[0])
                continue

            candidate_length = (
                current_length + 2 + len(fragment[0])
            )

            if candidate_length <= cls.TARGET_CHUNK_SIZE:
                current.append(fragment)
                current_length = candidate_length
            else:
                groups.append(current)
                current = [fragment]
                current_length = len(fragment[0])

        if current:
            groups.append(current)

        base_texts = [
            "\n\n".join(text for text, _ in group).strip()
            for group in groups
        ]

        drafts = []

        for index, group in enumerate(groups):
            text = base_texts[index]
            pages = {page for _, page in group}

            if index > 0:
                overlap = cls._overlap_text(
                    base_texts[index - 1],
                    text,
                )

                if overlap:
                    text = f"{overlap}\n\n{text}".strip()
                    pages |= cls._suffix_pages(
                        groups[index - 1],
                        len(overlap),
                    )

            known_pages = [
                page for page in pages if page is not None
            ]

            drafts.append(
                ChunkDraft(
                    content=text,
                    start=(
                        min(known_pages) if known_pages else None
                    ),
                    end=(
                        max(known_pages) if known_pages else None
                    ),
                )
            )

        return drafts

    @staticmethod
    def _suffix_pages(
        group: list[tuple[str, int | None]],
        suffix_length: int,
    ) -> set:
        """Halaman yang tercakup oleh `suffix_length` karakter terakhir."""
        pages = set()
        remaining = suffix_length

        for text, page in reversed(group):
            pages.add(page)
            remaining -= len(text)

            if remaining <= 0:
                break

            remaining -= 2  # separator "\n\n"

        return pages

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
    def _overlap_text(
        cls,
        previous_chunk: str,
        current_chunk: str,
    ) -> str:
        """Overlap kalimat utuh dari chunk sebelumnya, atau ""."""
        available_size = (
            cls.MAX_CHUNK_SIZE
            - len(current_chunk)
            - 2  # separator "\n\n"
        )

        overlap = cls._get_sentence_overlap(
            previous_chunk,
            min(cls.CHUNK_OVERLAP, available_size),
        )

        if (
            overlap
            and len(f"{overlap}\n\n{current_chunk}".strip())
            > cls.MAX_CHUNK_SIZE
        ):
            return ""

        return overlap

    @classmethod
    def _apply_overlap(
        cls,
        chunks: list[str],
    ) -> list[str]:
        if len(chunks) <= 1:
            return chunks

        result = [chunks[0]]

        for index in range(1, len(chunks)):
            current_chunk = chunks[index]

            overlap = cls._overlap_text(
                chunks[index - 1],
                current_chunk,
            )

            merged = (
                f"{overlap}\n\n{current_chunk}"
                if overlap
                else current_chunk
            )

            result.append(merged.strip())

        return result
