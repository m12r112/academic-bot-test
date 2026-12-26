"""Source typography for Arabic PDF translations, without model-generated CSS."""
from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import os
import re
from html import escape
import pymupdf as pdf

@lru_cache(maxsize=4)
def _oblique_font(path):
    from fontTools.ttLib import TTFont
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib.tables import otTables
    font=TTFont(path)
    slope=.19
    glyphs=font.getGlyphSet()
    new={}
    for name in font.getGlyphOrder():
        rec=DecomposingRecordingPen(glyphs)
        glyphs[name].draw(rec)
        pen=TTGlyphPen(None)
        rec.replay(TransformPen(pen,(1,0,slope,1,0,0)))
        new[name]=pen.glyph()
    for name,glyph in new.items():
        font["glyf"][name]=glyph
        glyph.recalcBounds(font["glyf"])
        if hasattr(glyph,"xMin"):
            advance,_=font["hmtx"][name]
            font["hmtx"][name]=(advance,glyph.xMin)
    # Preserve Arabic mark placement after shearing glyph outlines.
    seen=set()
    def adjust(obj):
        if obj is None or isinstance(obj,(str,int,float,bytes,bool)) or id(obj) in seen:
            return
        seen.add(id(obj))
        if isinstance(obj,otTables.Anchor) and hasattr(obj,"XCoordinate"):
            obj.XCoordinate=round(obj.XCoordinate+slope*obj.YCoordinate)
        if isinstance(obj,(list,tuple)):
            for value in obj: adjust(value)
        elif hasattr(obj,"__dict__"):
            for value in vars(obj).values(): adjust(value)
    if "GPOS" in font:
        adjust(font["GPOS"].table)
    font["head"].macStyle|=2
    font["OS/2"].fsSelection=(font["OS/2"].fsSelection|1)&~64
    font["post"].italicAngle=-10.8
    original=font["name"].getDebugName(6) or "AcademicArabic"
    for i,value in ((4,original+" Oblique"),(6,original+"-AcademicOblique")):
        font["name"].setName(value,i,3,1,0x409)
        font["name"].setName(value,i,1,0,0)
    out=BytesIO()
    font.save(out)
    font.close()
    return out.getvalue()


@lru_cache(maxsize=1)
def _font_faces():
    fonts=[]
    for family,stem in (("AcademicSans","NotoSansArabic"),("AcademicSerif","NotoNaskhArabic")):
        for bold,weight in ((False,"normal"),(True,"bold")):
            name=stem+("-Bold.ttf" if bold else "-Regular.ttf")
            candidates=[Path("/usr/share/fonts/truetype/noto")/name,
                        Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/("arialbd.ttf" if bold else "arial.ttf")]
            path=next((p for p in candidates if p.is_file()),None)
            if path is None:
                continue
            for italic in (False,True):
                face=family+("-Bold" if bold else "-Regular")+("-Italic" if italic else "")+".ttf"
                data=path.read_bytes()
                if italic:
                    data=_oblique_font(str(path))
                fonts.append((family,weight,"italic" if italic else "normal",face,data))
    return fonts


@lru_cache(maxsize=1)
def _science_faces():
    # MuPDF's implicit Arabic fallback can render superscript plus as .notdef
    # even though the source string is correct. Register a font that has it.
    candidates=(Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"arial.ttf")
    regular=next((p for p in candidates if p.is_file()),None)
    if regular is None:
        return ()
    bold=regular.with_name("DejaVuSans-Bold.ttf" if regular.name=="DejaVuSans.ttf" else "arialbd.ttf")
    return tuple((weight,name,path.read_bytes()) for weight,name,path in
                 (("normal","AcademicScience.ttf",regular),("bold","AcademicScience-Bold.ttf",bold))
                 if path.is_file())


# Keep mathematical/chemical tokens together in RTL paragraphs; ordinary
# Arabic runs retain their original font, size, weight and color.
# A run can contain spaces inside a formula. Direction marks, rather than
# the HTML dir attribute alone, prevent a leading charge from jumping onto
# another symbol in MuPDF's RTL layout.
_SCI_ATOM=r"[A-Za-z0-9α-ωΑ-ΩµμÅ°\u2070-\u209f²³¹\u2100-\u214f\u2190-\u22ff\u27c0-\u27ef\u27f0-\u27ff\u2900-\u2aff±×÷=+−∓<>/%^.,:;()\[\]{}-]"
_SCI_RUN=re.compile(_SCI_ATOM+r"+(?:[ \t]+"+_SCI_ATOM+r"+)*")
_SCI_MARK=re.compile(r"[α-ωΑ-ΩµμÅ°\u2070-\u209f²³¹\u2100-\u214f\u2190-\u22ff\u27c0-\u27ff\u2900-\u2aff±×÷=+−∓<>]|\d[-,](?=[A-Za-z\d])")

def science_markup(text):
    chunks=[]
    cursor=0
    for m in _SCI_RUN.finditer(text):
        if not _SCI_MARK.search(m[0]) and not re.fullmatch(r"\d+(?:,\d+)*-",m[0]):
            continue
        chunks.append(escape(text[cursor:m.start()]).replace("\n","<br>"))
        chunks.append('<span dir="ltr" style="font-family:AcademicScience,sans-serif">\u200e'+escape(m[0])+'\u200e</span>')
        cursor=m.end()
    chunks.append(escape(text[cursor:]).replace("\n","<br>"))
    return "".join(chunks)


def font_css(archive):
    css=[]
    for family,weight,style,name,data in _font_faces():
        if not archive.has_entry(name):
            archive.add((data,name))
        css.append(f"@font-face {{font-family:{family};font-weight:{weight};font-style:{style};src:url({name});}}")
    for weight,name,data in _science_faces():
        if not archive.has_entry(name):
            archive.add((data,name))
        css.append(f"@font-face {{font-family:AcademicScience;font-weight:{weight};src:url({name});}}")
    return "\n".join(css)


def style_runs(page,bands):
    flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    flags|=getattr(pdf,"TEXT_COLLECT_STYLES",0)
    spans=[s for b in page.get_text("rawdict",flags=flags)["blocks"]
           for line in b.get("lines",[]) for s in line["spans"]]
    output=[]
    for rect,_ in bands:
        row=[]
        for span in spans:
            if not pdf.Rect(span["bbox"]).intersects(rect):
                continue
            chars=[]
            for char in span["chars"]:
                x0,y0,x1,y1=char["bbox"]
                if rect.contains(pdf.Point((x0+x1)/2,(y0+y1)/2)):
                    chars.append(char["c"])
            value="".join(chars)
            if not value.strip():
                continue
            f=span["flags"]
            key=(span["color"],round(span["size"],1),bool(f&16),bool(f&2),bool(f&4),span.get("char_flags",0)&3)
            if row and row[-1][0]==key:
                row[-1]=(key,row[-1][1]+" "+value)
            else:
                row.append((key,value))
        output.append(row)
    return output


def block_style(rows,a,b):
    runs=[]
    for row in rows[a-1:b]:
        for key,value in row:
            if runs and runs[-1][0]==key:
                runs[-1]=(key,runs[-1][1]+" "+value)
            else:
                runs.append((key,value))
    if not runs:
        return (0,14,False,False,False,0),[]
    counts=Counter()
    for key,value in runs:
        counts[key]+=len(value.strip())
    base=counts.most_common(1)[0][0]
    return base,[(key,v.strip()) for key,v in runs if key!=base and v.strip()]


def style_css(key):
    color,size,bold,italic,serif,deco=key
    family="AcademicSerif" if serif else "AcademicSans"
    fallback="serif" if serif else "sans-serif"
    decoration=" ".join(x for bit,x in ((1,"line-through"),(2,"underline")) if deco&bit) or "none"
    return (f"color:#{color&0xffffff:06x};font-size:{max(5,min(96,size))}pt;"
            f"font-weight:{'bold' if bold else 'normal'};font-style:{'italic' if italic else 'normal'};"
            f"font-family:{family},{fallback};text-decoration:{decoration}")


_MARKER=re.compile(r"\[\[(/?)S(\d{1,3})\]\]",re.I)
def styled_paragraph(text,base,exceptions):
    # Model can mark corresponding translated runs; only known source-derived
    # styles are applied. Never accept model HTML or CSS.
    chunks=[]
    cursor=0
    current=None
    for m in _MARKER.finditer(text):
        part=science_markup(text[cursor:m.start()])
        if part:
            chunks.append(f'<span style="{style_css(exceptions[current-1][0])}">{part}</span>' if current else part)
        n=int(m[2])
        if not m[1] and 1<=n<=len(exceptions):
            current=n
        elif m[1]:
            current=None
        cursor=m.end()
    part=science_markup(text[cursor:])
    if part:
        chunks.append(f'<span style="{style_css(exceptions[current-1][0])}">{part}</span>' if current else part)
    return '<p dir="rtl" style="'+style_css(base)+'">'+''.join(chunks)+"</p>"
