"""Regression checks for source-anchored figure labels and safe page flow."""
from unicodedata import normalize
import re
import pymupdf as pdf
from pdf_figure_labels import annotated_figure
from pdf_preservation import _pair_story, _prose_flow


def run_checks():
    archive=pdf.Archive()
    with pdf.open() as doc:
        page=doc.new_page(width=595,height=842)
        page.insert_text((70,90),"First statement about the subject.",fontsize=12)
        page.draw_rect(pdf.Rect(80,170,440,340),color=(0,0,0),width=1)
        page.insert_text((100,200),"Left label",fontsize=12)
        page.insert_text((320,290),"Right label",fontsize=12)
        page.insert_text((70,400),"Another statement about the subject.",fontsize=12)
        rect=pdf.Rect(80,170,440,340)
        rows=[{"box":[45,90,220,220],"text":"التسمية اليسرى"},
              {"box":[660,620,860,760],"text":"التسمية اليمنى"}]
        panel=annotated_figure(page,rect,rows,archive,_pair_story)
        assert panel and panel.startswith(b"%PDF")
        with pdf.open(stream=panel,filetype="pdf") as output:
            text=normalize("NFKC",output[0].get_text())
            assert "Left label" in text and "Right label" in text
            assert len(re.findall(r"[\u0621-\u064a]",text))>=12,text
        assert annotated_figure(page,rect,[{"text":"درجة الحرارة"}],archive,_pair_story) is None
    # A document with a separate image may flow if every graphic is accounted for.
    with pdf.open() as art,pdf.open() as doc:
        a=art.new_page(width=240,height=80)
        a.draw_line((10,10),(230,70),color=(0,0,0),width=2)
        image=a.get_pixmap().tobytes("png")
        page=doc.new_page(width=595,height=842)
        page.insert_text((70,100),"An academic paragraph about thermal energy.",fontsize=12)
        figure=pdf.Rect(80,180,320,260)
        page.insert_image(figure,stream=image)
        page.insert_text((70,340),"A separate statement for the reader.",fontsize=12)
        assert _prose_flow(page,[figure])
        assert not _prose_flow(page,[]), "unaccounted artwork must not be dropped"
    print("FIGURE_ANCHORED_LABELS_AND_DOCUMENT_FLOW_PASS")


if __name__=="__main__":
    run_checks()
