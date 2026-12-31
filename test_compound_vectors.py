"""Offline checks for compound chemical drawings in native layout."""
from pathlib import Path
import tempfile
import pymupdf as pdf

from compound_vectors import compound_regions
from pdf_preservation import _document_layout, _protected_render_pairs, _PAIR_RE


def run_checks():
    with tempfile.TemporaryDirectory() as td, pdf.open() as doc:
        page=doc.new_page(width=595,height=842)
        page.insert_text((72,90),"A paragraph before the figure.",fontsize=12)
        # The outer frame is made of many thin rectangles, like exported slides.
        for x in range(100,350,10):
            for y in (150,260):
                page.draw_rect(pdf.Rect(x,y,x+8,y+2),color=None,fill=(0,0,0))
        for y in range(150,260,8):
            for x in (100,348):
                page.draw_rect(pdf.Rect(x,y,x+2,min(262,y+7)),color=None,fill=(0,0,0))
        for a,b in [((180,205),(200,185)),((200,185),(220,205)),
                    ((220,205),(200,225)),((200,225),(180,205))]:
            page.draw_line(a,b,color=(0,0,0),width=1.5)
        page.insert_text((185,182),"CH3",fontsize=10)
        page.insert_text((224,208),"Cl",fontsize=10)
        page.insert_text((72,310),"A paragraph after the figure.",fontsize=12)
        regions=compound_regions(page)
        assert any(r.contains(pdf.Point(200,205)) and r.width>230 for r in regions),regions
        bands=_document_layout(page)[1]
        part="".join(f'<article data-pair="{i}-{i}"><p>ترجمة {i}</p></article>'
                     for i in range(1,len(bands)+1))
        rebuilt,html,protected=_protected_render_pairs(page,bands,part)
        assert protected, "compound figure was not protected"
        assert len(rebuilt)<=len(bands)
        for i in range(1,len(bands)+1):
            assert f"ترجمة {i}" in html, "a translation was lost"
        assert list(_PAIR_RE.finditer(html))
        doc.save(Path(td)/"source.pdf")
        print("COMPOUND_VECTOR_LAYOUT_PASS")


if __name__=="__main__":
    run_checks()
