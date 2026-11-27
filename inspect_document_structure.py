
from pathlib import Path

from app.services.extraction_service import ExtractionService


PDF_PATH = Path(
    r"C:\Users\USER\OneDrive\Micheline Wijaya Limbergh"
    r"\Skripsi (2)\Skripsi\Template-UI\data"
    r"\Pre-Proposal CF16.docx.pdf"
)


def main():
    text = ExtractionService._extract_pdf(PDF_PATH)

    keywords = [
        "PRE-PROPOSAL",
        "PENDAHULUAN",
        "NAMA DAN LOGO KEGIATAN",
        "NILAI DAN BUDAYA KERJA",
        "TUJUAN",
        "DESKRIPSI KEGIATAN",
    ]

    print("========== STRUKTUR DOKUMEN ==========")

    for keyword in keywords:
        positions = []
        start = 0

        while True:
            position = text.find(keyword, start)

            if position == -1:
                break

            positions.append(position)
            start = position + len(keyword)

        print(f"\n{keyword}: {len(positions)} kemunculan")

        for position in positions[:10]:
            print(
                f"Posisi {position}: "
                f"{text[max(0, position - 100):position + 180]}"
            )


if __name__ == "__main__":
    main()
