"""Offline regression checks for locally unanchorable figure labels."""
import json
from html import escape
import re

import pymupdf as pdf
from pdf_preservation import _figure_additions, _render_figure_only, TranslationCheck


def run_checks():
    with pdf.open() as source,pdf.open() as out:
        page=source.new_page(width=595,height=842)
        rect=pdf.Rect(100,100,350,250)
        page.draw_rect(rect,color=(0,0,0),width=2)
        page.draw_line((150,180),(200,140),color=(0,0,0),width=2)
        raw=json.dumps([{"text":"درجة الحرارة","box":[0,0,0,0]}],ensure_ascii=False)
        tag='<img src="academic-figure-1-1" data-academic-ar-labels="'+escape(raw,quote=True)+'">'
        remaining,figures=_figure_additions(tag,page,[rect])
        assert not remaining and len(figures)==1
        assert figures[0][1] is None and figures[0][2]==("درجة الحرارة",)
        _render_figure_only(out,source,page,page,tag,pdf.Archive(),[rect])
        assert len(out)>=1
        assert re.search(r"[\u0621-\u064a]"," ".join(p.get_text() for p in out))
        bad=json.dumps([{"text":"درجة الحرارة"},{"text":"untranslated"}],ensure_ascii=False)
        bad_tag='<img src="academic-figure-1-1" data-academic-ar-labels="'+escape(bad,quote=True)+'">'
        try:
            _figure_additions(bad_tag,page,[rect])
        except TranslationCheck as error:
            assert str(error)=="content_missing"
        else:
            raise AssertionError("Invalid label text was silently accepted")
    print("FIGURE_LABEL_LOCAL_CAPTION_PASS")


if __name__=="__main__":
    run_checks()
