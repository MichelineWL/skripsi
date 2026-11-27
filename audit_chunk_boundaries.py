
from pathlib import Path

from app.services.extraction_service import ExtractionService
from app.services.chunking_service import ChunkingService


PDF_PATH = Path(
    r"C:\Users\USER\OneDrive\Micheline Wijaya Limbergh"
    r"\Skripsi (2)\Skripsi\Template-UI\data"
    r"\Pre-Proposal CF16.docx.pdf"
)


def main():
    text = ExtractionService._extract_pdf(PDF_PATH)

    processed_text = (
        ChunkingService._remove_document_preamble(text)
    )

    chunks = ChunkingService._split_content(processed_text)

    print("========== AUDIT BATAS CHUNK ==========")

    for index in [1, 2, 5, 7, 8]:
        if index >= len(chunks):
            continue

        previous = chunks[index - 1]
        current = chunks[index]

        print(f"\n--- BOUNDARY {index - 1} -> {index} ---")
        print("AKHIR CHUNK SEBELUMNYA:")
        print(previous[-500:])

        print("\nAWAL CHUNK BERIKUTNYA:")
        print(current[:500])


if __name__ == "__main__":
    main()
