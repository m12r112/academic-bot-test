"""Offline regression checks for bilingual HTML/Chromium output."""
import json
from pathlib import Path
import tempfile

import pymupdf as pdf
from bilingual_chromium import build_html, render_bilingual_translation, _source_text, _ordered_labels, _arabic_counts
from bilingual_vector_regions import diagram_regions
from pdf_preservation import _document_layout, _verbatim_source, document_reply_html


def run_checks():
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        with pdf.open() as source:
            page=source.new_page(width=595,height=842)
            page.insert_text((72,100),"Water boils at a fixed temperature.",fontsize=12)
            page.insert_text((72,140),"PV = nRT",fontsize=12)
            assert "PV = nRT" in _source_text(page,pdf.Rect(70,125,180,145),"PV = nRT")
            page.draw_line((190,230),(210,210))
            page.draw_line((210,210),(230,230))
            page.draw_line((230,230),(210,250))
            page.draw_line((210,250),(190,230))
            assert diagram_regions(page), "connected diagonal strokes were not grouped"
            assert _ordered_labels([
                {"text":"الثاني","box":[500,500,600,550]},
                {"text":"الأول","box":[100,100,200,150]},
                {"text":"غير محدد","box":[0,0,0,0]}])==["الأول","الثاني","غير محدد"]
            assert _arabic_counts("\ufefb") == _arabic_counts("لا")
            try:
                _ordered_labels([{"text":"أ","box":[1,1,20,20]},
                                 {"text":"ب","box":[1,1,20,20]}])
            except ValueError:
                pass
            else:
                raise AssertionError("Conflicting figure labels accepted")
            try:
                _ordered_labels([{"text":"untranslated","box":[0,0,10,10]}])
            except ValueError:
                pass
            else:
                raise AssertionError("Untranslated figure label accepted")

            source.new_page(width=595,height=842)
            source.save(root/"source.pdf")
        with pdf.open(root/"source.pdf") as source:
            pages={}
            for i,page in enumerate(source,1):
                blocks=_document_layout(page)[2]
                pages[str(i)]={"text":{str(k):"يغلي الماء عند درجة حرارة ثابتة."
                                     for k,(_,_,text) in enumerate(blocks,1)
                                     if not _verbatim_source(text)},"figures":{}}
            raw=document_reply_html(json.dumps({"pages":pages},ensure_ascii=False),source)
            html=build_html(raw,source)
            assert 'data-source-page="1"' in html
            assert 'data-source-page="2"' not in html, "trailing blank retained"
            assert "source-art" in html
            assert "background:#f3f7fb" not in html
            assert "border-right:2.5pt" not in html
        render_bilingual_translation(raw,root/"source.pdf",root/"out.pdf",2)
        with pdf.open(root/"out.pdf") as output:
            text=" ".join(page.get_text() for page in output)
            assert "Water" in text
            assert "PV = nRT" in text
            assert any("\u0621"<=c<="\u064a" for c in text)
        print("BILINGUAL_CHROMIUM_PASS")


if __name__=="__main__":
    run_checks()
