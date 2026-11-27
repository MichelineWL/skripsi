
from pathlib import Path

from app.services.extraction_service import ExtractionService


PDF_PATH = Path(
    r"C:\Users\USER\OneDrive\Micheline Wijaya Limbergh"
    r"\Skripsi (2)\Skripsi\Template-UI\data"
    r"\Pre-Proposal CF16.docx.pdf"
)


def split_preamble(text: str):
    heading = "PENDAHULUAN"

    first_position = text.find(heading)

    if first_position == -1:
        raise ValueError("Heading PENDAHULUAN tidak ditemukan.")

    second_position = text.find(
        heading,
        first_position + len(heading),
    )

    if second_position == -1:
        raise ValueError(
            "Heading PENDAHULUAN kedua tidak ditemukan."
        )

    preamble = text[:second_position].strip()
    main_content = text[second_position:].strip()

    return preamble, main_content


def main():
    text = ExtractionService._extract_pdf(PDF_PATH)

    preamble, main_content = split_preamble(text)

    print("========== PREAMBLE ==========")
    print(f"Panjang: {len(preamble):,} karakter")
    print(preamble[-500:])

    print("\n========== MAIN CONTENT ==========")
    print(f"Panjang: {len(main_content):,} karakter")
    print(main_content[:700])

    print("\n========== VALIDASI ==========")
    print(
        "Main content dimulai dengan PENDAHULUAN:",
        main_content.startswith("PENDAHULUAN"),
    )


if __name__ == "__main__":
    main()
