"""Source typography for Arabic PDF translations, without model-generated CSS."""
from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import os
import re
from html import escape
from unicodedata import category, bidirectional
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
    """Use actual installed font coverage, not a guessed Unicode range."""
    linux=Path("/usr/share/fonts/truetype")
    win=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
    candidates=(
        ("AcademicScience",linux/"dejavu/DejaVuSans.ttf",linux/"dejavu/DejaVuSans-Bold.ttf"),
        ("AcademicScience",win/"arial.ttf",win/"arialbd.ttf"),
        ("AcademicMath",linux/"noto/NotoSansMath-Regular.ttf",None),
        ("AcademicSymbols",linux/"noto/NotoSansSymbols-Regular.ttf",linux/"noto/NotoSansSymbols-Bold.ttf"),
        ("AcademicSymbols2",linux/"noto/NotoSansSymbols2-Regular.ttf",None),
        ("AcademicSymbols",win/"seguisym.ttf",None),
        ("AcademicLatin",linux/"noto/NotoSans-Regular.ttf",linux/"noto/NotoSans-Bold.ttf"),
    )
    result=[]
    seen=set()
    for family,regular,bold in candidates:
        if family in seen or not regular.is_file():
            continue
        seen.add(family)
        for weight,path in (("normal",regular),("bold",bold or regular)):
            if not path.is_file():
                path=regular
            result.append((family,weight,family+("-normal.ttf" if path==regular else "-"+weight+".ttf"),path.read_bytes()))
    return tuple(result)

@lru_cache(maxsize=1)
def _coverage_fonts():
    groups={}
    for family,weight,name,data in _science_faces():
        try:
            groups.setdefault(family,[]).append(pdf.Font(fontbuffer=data))
        except (ValueError,RuntimeError):
            continue
    # Check Arabic regular and bold coverage (keep the existing source style).
    for family,weight,style,name,data in _font_faces():
        if style=="normal":
            groups.setdefault(family,[]).append(pdf.Font(fontbuffer=data))
    return groups

@lru_cache(maxsize=8192)
def _glyph_family(char,arabic=False):
    groups=_coverage_fonts()
    preferred=("AcademicSans","AcademicSerif") if arabic else (
        "AcademicScience","AcademicMath","AcademicSymbols","AcademicSymbols2","AcademicLatin")
    for family in (*preferred,*groups):
        fonts=groups.get(family,())
        if fonts and all(font.has_glyph(ord(char),fallback=False) for font in fonts):
            return family
    return None

def _arabic_char(c):
    u=ord(c)
    return 0x0600<=u<=0x06ff or 0x0750<=u<=0x077f or 0x08a0<=u<=0x08ff or 0xfb50<=u<=0xfdff or 0xfe70<=u<=0xfeff

# Only intentional invisible characters are exempt. A private-use glyph or
# literal replacement character is never guessed or silently dropped.
_INVISIBLE=frozenset(" \t\n\r\u00a0\u00ad\u061c\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u2060\ufeff")

def unsupported_glyphs(text):
    result=set()
    for c in text:
        if c in _INVISIBLE:
            continue
        if c=="\ufffd" or category(c) in {"Cc","Co","Cn","Cs"} or not _glyph_family(c,_arabic_char(c)):
            result.add(ord(c))
    return tuple(sorted(result))

def _font_run(text,arabic=False):
    chunks=[]
    current=None
    buf=[]
    def finish():
        if not buf:
            return
        escaped=escape("".join(buf))
        chunks.append(('<span style="font-family:'+current+'">'+escaped+'</span>') if current else escaped)
        buf.clear()
    for c in text:
        family=_glyph_family(c,arabic) if c not in _INVISIBLE else current
        if arabic and family in {"AcademicSans","AcademicSerif"}:
            # Keep the requested native Arabic face whenever it covers text.
            both=_coverage_fonts()
            if all(both.get(f) and all(font.has_glyph(ord(c),fallback=False) for font in both[f])
                   for f in ("AcademicSans","AcademicSerif")):
                family=None
        if family!=current:
            finish();current=family
        buf.append(c)
    finish()
    return "".join(chunks)

# The complete non-Arabic run is isolated LTR only if it contains Latin,
# a number or a mathematical symbol. Punctuation alone inherits RTL.
_NON_ARABIC=re.compile(r"[^\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff\n]+")

def science_markup(text):
    chunks=[]
    cursor=0
    for m in _NON_ARABIC.finditer(text):
        chunks.append(_font_run(text[cursor:m.start()],True).replace("\n","<br>"))
        value=m[0]
        # Preserve surrounding spaces outside the LTR run to avoid moving
        # sentence commas and separators into the formula.
        middle=value.strip()
        if not middle:
            chunks.append(escape(value));cursor=m.end();continue
        lead=value[:len(value)-len(value.lstrip())]
        tail=value[len(value.rstrip()):]
        formatted=_font_run(middle)
        if any(bidirectional(c) in {"L","EN"} or category(c)=="Sm" for c in middle):
            formatted='<span dir="ltr">\u200e'+formatted+'\u200e</span>'
        chunks.append(escape(lead)+formatted+escape(tail))
        cursor=m.end()
    chunks.append(_font_run(text[cursor:],True).replace("\n","<br>"))
    return "".join(chunks)


def font_css(archive):
    css=[]
    for family,weight,style,name,data in _font_faces():
        if not archive.has_entry(name):
            archive.add((data,name))
        css.append(f"@font-face {{font-family:{family};font-weight:{weight};font-style:{style};src:url({name});}}")
    for family,weight,name,data in _science_faces():
        if not archive.has_entry(name):
            archive.add((data,name))
        css.append(f"@font-face {{font-family:{family};font-weight:{weight};src:url({name});}}")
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
