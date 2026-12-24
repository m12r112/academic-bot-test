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
    # A dense section must fit into its own original page without losing rows.
    source=pdf.open();source.new_page(width=595,height=842);source.new_page(width=595,height=842)
    source.save(d/"dense-source.pdf");source.close()
    dense='<main><section data-page="1" style="max-width:794px"><p>First page</p></section><section data-page="2" style="max-width:794px">'+''.join(f'<p style="margin:0;padding:12px;font-size:20px">Row {i:02d} content</p>' for i in range(26))+'</section></main>'+END
    render(dense,d/"dense-source.pdf",[0,1],d/"dense-result.pdf")
    with pdf.open(d/"dense-result.pdf") as out:
        assert len(out)==2
        for i in range(26):
            assert f"Row {i:02d} content" in out[1].get_text()
    doc=Document();doc.add_paragraph("Office smoke test");doc.save(d/"office.docx")
    validate_ooxml(d/"office.docx")
    if os.name!="nt":
        export_pdf(d/"office.docx",d/"office.pdf")
        with pdf.open(d/"office.pdf") as out:
            assert "Office smoke test" in out[0].get_text()
print("OFFLINE_SMOKE_PASS")
