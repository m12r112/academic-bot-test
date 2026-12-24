"""Turn normalized Gemini output into editable text, tables and figure pairs."""
import html
from io import BytesIO
from pathlib import Path
import re

import pymupdf as pdf
from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Inches, RGBColor

def box(value):
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError("invalid normalized box")
    a = pdf.Rect(*(float(x) for x in value))
    if a.is_empty or not pdf.Rect(0,0,1000,1000).contains(a):
        raise ValueError("invalid normalized box")
    return a

def placed(page, normalized):
    b = box(normalized)
    r = page.rect
    return pdf.Rect(r.x0+b.x0*r.width/1000,r.y0+b.y0*r.height/1000,
                    r.x0+b.x1*r.width/1000,r.y0+b.y1*r.height/1000)

def visual_box(value):
    b = box(value)
    if b.get_area() >= 900000:
        raise ValueError("a visual must not be a whole page")
    return b

def build_ocr_page(source, review, clean, payload):
    lines, visuals = payload["lines"], payload["visuals"]
    if not lines and not visuals:
        raise ValueError("empty OCR")
    review.insert_pdf(source, from_page=payload["index"], to_page=payload["index"])
    p = review[-1]
    if p.rotation:
        p.remove_rotation()
    new = clean.new_page(width=p.rect.width,height=p.rect.height)
    for v in visuals:
        visual_box(v)
        r = placed(p,v)
        new.insert_image(r,pixmap=p.get_pixmap(matrix=pdf.Matrix(2,2),clip=r,alpha=False))
    for line in lines:
        text=line["text"].strip()
        if not text:
            continue
        r=placed(p,line["box"])
        font=max(4,min(12,r.height*.63))
        arg={"css":f"* {{font-size:{font}pt; margin:0;}}","scale_low":0}
        safe=html.escape(text)
        # Explicitly keep the underlying layout but expose editable text in clean PDF.
        for dest, opacity in ((p,0),(new,1)):
            if opacity and line.get("inside_visual",False):
                # A crop already shows this text. Add a searchable layer, not a duplicate.
                opacity=0
            left, _=dest.insert_htmlbox(r,safe,opacity=opacity,**arg)
            if left<0:
                raise ValueError("OCR line cannot be placed without clipping")
    return len(lines)

def _text(x):
    if not isinstance(x,str):
        raise ValueError("expected text")
    return x.strip()

def validate_translation(payload, count):
    pages=payload["pages"]
    if [p["page"] for p in pages] != list(range(1,count+1)):
        raise ValueError("translation incomplete: source pages missing or out of order")
    for p in pages:
        for b in p["blocks"]:
            kind=b["type"]
            if kind in ("paragraph","heading","list","equation"):
                if not _text(b["original"]) or (kind!="equation" and not _text(b["arabic"])):
                    raise ValueError("missing translated text")
            elif kind=="table":
                rows=b["rows"]
                n=len(rows[0]) if rows else 0
                if not n or any(len(row)!=n for row in rows):
                    raise ValueError("invalid table shape")
                for row in rows:
                    for cell in row:
                        _text(cell["original"]); _text(cell["arabic"])
            elif kind=="figure":
                visual_box(b["box"])
                for label in b.get("labels",[]):
                    box(label["box"]); _text(label["arabic"])
            else:
                raise ValueError("unknown block type")
    if not any(p["blocks"] for p in pages):
        raise ValueError("empty document translation")
    for note in payload.get("notes",[]):
        _text(note)
    return pages

def _images(source, block, folder, key):
    if source.rotation:
        source.remove_rotation()
    area=placed(source,block["box"])
    original=folder/f"{key}-original.png"
    localized=folder/f"{key}-arabic.png"
    source.get_pixmap(matrix=pdf.Matrix(2,2),clip=area,alpha=False).save(original)
    labels=block.get("labels",[])
    if not labels:
        return original,None,bool(block.get("translation_needed",False))
    with pdf.open() as doc:
        p=doc.new_page(width=area.width,height=area.height)
        p.insert_image(p.rect,filename=str(original))
        # Replace only English label bounds. Keep numbers, formulae and artwork outside boxes untouched.
        for label in labels:
            label_text=label["arabic"].strip()
            if not label_text:
                return original,None,True
            r=placed(p,label["box"])
            if r.height<4 or r.width<8 or r.get_area()>p.rect.get_area()*.25:
                return original,None,True
            sample=p.get_pixmap(clip=r,alpha=False)
            corners=[sample.pixel(x,y) for x,y in [(0,0),(sample.width-1,0),(0,sample.height-1),(sample.width-1,sample.height-1)]]
            # Avoid painting over a nonuniform background, lines or plot regions.
            if any(max(v)-min(v)>25 for v in zip(*corners)):
                return original,None,True
            bg=tuple(sum(v)/(4*255) for v in zip(*corners))
            fg="#111111" if sum(bg)>1.35 else "#ffffff"
            p.draw_rect(r,fill=bg,color=None,overlay=True)
            size=max(4,min(15,r.height*.62))
            spare,scale=p.insert_htmlbox(r,"<div dir='rtl'>"+html.escape(label_text)+"</div>",
                    css=f"* {{font-size:{size}pt; color:{fg}; margin:0;}}",scale_low=.75)
            if spare<0:
                return original,None,True
        p.get_pixmap(matrix=pdf.Matrix(2,2),alpha=False).save(localized)
    return original,localized,False

def _color(v):
    return v if isinstance(v,str) and re.fullmatch(r"#[0-9a-fA-F]{6}",v) else None

def _paragraph(doc, txt, rtl=False, color=None):
    p=doc.add_paragraph()
    if rtl:
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    run=p.add_run(txt)
    if color:
        run.font.color.rgb=RGBColor.from_string(color[1:])
    return p

def render_translation(payload, source_path, path):
    word=path.suffix.lower()==".docx"
    doc=Document() if word else None
    html_pages=[]
    notes=list(payload.get("notes",[]))
    with pdf.open(source_path) as source:
        pages=validate_translation(payload,len(source))
        for p in pages:
            number=p["page"]
            if word:
                doc.add_heading(f"الصفحة الأصلية {number}",level=2)
            h=[f"<h3>الصفحة الأصلية {number}</h3>"]
            for index,b in enumerate(p["blocks"]):
                kind=b["type"]
                color=_color(b.get("color"))
                if kind=="figure":
                    a,z,failed=_images(source[number-1],b,path.parent,f"figure-{number}-{index}")
                    for image in (a,z):
                        if image is None:
                            continue
                        with pdf.open(image) as f:
                            r=f[0].rect
                        width=min(6,7*r.width/r.height)
                        if word:
                            doc.add_picture(str(image),width=Inches(width))
                        else:
                            h.append(f'<p><img src="{image.name}" width="{int(width*72)}"></p>')
                    if failed:
                        notes.append(f"صفحة {number}: عنصر بصري يحتاج مراجعة يدوية للترجمة.")
                    continue
                if kind=="table":
                    rows=b["rows"]
                    if word:
                        table=doc.add_table(rows=len(rows),cols=len(rows[0]))
                        table.style="Table Grid"
                    h.append("<table>")
                    for ri,row in enumerate(rows):
                        h.append("<tr>")
                        for ci,cell in enumerate(row):
                            en,ar=cell["original"],cell["arabic"]
                            if word:
                                c=table.cell(ri,ci)
                                c.text=en
                                if ar and ar!=en:
                                    q=c.add_paragraph(ar)
                                    q._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
                            h.append("<td>"+html.escape(en)+("<br><span dir='rtl'>"+html.escape(ar)+"</span>" if ar and ar!=en else "")+"</td>")
                        h.append("</tr>")
                    h.append("</table>")
                    continue
                en=b["original"]
                ar="" if kind=="equation" else b["arabic"]
                if word:
                    _paragraph(doc,en,color=color)
                    if ar:
                        _paragraph(doc,ar,True,color)
                style=f' style="color:{color}"' if color else ""
                h.append(f"<p{style}>{html.escape(en).replace(chr(10),'<br>')}</p>")
                if ar:
                    h.append(f"<p dir='rtl'{style}>{html.escape(ar).replace(chr(10),'<br>')}</p>")
            html_pages.append("".join(h))
    if notes:
        if word:
            doc.add_heading("ملاحظات للمراجعة",level=2)
            for note in notes:
                _paragraph(doc,note,True)
        html_pages.append("<h3>ملاحظات للمراجعة</h3>"+"".join("<p dir='rtl'>"+html.escape(n)+"</p>" for n in notes))
    if word:
        doc.save(path)
    else:
        with pdf.open() as result:
            arch=pdf.Archive(str(path.parent))
            for page_html in html_pages:
                stream=BytesIO()
                w=pdf.DocumentWriter(stream)
                canvas=pdf.paper_rect("a4")
                story=pdf.Story(page_html,archive=arch,user_css="body {font-size:11pt;} p {margin:4pt 0;} td {border:1px solid #aaa;padding:3pt;}")
                story.write(w,lambda number,filled:(canvas,canvas+(42,42,-42,-42),None))
                w.close()
                with pdf.open(stream=stream.getvalue(),filetype="pdf") as section:
                    result.insert_pdf(section)
            result.save(path)