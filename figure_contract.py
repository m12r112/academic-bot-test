"""Local validation and presentation of academic figure terminology."""
import json
import re
from html import escape
from unicodedata import category

import pymupdf as pdf

from arabic_style import font_css, science_markup, unsupported_glyphs

_IDENTIFIER = re.compile(
    r"(?<![\w])(?:(?P<locant>\d+(?:,\d+)*-)[A-Za-z][A-Za-z0-9]*|"
    r"(?P<code>[A-Za-z][A-Za-z0-9]*-\d+(?:-\d+)*)|"
    r"(?P<reference>(?:Eq|Fig|Table|Sec)\.\s*\d+(?:[-.]\d+)*))(?![\w])")
_DIGIT_TRANSLATION=str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DASH_TRANSLATION=str.maketrans({ord(c):"-" for c in "‐‑‒–—−﹣－"})
_QUANTITY=re.compile(r"\d+-(?:dimensional|membered|fold|step|stage|phase|part|way|year|day|hour)s?",re.I)
_STEREO={"cis":r"(?:سيس|مقرون)","trans":r"(?:ترانس|مفروق)"}


def _arabic_stereo(token,text):
    word,_,number=token.partition("-")
    stem=_STEREO.get(word.lower())
    return bool(stem and number.isdigit() and re.search(
        stem+r"\s*-\s*"+number+r"(?![0-9])|(?<![0-9])"+number+r"\s*-\s*"+stem,text))


def identifiers_preserved(original, translated):
    """Preserve scientific identifiers while allowing ordinary quantity words."""
    return not missing_identifiers(original,translated)


def missing_identifiers(original, translated):
    """Return source identifiers absent from normalized translated text."""
    if not isinstance(translated,str):
        return [m.group(0) for m in _IDENTIFIER.finditer(original)]
    normalized="".join(c for c in translated if category(c)!="Cf")
    normalized=normalized.translate(_DIGIT_TRANSLATION).translate(_DASH_TRANSLATION).replace("،",",")
    missing=[]
    for match in _IDENTIFIER.finditer(original):
        token=match.group(0)
        if match.group("locant"):
            if token in normalized or _QUANTITY.fullmatch(token):
                continue
            numbers=match.group("locant")[:-1].split(",")
            prefix=r"\s*,\s*".join(map(re.escape,numbers))+r"\s*-\s*(?=[\u0621-\u064a])"
            if re.search(r"(?<![0-9A-Za-z_])"+prefix,normalized):
                continue
            missing.append(token)
        elif token not in normalized and not _arabic_stereo(token,normalized):
            missing.append(token)
    return missing


def valid_text(text, *, arabic=False):
    if not isinstance(text,str) or not text.strip() or len(text)>220:
        return False
    if any(c in "□\ufffd" or (category(c).startswith("C") and c not in "\n\t\r") for c in text):
        return False
    return not unsupported_glyphs(text) and (not arabic or bool(re.search(r"[\u0621-\u064a]",text)))


def _kept_symbol(original,text):
    if not isinstance(original,str) or not isinstance(text,str) or original!=text or len(text)>12:
        return False
    return bool(re.fullmatch(r"[A-Z][A-Z0-9]{1,11}|(?:[A-Z][a-z]?\d*){1,8}|[A-Z]\d*(?:[=+\-][A-Z]\d*)+",text))


def valid_terms(rows):
    return (isinstance(rows,list) and len(rows)<=40 and all(
        isinstance(r,dict) and valid_text(r.get("original"))
        and valid_text(r.get("text"),arabic=not _kept_symbol(r.get("original"),r.get("text")))
        and identifiers_preserved(r["original"],r["text"]) for r in rows))


def term_rejection(rows,source_labels=()):
    """Explain the first invalid figure pair or omitted native source label."""
    if not isinstance(rows,list):
        return "not_a_list"
    if len(rows)>40:
        return f"too_many_rows={len(rows)}"
    for n,row in enumerate(rows,1):
        if valid_terms([row]):
            continue
        if not isinstance(row,dict):
            return f"row{n}:not_an_object"
        original,text=row.get("original"),row.get("text")
        if not valid_text(original):
            why="bad_original"
        elif not valid_text(text,arabic=not _kept_symbol(original,text)):
            why="bad_arabic_text"
        else:
            why="missing_identifier="+",".join(missing_identifiers(original,text)[:4])
        return f"row{n}:{why}:{str(original)[:40]!r}"
    normalized=[" ".join(row["original"].casefold().split()) for row in rows
                if isinstance(row,dict) and isinstance(row.get("original"),str)]
    for label in source_labels:
        expected=" ".join(label.casefold().split())
        if expected and not any(expected in original for original in normalized):
            return f"source_label_missing:{label[:40]!r}"
    return "native_label_missing"


def safe_missed_box(page, box, existing):
    """Accept a bounded visual region without cutting neighboring text lines."""
    if (not isinstance(box,list) or len(box)!=4 or
            any(type(v) is not int or not 0<=v<=1000 for v in box)):
        return None
    w,h=page.rect.width,page.rect.height
    r=pdf.Rect(box[0]*w/1000,box[1]*h/1000,box[2]*w/1000,box[3]*h/1000)
    if r.is_empty or r.width<36 or r.height<24 or r.get_area()>.85*page.rect.get_area():
        return None
    text_lines=[pdf.Rect(line["bbox"])
                for block in page.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"]
                for line in block.get("lines",[])]
    pad=3.0
    for q in text_lines:
        if (r&q).get_area()>0:
            return None
        dx=max(q.x0-r.x1,r.x0-q.x1,0)
        dy=max(q.y0-r.y1,r.y0-q.y1,0)
        if dx or dy:
            pad=min(pad,max(0.0,(max(dx,dy)-.5)/2))
        else:
            pad=0.0
    padded=(r+pdf.Rect(-pad,-pad,pad,pad))&page.rect
    if any((padded&q).get_area()>.15*min(padded.get_area(),q.get_area()) for q in existing):
        return None
    # A candidate needs actual visual evidence. Text alone may be a paragraph.
    visuals=[pdf.Rect(im["bbox"]) for im in page.get_image_info()]
    visuals += [(pdf.Rect(d["rect"])+pdf.Rect(-.5,-.5,.5,.5))&page.rect
                for d in page.get_drawings()]
    direct=any((r&v).get_area()>0 and (r&v).get_area()>=.5*max(1,v.get_area())
               for v in visuals)
    if not direct:
        # Scans often contain one full-page image. Check the proposed crop's
        # actual pixels instead of requiring a separately embedded image.
        full_scan=any(v.get_area()>=.75*page.rect.get_area() and v.contains(r) for v in visuals)
        if not full_scan:
            return None
        probe=page.get_pixmap(clip=r,matrix=pdf.Matrix(.5,.5),colorspace=pdf.csGRAY,alpha=False)
        samples=probe.samples
        dark=sum(v<190 for v in samples)
        if not samples or not .005<=dark/len(samples)<=.85:
            return None
    return padded


def figure_table_png(pixels, rows):
    """Keep source pixels untouched and append a readable two-column term table."""
    if not valid_terms(rows):
        raise ValueError("figure_terms")
    if not rows:
        return pixels.tobytes("png")
    scale=2
    width=max(210,pixels.width/scale)
    image_w=min(width,pixels.width/scale)
    image_h=pixels.height/scale
    archive=pdf.Archive()
    css=font_css(archive)+"""
    body {margin:0;padding:0;font-family:AcademicSans,sans-serif;font-size:10.5pt;color:#161616}
    td,th {padding:4pt;border:0.5pt solid #aaa;vertical-align:top}
    th {background:#eee}
    """
    cells=[]
    for row in rows:
        cells.append('<tr><td dir="ltr">'+science_markup(row["original"])+'</td><td dir="rtl">'
                     +science_markup(row["text"])+'</td></tr>')
    html=('<html><body><table style="width:100%;border-collapse:collapse"><tr>'
          '<th dir="ltr">Original</th><th dir="rtl">الترجمة</th></tr>'+''.join(cells)+'</table></body></html>')
    story=pdf.Story(html,user_css=css,archive=archive)
    more,filled=story.place(pdf.Rect(0,0,width-12,30000))
    if more:
        raise ValueError("figure_table_overflow")
    table_h=filled[3]+8
    with pdf.open() as doc:
        page=doc.new_page(width=width,height=image_h+table_h+12)
        x=(width-image_w)/2
        page.insert_image(pdf.Rect(x,0,x+image_w,image_h),pixmap=pixels,keep_proportion=False)
        spare,_=page.insert_htmlbox(pdf.Rect(6,image_h+4,width-6,image_h+4+table_h),
                                    html,css=css,archive=archive,scale_low=1)
        if spare<0:
            raise ValueError("figure_table_overflow")
        return page.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False).tobytes("png")


def legacy_figure_table_png(pixels, rows, bounds):
    """Render cached labels using source snippets in the first table column."""
    if len(rows)!=len(bounds) or not rows or any(not valid_text(r.get("text"),arabic=True) for r in rows):
        raise ValueError("figure_terms")
    scale=2
    width=max(260,pixels.width/scale)
    image_w=min(width,pixels.width/scale)
    image_h=pixels.height/scale
    archive=pdf.Archive()
    css=font_css(archive)+"body {margin:0;font-family:AcademicSans,sans-serif;font-size:10.5pt;color:#161616}"
    col=(width-12)/2
    cells=[]
    for row,box in zip(rows,bounds):
        box=pdf.Rect(box)&pdf.Rect(0,0,pixels.width,pixels.height)
        if box.is_empty:
            raise ValueError("figure_terms")
        snippet=pdf.Pixmap(pixels.colorspace,box.irect,False)
        snippet.copy(pixels,box.irect)
        html='<body><div dir="rtl">'+science_markup(row["text"])+'</div></body>'
        story=pdf.Story(html,user_css=css,archive=archive)
        more,filled=story.place(pdf.Rect(0,0,col-8,30000))
        if more:
            raise ValueError("figure_table_overflow")
        sw=min(col-8,snippet.width/scale)
        sh=sw*snippet.height/snippet.width
        cells.append((snippet,html,sw,sh,max(sh,filled[3])+8))
    with pdf.open() as doc:
        page=doc.new_page(width=width,height=image_h+30+sum(c[4] for c in cells))
        x=(width-image_w)/2
        page.insert_image(pdf.Rect(x,0,x+image_w,image_h),pixmap=pixels,keep_proportion=False)
        y=image_h+5
        page.insert_text((10,y+11),"Original",fontsize=9)
        page.insert_htmlbox(pdf.Rect(6+col,y,6+2*col,y+17),"<body dir='rtl'>الترجمة</body>",
                            css=css,archive=archive,scale_low=1)
        y+=19
        for snippet,html,sw,sh,h in cells:
            page.draw_rect(pdf.Rect(6,y,6+2*col,y+h),color=(.65,.65,.65),width=.5)
            page.draw_line((6+col,y),(6+col,y+h),color=(.65,.65,.65),width=.5)
            page.insert_image(pdf.Rect(10,y+4,10+sw,y+4+sh),pixmap=snippet,keep_proportion=False)
            spare,_=page.insert_htmlbox(pdf.Rect(10+col,y+4,2+2*col,y+h-3),html,
                                        css=css,archive=archive,scale_low=1)
            if spare<0:
                raise ValueError("figure_table_overflow")
            y+=h
        return page.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False).tobytes("png")
