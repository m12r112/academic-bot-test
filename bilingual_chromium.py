"""Local bilingual HTML/CSS layout printed by Chromium. No model calls."""
import base64
import json
import os
from html import escape, unescape
from pathlib import Path
import re
import subprocess
import tempfile

import bleach
from bleach.css_sanitizer import CSSSanitizer
import pymupdf as pdf

from html_translation import _parts, _text, FIGURE
from ocr_html_chromium import _browser
from pdf_preservation import (
    _ATTR, _IMG, _PAIR_RE, _canonical_articles, _check_sections,
    _closing, _document_figures, _document_layout, _framed_vector_regions,
    _verbatim_source, slide_originals, TranslationCheck,
)
from bilingual_vector_regions import diagram_regions


def _data(mime, data):
    return "data:"+mime+";base64,"+base64.b64encode(data).decode("ascii")


def _clip_image(source, number, rect):
    """Export a source region as vector artwork where reasonably compact."""
    page=source[number]
    r=(pdf.Rect(rect)+pdf.Rect(-1,-1,1,1)) & page.rect
    if r.is_empty or r.width<1 or r.height<1:
        raise ValueError("invalid source clip")
    try:
        with pdf.open() as clip:
            target=clip.new_page(width=r.width,height=r.height)
            target.show_pdf_page(target.rect,source,number,clip=r)
            svg=target.get_svg_image(text_as_path=True).encode("utf-8")
        if len(svg)<=160000:
            uri=_data("image/svg+xml",svg)
        else:
            raise ValueError("large SVG")
    except (ValueError,RuntimeError):
        scale=min(3,2400/max(r.width,r.height))
        uri=_data("image/png",page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=r,alpha=False).tobytes("png"))
    return (f'<img class="source-art" alt="" src="{uri}" '
            f'style="width:{r.width:.2f}pt;aspect-ratio:{r.width:.3f}/{r.height:.3f}">')


def _arabic_markup(fragment):
    fragment=_IMG.sub("",fragment)
    return bleach.clean(fragment,tags=["p","span","b","strong","i","em","sub","sup","br"],
                        attributes={"span":["style"],"p":["style"],"strong":["style"],"b":["style"]},
                        css_sanitizer=CSSSanitizer(allowed_css_properties=["color","font-weight","font-style","text-decoration"]),
                        strip=True)


def _figure_labels(part, page_number):
    labels={}
    for match in _IMG.finditer(part):
        attrs={v[1].lower():unescape(v[2] if v[2] is not None else v[3]) for v in _ATTR.finditer(match[0])}
        ref=re.fullmatch(FIGURE,attrs.get("src",""),re.I)
        if not ref or int(ref[1])!=page_number:
            continue
        try:
            rows=json.loads(attrs.get("data-academic-ar-labels","[]"))
        except ValueError:
            continue
        if isinstance(rows,list):
            labels[int(ref[2])]=[x["text"] for x in rows if isinstance(x,dict) and isinstance(x.get("text"),str)]
    return labels


def _caption(labels):
    return "".join('<p class="figure-label">'+escape(t)+'</p>' for t in labels)


def _source_text(page, rect, text):
    # Keep original scientific typography as a source clip when spans use
    # superscripts, subscripts, mixed sizes, or symbol fonts.
    spans=[s for b in page.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"]
           for line in b.get("lines",()) for s in line["spans"]
           if s["text"].strip() and (pdf.Rect(s["bbox"])&rect).get_area()>.6*pdf.Rect(s["bbox"]).get_area()]
    sizes=[s["size"] for s in spans]
    # Simple scientific notation must remain real PDF text. Only use a
    # source clip for typography that cannot be represented safely as text.
    if (not spans or any(s["flags"] & 1 or "symbol" in s["font"].lower() for s in spans)
            or (sizes and max(sizes)-min(sizes)>2.5)):
        return _clip_image(page.parent,page.number,rect)
    main=max(spans,key=lambda s:len(s["text"]))
    size=max(9,min(20,main["size"]))
    weight="bold" if main["flags"] & 16 else "normal"
    style="italic" if main["flags"] & 2 else "normal"
    color=f'#{main["color"]:06x}'
    kind=" scientific" if _verbatim_source(text) else ""
    return (f'<div class="english{kind}" dir="ltr" style="font-size:{size:.1f}pt;'
            f'font-weight:{weight};font-style:{style};color:{color}">'+escape(text).replace("\n","<br>")+"</div>")


def _blank(page):
    if page.get_text().strip() or page.get_image_info() or page.get_drawings():
        return False
    pix=page.get_pixmap(matrix=pdf.Matrix(.15,.15),colorspace=pdf.csGRAY,alpha=False)
    return bool(pix.samples) and min(pix.samples)>=250


def _page_html(source, i, part, figures):
    page=source[i]
    _,bands,blocks=_document_layout(page)
    labels=_figure_labels(part,i+1)
    pairs=list(_PAIR_RE.finditer(_canonical_articles(part)))
    if [(int(m[1]),int(m[2])) for m in pairs]!=[(a,b) for a,b,_ in blocks]:
        raise TranslationCheck("content_missing",(i+1,))
    vectors=_framed_vector_regions(page)
    vectors+=diagram_regions(page,(*vectors,*figures))
    artwork=[{"rect":r,"labels":[],"kind":"diagram"} for r in vectors]
    artwork.extend({"rect":r,"labels":list(labels.get(k,())),"kind":"diagram"}
                   for k,r in enumerate(figures,1))
    items=[]
    complex_page=False
    for (a,b,text),match in zip(blocks,pairs):
        rect=pdf.Rect(bands[a-1][0])
        for box,_ in bands[a:b]:
            rect|=box
        arabic=_arabic_markup(match[3])
        touching=[v for v in artwork if (rect&v["rect"]).get_area()>.12*min(rect.get_area(),v["rect"].get_area())]
        if touching:
            if len(touching)==1 and (rect&touching[0]["rect"]).get_area()>=.86*rect.get_area():
                if _text(arabic).strip():
                    touching[0]["labels"].append(_text(arabic))
                continue
            complex_page=True
        items.append({"rect":rect,"english":_source_text(page,rect,text),"arabic":arabic})
    for art in artwork:
        items.append({"rect":art["rect"],"english":_clip_image(source,i,art["rect"]),
                      "arabic":_caption(art["labels"])})
    # Overlapping columns or complex source geometry are safer as a whole
    # original page followed by its translations, in the original pair order.
    ordered=sorted(items,key=lambda v:(v["rect"].y0,v["rect"].x0))
    if any(a["rect"].y1>b["rect"].y0+3 and
           (a["rect"]&b["rect"]).get_area()<.2*min(a["rect"].get_area(),b["rect"].get_area())
           for a,b in zip(ordered,ordered[1:])):
        complex_page=True
    if complex_page:
        return (_clip_image(source,i,page.rect)+"".join(
            '<div class="arabic" dir="rtl">'+_arabic_markup(m[3])+"</div>" for m in pairs
            if _text(_arabic_markup(m[3])).strip())+
            '<div class="arabic" dir="rtl">'+_caption(t for rows in labels.values() for t in rows)+"</div>")
    return "".join('<div class="pair">'+item["english"]+
                   ('<div class="arabic" dir="rtl" lang="ar">'+item["arabic"]+"</div>"
                    if item["arabic"] and _text(item["arabic"]).strip() else "")+"</div>"
                   for item in ordered)


def build_html(raw, source):
    parts,_=_parts(raw,len(source))
    bad=_check_sections(parts,source)
    if bad:
        raise TranslationCheck("content_missing",bad)
    cover,_=slide_originals(source)
    figures=_document_figures(source)
    end=len(source)
    while end>1 and _blank(source[end-1]):
        end-=1
    sections=[]
    for i in range(end):
        page=source[i]
        if (cover and i==0) or _closing(source,page):
            body=_clip_image(source,i,page.rect)
        elif not _document_layout(page)[2]:
            labels=_figure_labels(parts[i],i+1)
            body=_clip_image(source,i,page.rect)+'<div class="arabic" dir="rtl">'+_caption(
                t for rows in labels.values() for t in rows)+"</div>"
        else:
            body=_page_html(source,i,parts[i],figures.get(i,()))
        sections.append(f'<section class="source-page" data-source-page="{i+1}">{body}</section>')
    font_css=""
    for path in (Path("/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"),
                 Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
                 Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"arial.ttf"):
        if path.is_file():
            font_css="@font-face{font-family:BookArabic;src:url("+_data("font/ttf",path.read_bytes())+")}"
            break
    css=font_css+"""
@page {size:A4; margin:18mm 25mm}
* {box-sizing:border-box; print-color-adjust:exact; -webkit-print-color-adjust:exact}
body {margin:0;color:#182a39;font-family:Arial, sans-serif}
.source-page + .source-page {break-before:page}
.pair {margin:0 0 11pt;break-inside:avoid}
.english {line-height:1.32;white-space:normal}
.english.scientific {white-space:pre-wrap}
.arabic {font-family:BookArabic,Arial,sans-serif;font-size:13pt;line-height:1.65;
  direction:rtl;text-align:right;background:#f3f7fb;border-right:2.5pt solid #3975a5;
  padding:5pt 9pt;margin:5pt 0 0;overflow-wrap:break-word}
.arabic p,.figure-label {margin:0 0 3pt}
.source-art {display:block;max-width:100%;max-height:230mm;height:auto;object-fit:contain;margin:3pt auto}
"""
    csp="default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'"
    return ('<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+
            csp+'"><style>'+css+'</style></head><body>'+''.join(sections)+'</body></html>')


def render_bilingual_translation(raw, source_path, destination, count, *, original_path=None, strict_pairs=True):
    if os.environ.get("BILINGUAL_RENDERER","chromium").lower()=="legacy":
        from pdf_preservation import render_preserved_translation
        return render_preserved_translation(raw,source_path,destination,count,
                                            original_path=original_path,strict_pairs=strict_pairs)
    if original_path and Path(original_path).resolve()!=Path(source_path).resolve():
        raise ValueError("different original source not supported by HTML renderer")
    with pdf.open(source_path) as source:
        if len(source)!=count:
            raise ValueError("source page count changed")
        document=build_html(raw,source)
    with tempfile.TemporaryDirectory(prefix="academic-bilingual-") as td:
        folder=Path(td)
        html_file=folder/"book.html"
        output=folder/"book.pdf"
        html_file.write_text(document,encoding="utf-8")
        cmd=[str(_browser()),"--headless","--disable-gpu","--disable-background-networking",
             "--disable-extensions","--no-first-run","--no-default-browser-check","--no-pdf-header-footer",
             "--user-data-dir="+str(folder/"profile"),"--print-to-pdf="+str(output),html_file.as_uri()]
        result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              timeout=180,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.returncode or not output.is_file():
            raise ValueError("bilingual Chromium PDF print failed")
        with pdf.open(output) as check:
            if not len(check):
                raise ValueError("bilingual PDF is empty")
            if re.search(r"[\u0621-\u064a]",raw) and not any(
                    re.search(r"[\u0621-\u064a]",p.get_text()) for p in check):
                raise ValueError("bilingual PDF Arabic text missing")
        Path(destination).write_bytes(output.read_bytes())
