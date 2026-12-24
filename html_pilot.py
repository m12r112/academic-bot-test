"""Owner-only pilot: one model-designed HTML document, then browser print."""
from base64 import b64encode
from pathlib import Path
import re
from html import unescape
import time
from unicodedata import normalize

import pymupdf as pdf

MODEL = "gemini-helium"
MODEL_END = "ACADEMIC_HTML_COMPLETE"
EQUATION = "Q = m c dT"
ASSET = "academic-asset-heat-flow"
LABELS = ("Heat transfer", "Material", "Copper", "Aluminium", "273 K",
          "401 W/(m K)", "237 W/(m K)", EQUATION)
SHAPE_LABELS = ("Heat inlet", "Thermal equilibrium")


class PilotFailure(ValueError):
    pass


def _plain(text):
    return " ".join(normalize("NFKC",text).translate(dict.fromkeys(
        map(ord,"\u200e\u200f\u200b\u202a\u202b\u202c\u2066\u2067\u2068\u2069"))).split())


def _missing(text):
    text=_plain(text)
    if not all(x in text for x in LABELS[:-3]+SHAPE_LABELS+("Heat flows.",)):
        return True
    compact=re.sub(r"\s+","",text)
    return any(re.sub(r"\s+","",expected) not in compact for expected in LABELS[-3:])

PROMPT = """
Translate the whole attached one-page synthetic scientific document into a single
bilingual English/Arabic HTML fragment. You design the layout; it will be printed
as-is. Keep the original order, the exact English text, each number, unit and
equation unchanged.

The required layout is two languages at the SAME VERTICAL LEVEL whenever they
fit. Do not put short translations in a separate block below their English.
Use one borderless HTML table with one tr and two td cells, left English and
right Arabic, with the same font size, top padding, line height and baseline.
Give the cells suitable widths and a small gutter, and use a div dir="ltr"
in the left cell and div dir="rtl" in the right cell. Use dir for physical
alignment, not text-align CSS. Use an explicit border:0 on each layout cell.
Do not put two stacked p, div, heading, caption or other block elements in
one cell to represent a pair. Do not add a line break between the two cells.
Use this actual structure for Heat transfer and its Arabic title:
<table style="width:100%"><tr><td style="border:0;font-size:20pt;color:#12408c"><div dir="ltr">Heat transfer</div></td><td style="border:0;font-size:20pt;color:#12408c"><div dir="rtl">انتقال الحرارة</div></td></tr></table>
Also apply that same-row structure to Reference temperature, the figure
caption, and Heat flows. These specific short pairs fit on this page.
For longer text, if even one character would wrap in the available width,
put the entire Arabic translation on its own line under the English. Never
shrink the font, force overflow, or split a translation to fit. Preserve all
original numbers, symbols and units.

For the labeled shapes in this pilot, ALWAYS use TWO matching shape boxes,
English original at left and an Arabic-only copy at right, with both top edges
at the SAME height and both labels INSIDE their own boxes. The user explicitly
does not want both labels in a single box. Do not put the second box beneath
the first in this pilot: both pairs fit side by side. Use each pair as two
separate bordered cells in the same tr, with a narrow blank borderless spacer
cell between them. Match the original color, border, height and width for both
copies; no clipping or resizing one independently. Use dir="ltr" and dir="rtl"
on the labels inside the cells. This applies to BOTH the wide green box and
the narrow mauve box. Preserve the separate unlabeled diagram and its arrow.
Keep the colored
heading and the colored table header, with native HTML table rows and cells.
Translate the cells with original and Arabic together where legible. Do not add
page labels or extra commentary. Do not write code or CSS files.
The pilot has an unlabeled arrow diagram plus two separately labeled rectangular
shapes below it. Keep the unlabeled diagram unchanged and do not duplicate it.
Represent both labeled shapes as independent native HTML boxes after the diagram,
with their original contrasting colors and approximate printed widths. The
wide green box is 220 pt and has a short label. The narrow mauve box is 106 pt:
do not widen it or reduce its font to fit two labels. Use the side-by-side matching-copy rule above for both shapes. Preserve the original text in both boxes.
Use this exact asset reference for that original arrow diagram:
<img src="academic-asset-heat-flow" alt="Heat flow diagram">
Translate its caption below. Do not replace it with a guessed illustration.
Use only semantic HTML (paragraphs, headings, tables, images, div, span, lists,
strong and em) and inline styles. No links, external assets or scripts.
Output exactly one <main data-academic-page="1">...</main> fragment. After the
closing tag, end with the literal ACADEMIC_HTML_COMPLETE. If you cannot
finish the whole document, do not output that marker.
""".strip()


def make_fixture(folder):
    original = folder / "html-pilot-original.pdf"
    with pdf.open() as doc:
        p = doc.new_page(width=595, height=842)
        p.insert_text((48, 65), LABELS[0], fontsize=22, color=(0.07, 0.25, 0.55))
        p.insert_text((48, 100), "Thermal energy flows from a warmer body to a cooler one.", fontsize=12)
        for i, row in enumerate((("Material", "Thermal conductivity"),
                                 ("Copper", "401 W/(m K)"),
                                 ("Aluminium", "237 W/(m K)"))):
            for j, label in enumerate(row):
                x, y = 48 + j * 225, 124 + i * 29
                p.draw_rect(pdf.Rect(x, y, x + 225, y + 29), color=(.15,.28,.46),
                            fill=(.81,.91,.99) if not i else (1,1,1))
                p.insert_text((x + 8,y + 19), label, fontsize=12)
        p.insert_text((48,243), EQUATION, fontsize=13, color=(0.12,0.3,0.18))
        p.insert_text((48,270), "Reference temperature: 273 K.", fontsize=12)
        clip = pdf.Rect(48,291,315,377)
        p.draw_rect(pdf.Rect(55,302,135,364), fill=(1,.63,.32), color=None)
        p.draw_rect(pdf.Rect(224,302,304,364), fill=(.38,.7,.96), color=None)
        p.draw_polyline([(143,333),(214,333),(202,324),(214,333),(202,342)], color=(.12,.23,.42), width=2)
        p.insert_text((48,400), "Figure: Direction of heat flow.", fontsize=12)
        asset = p.get_pixmap(matrix=pdf.Matrix(2,2),clip=clip,alpha=False).tobytes("png")
        for x,y,width,label,fill in (
            (48,421,220,SHAPE_LABELS[0],(.84,.95,.87)),
            (48,468,106,SHAPE_LABELS[1],(.94,.86,.95)),
        ):
            p.draw_rect(pdf.Rect(x,y,x+width,y+34),color=(.25,.30,.40),fill=fill)
            p.insert_text((x+5,y+21),label,fontsize=11,color=(.12,.18,.25))
        p.insert_text((48,535), "Heat flows.",fontsize=12)
        doc.save(original)
    return original, asset


def html_document(raw, asset):
    import bleach
    from bleach.css_sanitizer import CSSSanitizer
    raw=raw.strip()
    raw=re.sub(r"^\x60{3}(?:html)?[ \t]*\r?\n", "",raw,flags=re.I)
    raw=re.sub(r"\r?\n[ \t]*\x60{3}[ \t]*(?=\s*(?:"+MODEL_END+r")?\s*$)", "",raw)
    if not re.search(r"</main>\s*(?:<!--\s*)?"+MODEL_END+r"(?:\s*-->)?\s*$",raw,re.I):
        raise PilotFailure("html_incomplete")
    match=re.search(r'<main\b([^>]*)>(.+)</main>',raw,re.S|re.I)
    if (not match or len(raw)>500_000 or
            not re.search(r"""\bdata-academic-page\s*=\s*(?:"1"|'1'|1(?=\s|$))""",match[1],re.I)):
        raise PilotFailure("html_page")
    tags = ("main", "p", "br", "h1", "h2", "h3", "h4", "table", "thead", "tbody",
            "tr", "td", "th", "img", "figure", "figcaption", "ol", "ul", "li",
            "strong", "b", "em", "i", "sub", "sup", "div", "span")
    def attr(tag, name, value):
        return (name=="style" or (name=="dir" and value in {"rtl","ltr","auto"}) or
                (tag in {"td","th"} and name in {"colspan","rowspan"} and value.isdecimal() and
                 len(value)<3 and 1<=int(value)<=20) or
                (tag=="img" and (name=="alt" or (name=="data-academic-asset" and value==ASSET))))
    css = CSSSanitizer(allowed_css_properties=("color","background-color","font-size",
        "font-weight","font-style","text-align","padding","padding-top","padding-bottom",
        "padding-left","padding-right","margin","margin-top","margin-bottom",
        "border","border-color","border-width","border-style","line-height",
        "vertical-align","border-collapse","width","max-width","white-space","list-style-type"))
    image_ref = re.sub(r"""\bsrc\s*=\s*(["'])academic-asset-heat-flow\1""",
                       'data-academic-asset="'+ASSET+'"',match[2],flags=re.I)
    content = bleach.clean(image_ref,tags=tags,attributes=attr,protocols=(),css_sanitizer=css,strip=True)
    src='data-academic-asset="'+ASSET+'"'
    plain=unescape(bleach.clean(re.sub(r"</(?:p|div|h[1-6]|td|th|tr|li|figcaption)>|<br\s*/?>",
                                      " ",content,flags=re.I),tags=(),strip=True))
    if content.count(src)!=1:
        raise PilotFailure("image_missing")
    if len(re.findall(r"<tr(?:\s|>)",content))<3:
        raise PilotFailure("table_missing")
    if _missing(plain) or not re.search(r"[\u0621-\u064a]",_plain(plain)):
        raise PilotFailure("content_missing")
    content=content.replace(src,'src="data:image/png;base64,'+b64encode(asset).decode("ascii")+'"')
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<style>
@page {size:A4;margin:13mm} body {font-family:Arial,'DejaVu Sans',sans-serif;line-height:1.35;-webkit-print-color-adjust:exact; print-color-adjust:exact}
img {max-width:100%;height:auto} table {border-collapse:collapse;max-width:100%;width:100%} tr,figure {break-inside:avoid}
td,th {border:1px solid #777;padding:.3em} thead {display:table-header-group}
</style></head><body>'''+content+"</body></html>"


def print_pdf(document, output):
    from base64 import b64decode
    from io import BytesIO
    m=re.search(r'src="data:image/png;base64,([A-Za-z0-9+/=]+)"',document)
    if not m:
        raise PilotFailure("image_missing")
    arch=pdf.Archive((b64decode(m[1],validate=True),"figure.png"))
    document=document[:m.start()]+'src="figure.png"'+document[m.end():]
    canvas=pdf.paper_rect("a4")
    bounds=canvas+(37,37,-37,-37)
    story=pdf.Story(document,archive=arch)
    stream=BytesIO()
    writer=pdf.DocumentWriter(stream)
    try:
        more=True
        for _ in range(3):
            if not more:
                break
            device=writer.begin_page(canvas)
            more,_=story.place(bounds)
            story.draw(device)
            writer.end_page()
        if more:
            raise PilotFailure("pdf_overflow")
    finally:
        writer.close()
    raw=stream.getvalue()
    with pdf.open(stream=raw,filetype="pdf") as check:
        texts=[p.get_text() for p in check]
        whole=" ".join(texts)
        if (not 1<=len(check)<=3 or _missing(whole) or
                not re.search(r"[\u0621-\u064a]",normalize("NFKC",whole)) or
                not any(p.get_images() for p in check)):
            raise PilotFailure("pdf_integrity")
    output.write_bytes(raw)


def run_pilot(root, data, key):
    from uuid import uuid4
    from google import genai
    from gemini_quota import limits_file, reserve, register_429
    from token_usage import record_usage
    folder=data / ("html-pilot-"+uuid4().hex)
    folder.mkdir()
    source,asset=make_fixture(folder)
    quota=data/"gemini_quota.sqlite3"
    reserve(quota,*limits_file(root/"gemini_limits.json"))
    client=genai.Client(api_key=key,http_options=genai.types.HttpOptions(
        retry_options=genai.types.HttpRetryOptions(attempts=1)))
    start=time.monotonic()
    try:
        answer=client.interactions.create(model=MODEL,store=False,input=[
            {"type":"document","data":b64encode(source.read_bytes()).decode("ascii"),
             "mime_type":"application/pdf"},
            {"type":"text","text":PROMPT}])
        record_usage(data/"token_usage.csv",folder.name,"html_pilot",MODEL,
                     time.monotonic()-start,getattr(answer,"usage",None),1)
    except Exception as error:
        wait=register_429(quota,error)
        if wait:
            raise wait from None
        raise
    finally:
        client.close()
    if getattr(answer,"status",None) not in (None,"completed"):
        raise PilotFailure("model_incomplete")
    destination=folder/"html-pilot-translated.pdf"
    print_pdf(html_document(answer.output_text or "",asset),destination)
    return source,destination

