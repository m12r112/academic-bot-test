from collections import Counter
from pathlib import Path
import html
import re

import pymupdf as pdf
from docx import Document
from docx.oxml import OxmlElement

ROOT = Path(__file__).resolve().parent

def slide_layout(doc):
    if not len(doc):
        return False
    w,h=doc[0].rect.width,doc[0].rect.height
    return 1.70<=w/h<=1.85 and all(
        abs(p.rect.width-w)<2 and abs(p.rect.height-h)<2 for p in doc)


def slide_copy_layout(doc):
    """Recognize uniform standard widescreen, 16:10 and classic 4:3 slides.
    Landscape A4/Letter are deliberately excluded.
    """
    if not len(doc):
        return False
    w,h=doc[0].rect.width,doc[0].rect.height
    return h>0 and any(abs(w/h-r)<.035 for r in (16/9,16/10,4/3)) and all(
        abs(p.rect.width-w)<2 and abs(p.rect.height-h)<2 for p in doc)

def is_slide_copy_pdf(path):
    with pdf.open(path) as doc:
        return slide_copy_layout(doc)

def mixed_rebuilt(doc):
    return bool(doc and ((doc.metadata or {}).get("keywords") or "").startswith("academic-ocr-rebuilt:"))


def is_reconstructed_page(page):
    """Only pages rebuilt by mixed-document OCR use the new layout rules."""
    doc=page.parent
    words=((doc.metadata or {}).get("keywords") or "") if doc else ""
    prefix="academic-ocr-rebuilt:"
    return bool(words.startswith(prefix) and str(page.number+1) in words[len(prefix):].split(","))


def is_ocr_processed_page(page):
    """Recognize page IDs explicitly completed by either OCR output path."""
    doc=page.parent
    words=((doc.metadata or {}).get("keywords") or "") if doc else ""
    page_id=str(page.number+1)
    for prefix in ("academic-ocr-rebuilt:","academic-ocr-processed:"):
        for match in re.finditer(r"(?:^|\s)"+re.escape(prefix)+r"([0-9,]+)",words):
            if page_id in match.group(1).split(","):
                return True
    return False


def is_slide_pdf(path):
    with pdf.open(path) as doc:
        return slide_layout(doc)


def repeated_slide_art(doc):
    by_page=[]
    for page in doc:
        item=None
        if any(t["type"] in (0,1) and t["opacity"]>.1 for t in page.get_texttrace()):
            for im in page.get_image_info(xrefs=True):
                r=pdf.Rect(im["bbox"])
                if im["xref"] and (r&page.rect).get_area()>=.92*page.rect.get_area():
                    item=(im["xref"],tuple(r))
                    break
        by_page.append(item)
    count=Counter(item for item in by_page if item)
    return {i:item for i,item in enumerate(by_page) if item and count[item]>=2}


def scan_pages(path):
    with pdf.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or len(doc) < 1:
            raise ValueError("الملف يجب أن يكون PDF غير مشفّر ويحتوي على صفحة واحدة على الأقل.")
        scanned = []
        artwork = repeated_slide_art(doc) if slide_layout(doc) else {}
        for i, page in enumerate(doc):
            # A page carrying our explicit reconstruction marker has already
            # passed through OCR, even when its diagram-heavy layout contains
            # little extractable prose and a large page image.
            if is_ocr_processed_page(page):
                continue
            text=page.get_text()
            letters = sum(c.isalnum() for c in text)
            if i in artwork and sum(c.isalpha() for c in text)>=10:
                continue
            largest_image = max((pdf.Rect(info["bbox"]).get_area() for info in page.get_image_info()), default=0)
            hidden_ocr_letters=sum(
                sum(chr(char[0]).isalnum() for char in span.get("chars",()))
                for span in page.get_texttrace() if span.get("opacity",1)<=.01)
            if hidden_ocr_letters>=3:
                continue
            if (letters == 0 and largest_image > 0) or (letters < 60 and largest_image > page.rect.get_area() * .45):
                scanned.append(i)
        return len(doc), scanned

def page_bytes(doc, number):
    with pdf.open() as single:
        single.insert_pdf(doc, from_page=number, to_page=number)
        return single.tobytes()

def add_search_layer(page, lines):
    inserted = 0
    for line in lines:
        text = str(line["text"]).strip()
        b = line["box"]
        if not text or len(b) != 4:
            continue
        x0, y0, x1, y1 = [min(1000., max(0., float(v))) for v in b]
        if x1 <= x0 or y1 <= y0:
            continue
        r = page.rect
        visual_rect = pdf.Rect(r.width*x0/1000, r.height*y0/1000,
                               r.width*x1/1000, r.height*y1/1000)
        rect = visual_rect * page.derotation_matrix
        spare, _ = page.insert_htmlbox(rect, html.escape(text), css="* {font-size: 10pt;}", opacity=0, rotate=page.rotation)
        if spare >= 0:
            inserted += 1
    return inserted

def save_translation(parts, path):
    if path.suffix.lower() == ".docx":
        doc = Document()
        for i, content in enumerate(parts, 1):
            doc.add_heading(f"الصفحة الأصلية {i}", level=2)
            for line in content.splitlines():
                p = doc.add_paragraph(line)
                if re.match(r"^[^\w]*[\u0600-\u06ff]", line):
                    p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        doc.save(path)
        return
    with pdf.open() as doc:
        for i, content in enumerate(parts, 1):
            story = pdf.Story(
                f"<h3>الصفحة الأصلية {i}</h3>" + "".join(
                    '<p dir="' + ("rtl" if re.match(r"^[^\w]*[\u0600-\u06ff]", line) else "ltr") +
                    '">' + html.escape(line) + "</p>" for line in content.splitlines()),
                user_css="body {font-size: 11pt;} p {margin: 4pt 0;}")
            from io import BytesIO
            stream = BytesIO()
            writer = pdf.DocumentWriter(stream)
            canvas = pdf.paper_rect("a4")
            def rectfn(number, filled):
                return canvas, canvas + (42, 42, -42, -42), None
            story.write(writer, rectfn)
            writer.close()
            with pdf.open(stream=stream.getvalue(), filetype="pdf") as section:
                doc.insert_pdf(section)
        doc.save(path)


