"""Offline regressions for bilingual typography and source highlighting."""
from unicodedata import normalize
import pymupdf as pdf
from arabic_style import font_css, styled_paragraph
from pdf_typography import clean_arabic, highlights, source_prose, highlight_for_rect, highlight_translation, insert_pair


def run_checks():
    assert clean_arabic("\u200fمرحبا\u202c")=="مرحبا"
    assert "\u200f" not in styled_paragraph("\u200fمرحبا",(0,12,False,False,False,0),[])
    with pdf.open() as doc:
        page=doc.new_page(width=595,height=842)
        page.draw_rect(pdf.Rect(50,80,300,100),color=None,fill=(1,1,0))
        page.insert_text((54,95),"Water reacts with acid.",fontsize=12)
        rect=pdf.Rect(48,78,305,103)
        assert highlights(page)
        english,color=source_prose(page,rect,"Water reacts with acid.")
        assert english and color=="#ffff00", (english,color)
        assert "text-align:justify" in english
        assert highlight_for_rect(page,rect)=="#ffff00"
        arabic=highlight_translation('<p dir="rtl">يتفاعل الماء مع الحمض.</p>',color)
        assert "#ffff00" in arabic
        assert source_prose(page,rect,"Different text")[0] is None
    from pdf_preservation import _pair_story
    archive=pdf.Archive()
    first=font_css(archive)
    second=font_css(archive)
    assert first and first==second, "font definitions must survive reuse"
    with pdf.open() as out:
        page=out.new_page(width=595,height=842)
        fragment=highlight_translation('<p dir="rtl">يتفاعل الماء مع الحمض.</p>',"#ffff00")
        spare,_=insert_pair(page,pdf.Rect(40,40,550,200),fragment,_pair_story(fragment,archive))
        assert spare>=0
        assert any(d.get("fill")== (1.,1.,0.) for d in page.get_drawings())
        text=normalize("NFKC",page.get_text())
        assert any("\u0621"<=c<="\u064a" for c in text),text
        assert "\ufffd" not in text and "□" not in text,text
    print("BILINGUAL_TYPOGRAPHY_AND_HIGHLIGHT_PASS")


if __name__=="__main__":
    run_checks()
