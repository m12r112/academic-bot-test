"""Source-aware text layout for the native bilingual PDF renderer."""
from html import escape
import re
from unicodedata import normalize
import pymupdf as pdf


def clean_arabic(text):
    # PDF Story handles paragraph direction itself. Remove unsupported bidi
    # formatting controls while retaining Arabic joining characters.
    text=re.sub(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]","",text)
    return "".join(normalize("NFKC",c) if 0xfb50<=ord(c)<=0xfdff or 0xfe70<=ord(c)<=0xfefc else c
                   for c in text)


def _hex_color(color):
    if not color:
        return None
    if len(color)==1:
        color=color*3
    if len(color)!=3:
        return None
    return "#"+"".join(f"{round(max(0,min(1,c))*255):02x}" for c in color)


def highlights(page):
    found=[]
    for annot in page.annots() or ():
        if annot.type[0]!=pdf.PDF_ANNOT_HIGHLIGHT:
            continue
        vertices=annot.vertices or []
        color=_hex_color((annot.colors or {}).get("stroke")) or "#ffff00"
        for i in range(0,len(vertices)-3,4):
            found.append((pdf.Quad(vertices[i:i+4]).rect,color))
    for drawing in page.get_drawings():
        fill=drawing.get("fill")
        r=pdf.Rect(drawing["rect"])
        if (fill and len(fill)==3 and max(fill)>.72 and max(fill)-min(fill)>.22
                and 4<=r.height<=36 and r.width>=5):
            found.append((r,_hex_color(fill)))
    return found


def source_prose(page,rect,expected):
    """Return selectable styled English only when the source text matches exactly."""
    marks=highlights(page)
    flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    rows=[]
    total=0
    highlighted={}
    for block in page.get_text("rawdict",flags=flags)["blocks"]:
        for line in block.get("lines",()):
            pieces=[]
            for span in line["spans"]:
                if not pdf.Rect(span["bbox"]).intersects(rect):
                    continue
                f=span["flags"]
                family="AcademicSerif,serif" if f&4 else "AcademicSans,sans-serif"
                size=max(6,min(48,span["size"]))
                css=(f"font-family:{family};font-size:{size:.2f}pt;color:#{span['color']&0xffffff:06x};"
                     f"font-weight:{'bold' if f&16 else 'normal'};font-style:{'italic' if f&2 else 'normal'}")
                if "symbol" in span.get("font","").lower() or f&1:
                    return None,None
                runs=[]
                for char in span["chars"]:
                    box=pdf.Rect(char["bbox"])
                    center=pdf.Point((box.x0+box.x1)/2,(box.y0+box.y1)/2)
                    if not rect.contains(center):
                        continue
                    c=char["c"]
                    if any(0xe000<=ord(x)<=0xf8ff for x in c):
                        return None,None
                    color=next((col for r,col in marks if r.contains(center)),None)
                    if not c.isspace():
                        total+=1
                        if color:
                            highlighted[color]=highlighted.get(color,0)+1
                    if runs and runs[-1][0]==color:
                        runs[-1][1]+=c
                    else:
                        runs.append([color,c])
                for color,value in runs:
                    pieces.append((value,css,color))
            if pieces:
                rows.append(pieces)
    actual=" ".join("".join(v for v,_,_ in row) for row in rows)
    compact=lambda s:re.sub(r"\s+","",normalize("NFC",s))
    if not rows or compact(actual)!=compact(expected):
        return None,None
    parts=[]
    for row in rows:
        bits=[]
        for value,css,color in row:
            bg=f";background-color:{color}" if color else ""
            bits.append('<span style="'+css+bg+'">'+escape(value)+"</span>")
        parts.append("".join(bits))
    dominant=max(highlighted,key=highlighted.get) if highlighted else None
    # A partial highlight cannot be aligned to a translated phrase without
    # explicit model alignment. Only propagate predominantly highlighted blocks.
    if not dominant or highlighted[dominant]<.70*max(1,total):
        dominant=None
    markup='<p dir="ltr" style="text-align:justify">'+" ".join(parts)+"</p>"
    return highlight_translation(markup,dominant),dominant


def highlight_translation(fragment,color):
    if not color or not fragment:
        return fragment
    def add(m):
        return m[1][:-1]+' data-source-highlight="'+color+'">'+m[2]+m[3]
    return re.sub(r"(<p\b[^>]*>)(.*?)(</p>)",add,fragment,flags=re.S|re.I)


def insert_pair(page,box,fragment,story):
    """Paint translated line highlights explicitly after text placement."""
    spare,scale=page.insert_htmlbox(box,story,scale_low=1)
    mark=re.search(r'data-source-highlight="(#[0-9a-fA-F]{6})"',fragment)
    if spare>=0 and mark:
        color=tuple(int(mark[1][i:i+2],16)/255 for i in (1,3,5))
        for block in page.get_text("dict",clip=box,flags=pdf.TEXTFLAGS_TEXT)["blocks"]:
            for line in block.get("lines",()):
                text="".join(s["text"] for s in line["spans"])
                if re.search(r"[\u0621-\u064a]",text) or ('dir="ltr"' in fragment and re.search(r"[A-Za-z]",text)):
                    page.draw_rect(pdf.Rect(line["bbox"]),color=None,fill=color,fill_opacity=.28,overlay=True)
    return spare,scale


def highlight_for_rect(page,rect,marks=None):
    marks=highlights(page) if marks is None else marks
    if not marks:
        return None
    counts={}
    total=0
    flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("rawdict",clip=rect,flags=flags)["blocks"]:
        for line in block.get("lines",()):
            for span in line["spans"]:
                for char in span["chars"]:
                    if char["c"].isspace():
                        continue
                    total+=1
                    box=pdf.Rect(char["bbox"])
                    point=pdf.Point((box.x0+box.x1)/2,(box.y0+box.y1)/2)
                    color=next((col for r,col in marks if r.contains(point)),None)
                    if color:
                        counts[color]=counts.get(color,0)+1
    best=max(counts,key=counts.get) if counts else None
    return best if best and counts[best]>=.70*max(1,total) else None


def paint_source_annotations(target,source,clip,dest):
    # show_pdf_page does not copy annotations.
    sx,sy=dest.width/clip.width,dest.height/clip.height
    for annot in source.annots() or ():
        if annot.type[0]!=pdf.PDF_ANNOT_HIGHLIGHT:
            continue
        color=(annot.colors or {}).get("stroke") or (1,1,0)
        vertices=annot.vertices or []
        for i in range(0,len(vertices)-3,4):
            r=pdf.Quad(vertices[i:i+4]).rect&clip
            if r.is_empty:
                continue
            box=pdf.Rect(dest.x0+(r.x0-clip.x0)*sx,dest.y0+(r.y0-clip.y0)*sy,
                         dest.x0+(r.x1-clip.x0)*sx,dest.y0+(r.y1-clip.y0)*sy)
            target.draw_rect(box,color=None,fill=color,fill_opacity=.28,overlay=True)
