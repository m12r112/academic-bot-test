"""Offline checks for the main-layout Chromium export."""
from pathlib import Path
import tempfile
import pymupdf as pdf

from bilingual_chromium import extract_with_chromium, _page_image, _difference


def run_checks():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        with pdf.open() as doc:
            page=doc.new_page(width=595,height=842)
            page.insert_text((72,90),"1. Original English item",fontname="hebo",fontsize=13,color=(.2,.3,.7))
            page.insert_text((72,115),"PV = nRT",fontsize=12)
            page.draw_line((110,180),(140,210),color=(.1,.2,.4),width=2)
            page.draw_line((140,210),(170,180),color=(.1,.2,.4),width=2)
            second=doc.new_page(width=500,height=700)
            second.insert_text((60,80),"Rotated page",fontsize=14)
            second.set_rotation(90)
            doc.save(root/"native.pdf")
        extract_with_chromium(root/"native.pdf",root/"printed.pdf")
        with pdf.open(root/"native.pdf") as original,pdf.open(root/"printed.pdf") as printed:
            assert len(original)==len(printed)
            for a,b in zip(original,printed):
                assert a.rotation==b.rotation
                assert a.get_text()==b.get_text(), "native text changed"
                mean,worst=_difference(_page_image(a),_page_image(b))
                assert mean<=12 and worst<=55, (mean,worst)
            assert "PV = nRT" in printed[0].get_text()
        print("MAIN_LAYOUT_CHROMIUM_EXPORT_PASS")


if __name__=="__main__":
    run_checks()
