"""Local bilingual HTML/CSS layout printed by Chromium. No model calls."""
import base64
from collections import Counter
import json
import os
from html import escape, unescape
from pathlib import Path
import re
import subprocess
import tempfile
from unicodedata import normalize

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
                        css_sanitizer=CSSSanitizer(allowed_css_properties=[
                            "color","font-size","font-weight","font-style","text-decoration"]),
                        strip=True)


def _ordered_labels(rows):
    """Keep all valid translations; use figure coordinates only for ordering."""
    if not isinstance(rows,list) or len(rows)>40:
        raise ValueError("invalid figure labels")
    ordered=[]
    positions={}
    for index,row in enumerate(rows):
        if (not isinstance(row,dict) or not isinstance(row.get("text"),str)
                or not 0<len(row["text"].strip())<=220
                or not re.search(r"[\u0621-\u064a]",row["text"])):
            raise ValueError("invalid figure label text")
        box=row.get("box")
        valid=(isinstance(box,list) and len(box)==4 and all(type(v) is int and 0<=v<=1000 for v in box)
               and box[0]<box[2] and box[1]<box[3] and (box[2]-box[0])*(box[3]-box[1])<=350000)
        text=row["text"].strip()
        if valid:
            position=tuple(box)
            if position in positions:
                if positions[position]!=text:
                    raise ValueError("conflicting figure labels")
                continue
            positions[position]=text
        ordered.append((valid,box[1] if valid else 0,box[0] if valid else 0,index,text))
    # Unknown locations stay in their original response order after located labels.
    return [v[4] for v in sorted(ordered,key=lambda v:(not v[0],v[1],v[2],v[3]))]


def _figure_labels(part, page_number):
    labels={}
    for match in _IMG.finditer(part):
        attrs={v[1].lower():unescape(v[2] if v[2] is not None else v[3]) for v in _ATTR.finditer(match[0])}
        ref=re.fullmatch(FIGURE,attrs.get("src",""),re.I)
        if not ref or int(ref[1])!=page_number:
            continue
        number=int(ref[2])
        if "data-academic-ar-labels" not in attrs:
            raise TranslationCheck("image_missing",(page_number,))
        if number in labels:
            raise TranslationCheck("image_missing",(page_number,))
        try:
            labels[number]=_ordered_labels(json.loads(attrs.get("data-academic-ar-labels","[]")))
        except (ValueError,TypeError):
            raise TranslationCheck("image_missing",(page_number,)) from None
    return labels


def _caption(labels):
    labels=list(labels)
    if not labels:
        return ""
    return ('<div class="figure-caption" dir="rtl"><p>تسميات الشكل</p><ul>'+
            "".join("<li>"+escape(t)+"</li>" for t in labels)+"</ul></div>")


def _span_rows(page):
    flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    return [line["spans"] for block in page.get_text("rawdict",flags=flags)["blocks"]
            for line in block.get("lines",())]


def _span_css(span):
    flags=span["flags"]
    font=span.get("font","").lower()
    family=("monospace" if flags&8 else "Georgia,serif" if flags&4 else "Arial,sans-serif")
    size=max(5,min(72,float(span["size"])))
    return (f"font-family:{family};font-size:{size:.2f}pt;color:#{span['color']&0xffffff:06x};"
            f"font-weight:{'bold' if flags&16 else 'normal'};"
            f"font-style:{'italic' if flags&2 else 'normal'}")


def _source_text(page, rect, text, rows=None):
    """Render original spans individually, retaining emphasis, colors and markers."""
    rows=_span_rows(page) if rows is None else rows
    lines=[]
    chosen=[]
    for spans in rows:
        fragments=[]
        for span in spans:
            chars=[c for c in span["chars"] if rect.contains(pdf.Point(
                (c["bbox"][0]+c["bbox"][2])/2,(c["bbox"][1]+c["bbox"][3])/2))]
            value="".join(c["c"] for c in chars)
            if value:
                fragments.append((span,value))
        if fragments:
            lines.append(fragments)
            chosen.extend(span for span,value in fragments if value.strip())
    if not chosen:
        return _clip_image(page.parent,page.number,rect)
    extracted=" ".join("".join(value for _,value in line) for line in lines)
    compact=lambda value:re.sub(r"\s+","",value)
    # A clipping rectangle can include an adjacent column or partial glyphs.
    # Preserve the original clip when text cannot be matched unambiguously.
    if compact(extracted)!=compact(text):
        if _verbatim_source(text) or any("symbol" in s.get("font","").lower() for s in chosen):
            return _clip_image(page.parent,page.number,rect)
        main=max(chosen,key=lambda s:len(s["chars"]))
        return ('<div class="english" dir="ltr" style="'+_span_css(main)+'">'+
                escape(text).replace("\n","<br>")+"</div>")
    rendered=[]
    for fragments in lines:
        base=max((span for span,value in fragments if value.strip()),
                 key=lambda span:span["size"],default=None)
        baseline=base.get("origin",(0,0))[1] if base else 0
        pieces=[]
        for span,value in fragments:
            symbol_font="symbol" in span.get("font","").lower()
            if symbol_font or any(0xe000<=ord(c)<=0xf8ff for c in value):
                # Common PDF Symbol-font bullet. Do not guess other glyphs.
                if all(c.isspace() or c in "\uf0b7\u00b7\u2022" for c in value):
                    value=value.replace("\uf0b7","•").replace("\u00b7","•")
                else:
                    return _clip_image(page.parent,page.number,rect)
            origin=span.get("origin",(0,baseline))[1]
            small=base and span["size"]<base["size"]*.88
            tag=("sup" if span["flags"]&1 or (small and origin<baseline-base["size"]*.13)
                 else "sub" if small and origin>baseline+base["size"]*.13 else None)
            part=escape(value)
            if tag:
                part="<"+tag+">"+part+"</"+tag+">"
            pieces.append('<span style="'+_span_css(span)+'">'+part+"</span>")
        rendered.append("".join(pieces))
    return '<div class="english" dir="ltr">'+" ".join(rendered)+"</div>"


def _blank(page):
    if page.get_text().strip() or page.get_image_info() or page.get_drawings():
        return False
    pix=page.get_pixmap(matrix=pdf.Matrix(.15,.15),colorspace=pdf.csGRAY,alpha=False)
    return bool(pix.samples) and min(pix.samples)>=250



def _join_list_markers(items):
    """Keep a separately stored PDF list marker with its following item."""
    result=[]
    i=0
    while i<len(items):
        item=items[i]
        marker=item.get("source_text","").strip()
        if (re.fullmatch(r"(?:[•●▪◦‣\-–—]|\d{1,3}[.)])",marker) and i+1<len(items)):
            following=items[i+1]
            a,b=item["rect"],following["rect"]
            same_line=abs((a.y0+a.y1-b.y0-b.y1)/2)<=max(a.height,b.height)*.55
            next_line=0<=b.y0-a.y1<=max(12,a.height*.8)
            if (following.get("source_text") and _text(following["arabic"]).strip()
                    and b.x0>=a.x0 and (same_line or next_line)):
                result.append({"rect":a|b,"english":'<div class="list-line">'+
                               item["english"]+following["english"]+"</div>",
                               "arabic":following["arabic"],
                               "source_text":marker+" "+following["source_text"]})
                i+=2
                continue
        result.append(item)
        i+=1
    return result


def _page_html(source, i, part, figures):
    page=source[i]
    _,bands,blocks=_document_layout(page)
    labels=_figure_labels(part,i+1)
    source_rows=_span_rows(page)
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
        items.append({"rect":rect,"english":_source_text(page,rect,text,source_rows),"arabic":arabic,"source_text":text})
    for art in artwork:
        items.append({"rect":art["rect"],"english":_clip_image(source,i,art["rect"]),
                      "arabic":_caption(art["labels"])})
    # Overlapping columns or complex source geometry are safer as a whole
    # original page followed by its translations, in the original pair order.
    ordered=_join_list_markers(sorted(items,key=lambda v:(v["rect"].y0,v["rect"].x0)))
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
body {margin:0;color:#000;font-family:Arial, sans-serif}
.source-page + .source-page {break-before:page}
.pair {margin:0 0 9pt;break-inside:avoid}
.english {line-height:1.32;white-space:pre-wrap;overflow-wrap:break-word}
.list-line {display:flex;align-items:baseline;gap:4pt}
.list-line .english:last-child {min-width:0}
.arabic,.figure-caption {font-family:BookArabic,Arial,sans-serif;line-height:1.55;
  direction:rtl;text-align:right;background:none;border:0;padding:0;margin:2pt 0 0;
  overflow-wrap:break-word}
.arabic p,.figure-caption p {margin:0;padding:0}
.figure-caption {font-size:11pt}
.figure-caption ul {margin:2pt 0 0;padding-inline-start:16pt}
.figure-caption li {margin:0;padding:0}
.source-art {display:block;max-width:100%;max-height:230mm;height:auto;object-fit:contain;margin:3pt auto}
"""
    csp="default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'"
    return ('<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+
            csp+'"><style>'+css+'</style></head><body>'+''.join(sections)+'</body></html>')


def _arabic_counts(text):
    # Chrome may emit Arabic presentation forms or reverse visual order.
    return Counter(c for c in normalize("NFKC",text) if "\u0621"<=c<="\u064a")


def _check_printed_arabic(document, printed):
    expected=_arabic_counts(document)
    actual=_arabic_counts(" ".join(page.get_text() for page in printed))
    missing=sum((expected-actual).values())
    if expected and missing>=max(5,round(sum(expected.values())*.10)):
        raise ValueError("bilingual PDF Arabic text incomplete")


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
            _check_printed_arabic(document,check)
        Path(destination).write_bytes(output.read_bytes())
