import docx
from openpyxl import Workbook

from app.services.preview_service import build_preview


def test_docx_keeps_headings_lists_tables_in_order_and_escapes(tmp_path):
    d = docx.Document()
    d.add_heading("Judul <b>", level=1)
    d.add_paragraph("Paragraf biasa & aman")
    d.add_paragraph("butir satu", style="List Bullet")
    d.add_paragraph("butir dua", style="List Bullet")
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Divisi"
    t.rows[0].cells[1].text = "<script>x</script>"
    path = tmp_path / "a.docx"
    d.save(path)

    out = build_preview(path)

    assert out["kind"] == "html"
    html = out["html"]
    assert "<h2>Judul &lt;b&gt;</h2>" in html
    assert "<p>Paragraf biasa &amp; aman</p>" in html
    assert "<ul><li>butir satu</li><li>butir dua</li></ul>" in html
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert html.index("Judul") < html.index("butir satu") < html.index("Divisi")


def test_xlsx_renders_each_sheet_with_row_numbers(tmp_path):
    wb = Workbook()
    wb.active.title = "Timeline"
    wb.active.append(["Waktu", "Kegiatan"])
    wb.active.append(["H-60", "Publikasi"])
    info = wb.create_sheet("Info")
    info.append(["Versi", 2])
    path = tmp_path / "b.xlsx"
    wb.save(path)

    html = build_preview(path)["html"]

    assert "Sheet: Timeline" in html and "Sheet: Info" in html
    assert "<td>H-60</td>" in html and "<td>2</td>" in html
    assert 'class="pv-rownum">2</th>' in html


def test_txt_pdf_and_unknown(tmp_path):
    txt = tmp_path / "c.txt"
    txt.write_text("a < b", encoding="utf-8")
    assert build_preview(txt)["html"] == '<pre class="pv-text">a &lt; b</pre>'

    pdf = tmp_path / "d.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert build_preview(pdf) == {"kind": "pdf", "html": None}

    other = tmp_path / "e.pptx"
    other.write_bytes(b"x")
    assert build_preview(other)["kind"] == "unsupported"


def test_broken_docx_is_unsupported_not_error(tmp_path):
    bad = tmp_path / "rusak.docx"
    bad.write_bytes(b"bukan docx")
    assert build_preview(bad)["kind"] == "unsupported"
