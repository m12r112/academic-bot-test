"""Print the main-branch PDF layout through Chromium without reflowing it."""
import base64
from io import BytesIO
from pathlib import Path
import subprocess
import tempfile

import pymupdf as pdf
from PIL import Image, ImageChops, ImageStat

from ocr_html_chromium import _browser


def _page_image(page):
    pix=page.get_pixmap(matrix=pdf.Matrix(1,1),colorspace=pdf.csRGB,alpha=False)
    return Image.frombytes("RGB",(pix.width,pix.height),pix.samples)


def _difference(expected, actual):
    if actual.size!=expected.size:
        actual=actual.resize(expected.size,Image.Resampling.LANCZOS)
    delta=ImageChops.difference(expected,actual)
    mean=sum(ImageStat.Stat(delta).mean)/3
    worst=0
    for y in range(0,delta.height,128):
        for x in range(0,delta.width,128):
            tile=delta.crop((x,y,min(x+128,delta.width),min(y+128,delta.height)))
            worst=max(worst,sum(ImageStat.Stat(tile).mean)/3)
    return mean,worst


def _html(document):
    styles=["html,body{margin:0;padding:0;background:white}",
            "*{box-sizing:border-box;print-color-adjust:exact;-webkit-print-color-adjust:exact}",
            ".sheet{overflow:hidden;break-after:page;background:white;line-height:0}",
            ".sheet:last-child{break-after:auto}",
            ".sheet img{display:block;margin:0;padding:0}"]
    sheets=[]
    for i,page in enumerate(document):
        w,h=page.rect.width,page.rect.height
        if w<=0 or h<=0:
            raise ValueError("invalid native page size")
        # A small allowance avoids a second sheet from CSS unit rounding.
        styles.append(f"@page p{i}{{size:{w:.3f}pt {h:.3f}pt;margin:0}}"
                      f".p{i}{{page:p{i};width:{w-.2:.3f}pt;height:{h-.3:.3f}pt}}"
                      f".p{i} img{{width:{w-.2:.3f}pt;height:{h-.3:.3f}pt}}")
        svg=page.get_svg_image(text_as_path=True).encode("utf-8")
        data=base64.b64encode(svg).decode("ascii")
        sheets.append(f'<div class="sheet p{i}"><img alt="" src="data:image/svg+xml;base64,{data}"></div>')
    return ('<!doctype html><html><head><meta charset="utf-8"><style>'+
            "".join(styles)+'</style></head><body>'+"".join(sheets)+"</body></html>")


def extract_with_chromium(native_path, destination):
    """Keep native text and geometry; reject visibly changed Chromium pages."""
    with tempfile.TemporaryDirectory(prefix="academic-pdf-export-") as td:
        folder=Path(td)
        html_file=folder/"layout.html"
        printed=folder/"printed.pdf"
        with pdf.open(native_path) as native:
            rotations=[page.rotation for page in native]
            # Render in unrotated coordinates and restore the original rotation
            # after inserting the printed page artwork.
            for page in native:
                if page.rotation:
                    page.set_rotation(0)
            html_file.write_text(_html(native),encoding="utf-8")
            cmd=[str(_browser()),"--headless","--disable-gpu","--disable-background-networking",
                 "--disable-extensions","--no-first-run","--no-default-browser-check",
                 "--no-pdf-header-footer","--user-data-dir="+str(folder/"profile"),
                 "--print-to-pdf="+str(printed),html_file.as_uri()]
            result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  timeout=300,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if result.returncode or not printed.is_file():
                raise ValueError("Chromium PDF export failed")
            with pdf.open(printed) as browser:
                if len(browser)!=len(native):
                    raise ValueError("Chromium PDF page count changed")
                for i,page in enumerate(native):
                    other=browser[i]
                    if abs(page.rect.width-other.rect.width)>2 or abs(page.rect.height-other.rect.height)>2:
                        raise ValueError("Chromium PDF page size changed")
                    before=_page_image(page)
                    mean,worst=_difference(before,_page_image(other))
                    if mean>12 or worst>55:
                        raise ValueError("Chromium PDF visual comparison failed")
                    # Retain the native, searchable text layer under the
                    # printed artwork. Chromium receives the exact page layout.
                    if other.get_contents():
                        page.show_pdf_page(page.rect,browser,i,keep_proportion=False,overlay=True)
                    mean,worst=_difference(before,_page_image(page))
                    if mean>12 or worst>55:
                        raise ValueError("Chromium PDF overlay changed layout")
            for page,rotation in zip(native,rotations):
                if rotation:
                    page.set_rotation(rotation)
            native.save(destination,garbage=4,deflate=True)


def render_bilingual_translation(raw, source_path, destination, count, *, original_path=None, strict_pairs=True):
    from pdf_preservation import render_preserved_translation
    import os
    if os.environ.get("BILINGUAL_RENDERER","chromium").lower()=="legacy":
        return render_preserved_translation(raw,source_path,destination,count,
                                            original_path=original_path,strict_pairs=strict_pairs)
    with tempfile.TemporaryDirectory(prefix="academic-native-layout-") as td:
        native=Path(td)/"native.pdf"
        render_preserved_translation(raw,source_path,native,count,
                                     original_path=original_path,strict_pairs=strict_pairs)
        extract_with_chromium(native,destination)
