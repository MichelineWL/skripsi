
from pathlib import Path
from statistics import mean

from app.services.extraction_service import ExtractionService
from app.services.chunking_service import ChunkingService


PDF_PATH = Path(
    r"C:\Users\USER\OneDrive\Micheline Wijaya Limbergh"
    r"\Skripsi (2)\Skripsi\Template-UI\data"
    r"\Pre-Proposal CF16.docx.pdf"
)


def main():
    print("Memeriksa file PDF...")

    if not PDF_PATH.exists():
        print(f"ERROR: PDF tidak ditemukan: {PDF_PATH}")
        return

    # Panggil class method secara langsung.
    # Tidak membutuhkan database.
    raw_text = ExtractionService._extract_pdf(PDF_PATH)

    if not raw_text.strip():
        print("ERROR: Tidak ada teks yang berhasil diekstrak.")
        return

    text = ChunkingService._normalize_whitespace(raw_text)

    processed_text = ChunkingService._preprocess_content(
        raw_text,
        remove_preamble=True,
    )

    chunks = ChunkingService._split_content(processed_text)

    print(f"Teks hasil extraction (raw): {len(raw_text):,}")
    print(f"Teks setelah normalization: {len(text):,}")
    print(f"Teks setelah preprocessing: {len(processed_text):,}")
    print(f"Jumlah karakter preamble: {len(text) - len(processed_text):,}")

    if not chunks:
        print("ERROR: Tidak ada chunk yang dihasilkan.")
        return

    sizes = [len(chunk) for chunk in chunks]

    overlap_chunks = [
        chunk for chunk in chunks[1:]
        if "\n\n" in chunk
    ]

    print("\n========== HASIL VALIDASI ==========")
    print(f"File PDF        : {PDF_PATH.name}")
    print(f"Jumlah karakter : {len(text):,}")
    print(f"Jumlah chunk    : {len(chunks)}")
    print(f"Ukuran minimum  : {min(sizes):,}")
    print(f"Ukuran maksimum : {max(sizes):,}")
    print(f"Ukuran rata-rata: {mean(sizes):,.2f}")
    print(f"Chunk dengan separator overlap: {len(overlap_chunks)}")

    print("\n========== DISTRIBUSI UKURAN ==========")

    ranges = [
        (0, 1000),
        (1000, 2000),
        (2000, 2500),
        (2500, 3000),
        (3000, 3501),
    ]

    for lower, upper in ranges:
        count = sum(
            1 for size in sizes
            if lower <= size < upper
        )
        print(f"{lower:4}-{upper - 1:4} karakter: {count} chunk")

    print("\n========== SAMPEL CHUNK ==========")

    sample_indices = sorted(
        set([0, 1, 2, 5, 7, len(chunks) - 1])
    )

    for index in sample_indices:
        if index >= len(chunks):
            continue

        chunk = chunks[index]

        print(
            f"\n--- CHUNK {index} "
            f"({len(chunk):,} karakter) ---"
        )
        print(chunk[:900])

    oversized = [
        index for index, chunk in enumerate(chunks)
        if len(chunk) > ChunkingService.MAX_CHUNK_SIZE
    ]

    print("\n========== PEMERIKSAAN BATAS ==========")
    print(f"Chunk melebihi batas maksimum: {len(oversized)}")

    if oversized:
        print(f"Indeks bermasalah: {oversized}")

    print("\nValidasi selesai.")
    print("Database dan Qdrant tidak diubah.")

    below_target = [
        index for index, chunk in enumerate(chunks)
        if len(chunk) < ChunkingService.TARGET_CHUNK_SIZE
    ]

    print(
        f"Chunk di bawah target "
        f"({ChunkingService.TARGET_CHUNK_SIZE}): "
        f"{len(below_target)}"
    )


if __name__ == "__main__":
    main()
