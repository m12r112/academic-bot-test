import ast, os, tempfile
from pathlib import Path
import pymupdf as pdf
from ocr_html_chromium import render, END
from docx import Document
from office_intake import validate_ooxml, export_pdf
for path in Path(".").glob("*.py"):
    ast.parse(path.read_text(encoding="utf-8-sig"))
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    p=pdf.open();p.new_page(width=595,height=842);p.save(d/"source.pdf");p.close()
    html='<main><section data-page="1" style="background:#eeeeee;max-width:794px;padding:20px"><h1 style="color:#008800">Test heading</h1><table><tr><th style="border-bottom:2px solid red">Header</th></tr><tr><td>H<sub>2</sub>O</td></tr></table></section></main>'+END
    render(html,d/"source.pdf",[0],d/"result.pdf")
    with pdf.open(d/"result.pdf") as out:
        assert len(out)==1 and "Header" in out[0].get_text()
        assert any(s["color"]==0x008800 for b in out[0].get_text("dict")["blocks"] for l in b.get("lines",[]) for s in l["spans"])
        assert len(out[0].get_drawings())>=2
    doc=Document();doc.add_paragraph("Office smoke test");doc.save(d/"office.docx")
    validate_ooxml(d/"office.docx")
    if os.name!="nt":
        export_pdf(d/"office.docx",d/"office.pdf")
        with pdf.open(d/"office.pdf") as out:
            assert "Office smoke test" in out[0].get_text()
print("OFFLINE_SMOKE_PASS")
