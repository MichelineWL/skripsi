"""Pratinjau berkas di dalam aplikasi (tanpa mengunduh).

PDF ditampilkan langsung oleh browser. Word, Excel, dan teks diubah menjadi
HTML sederhana di server. Seluruh isi di-escape agar aman ditampilkan.
"""

from html import escape
from pathlib import Path

MAX_SHEET_ROWS = 500
MAX_SHEET_COLS = 30
MAX_TEXT_CHARS = 200_000


def build_preview(path: Path) -> dict:
    extension = path.suffix.lower().lstrip(".")
    if extension == "pdf":
        return {"kind": "pdf", "html": None}
    if extension in ("png", "jpg", "jpeg"):
        return {"kind": "image", "html": None}
    try:
        if extension == "docx":
            return {"kind": "html", "html": _docx_html(path)}
        if extension == "xlsx":
            return {"kind": "html", "html": _xlsx_html(path)}
        if extension == "txt":
            text = path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT_CHARS]
            return {"kind": "html", "html": f'<pre class="pv-text">{escape(text)}</pre>'}
    except Exception:  # berkas rusak atau format tak terduga
        return {"kind": "unsupported", "html": None}
    return {"kind": "unsupported", "html": None}


def _docx_html(path: Path) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(str(path))
    parts: list[str] = []
    in_list = False

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, document)
            text = paragraph.text.strip()
            style = (paragraph.style.name if paragraph.style is not None else "") or ""
            is_list = style.lower().startswith("list")
            if in_list and not is_list:
                parts.append("</ul>")
                in_list = False
            if not text:
                continue
            if style.startswith("Heading"):
                level = style.replace("Heading", "").strip()
                level = int(level) + 1 if level.isdigit() and int(level) < 5 else 4
                parts.append(f"<h{level}>{escape(text)}</h{level}>")
            elif style == "Title":
                parts.append(f"<h2>{escape(text)}</h2>")
            elif is_list:
                if not in_list:
                    parts.append("<ul>")
                    in_list = True
                parts.append(f"<li>{escape(text)}</li>")
            else:
                parts.append(f"<p>{escape(text)}</p>")
        elif tag == "tbl":
            if in_list:
                parts.append("</ul>")
                in_list = False
            parts.append(_table_html([[cell.text for cell in row.cells] for row in Table(child, document).rows]))

    if in_list:
        parts.append("</ul>")
    return f'<div class="pv-doc">{"".join(parts)}</div>'


def _xlsx_html(path: Path) -> str:
    from openpyxl import load_workbook

    workbook = load_workbook(str(path), read_only=True, data_only=True)
    sections = []
    try:
        for sheet in workbook.worksheets:
            rows = []
            truncated = False
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if index >= MAX_SHEET_ROWS:
                    truncated = True
                    break
                values = ["" if v is None else str(v) for v in row[:MAX_SHEET_COLS]]
                if any(values):
                    rows.append(values)
            note = f'<p class="pv-note">Hanya {MAX_SHEET_ROWS} baris pertama yang ditampilkan.</p>' if truncated else ""
            body = _table_html(rows, numbered=True) if rows else '<p class="pv-note">Sheet kosong.</p>'
            sections.append(f'<section class="pv-sheet"><h3>Sheet: {escape(sheet.title)}</h3>{body}{note}</section>')
    finally:
        workbook.close()
    return f'<div class="pv-book">{"".join(sections)}</div>'


def _table_html(rows: list[list[str]], numbered: bool = False) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    lines = []
    for number, row in enumerate(rows, start=1):
        cells = "".join(f"<td>{escape(v)}</td>" for v in row + [""] * (width - len(row)))
        prefix = f'<th scope="row" class="pv-rownum">{number}</th>' if numbered else ""
        lines.append(f"<tr>{prefix}{cells}</tr>")
    return f'<div class="pv-table-wrap"><table class="pv-table">{"".join(lines)}</table></div>'
