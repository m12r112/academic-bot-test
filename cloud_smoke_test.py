import ast, os, re, tempfile
from pathlib import Path
import pymupdf as pdf
from pdf_preservation import _document_blocks, _immutable
from documents import add_search_layer, scan_pages
from ocr_html_chromium import render, END
from docx import Document
from office_intake import validate_ooxml, export_pdf
# General academic figure contract and delivery checks. No provider is called.
def test_academic_figure_contract():
    import json
    import pdf_preservation as m
    from figure_contract import (figure_table_png, legacy_figure_table_png, identifiers_preserved, safe_missed_box,
                                 missing_identifiers, term_rejection, valid_terms)
    assert identifiers_preserved("Compare 2-Hexene, IL-6 and Eq. 3-2",
                                 "قارن 2-Hexene و IL-6 و Eq. 3-2")
    assert identifiers_preserved("2-Hexene and 2,3-Dimethylbutane",
                                 "2-هكسين و 2,3-ثنائي ميثيل بيوتان")
    assert valid_terms([{"original":"2-Hexene","text":"2-هكسين"}])
    assert identifiers_preserved("2-Hexene and 2,3-Dimethylbutane",
                                 "٢‑هكسين و ۲،۳ - ثنائي ميثيل بيوتان")
    assert identifiers_preserved("2-Hexene","2 - هكسين")
    assert identifiers_preserved("2-Hexene","2-\u200fهكسين")
    assert identifiers_preserved("IL-6 and Eq. 3-2","IL-\u200f6 و Eq. 3-\u200f2")
    assert identifiers_preserved("a 3-dimensional model","نموذج ثلاثي الأبعاد")
    assert identifiers_preserved("a 5-membered ring and a 2-fold increase","حلقة خماسية وزيادة بمقدار الضعف")
    assert identifiers_preserved("2-butanol","و2-بيوتانول")
    assert not identifiers_preserved("2-butanol","بيوتانول")
    assert missing_identifiers("IL-6 level","المستوى")==["IL-6"]
    assert not identifiers_preserved("2-Hexene","3-هكسين")
    assert not identifiers_preserved("Compare IL-6","قارن IL-7")
    assert not identifiers_preserved("Eq. 3-2","المعادلة ٣-٢")
    assert not valid_terms([{"original":"Intensity","text":"الشدة □"}])
    assert not valid_terms([{"original":"Intensity","text":"الشدة\x01"}])
    assert valid_terms([{"original":"DNA","text":"DNA"}])
    assert not valid_terms([{"original":"Nucleus","text":"Nucleus"}])
    assert identifiers_preserved("a 3-dimensional model","نموذج ثلاثي الأبعاد")
    assert identifiers_preserved("a 5-membered ring and a 2-fold increase","حلقة خماسية وزيادة بمقدار الضعف")
    assert identifiers_preserved("2-butanol","و2-بيوتانول")
    assert not identifiers_preserved("2-butanol","بيوتانول")
    assert identifiers_preserved("cis-2 and trans-2","سيس-2 و ترانس-2")
    assert not identifiers_preserved("cis-2","ترانس-2")
    assert not identifiers_preserved("IL-6","إنترلوكين-6")
    assert missing_identifiers("IL-6 level","المستوى")==["IL-6"]
    assert term_rejection([{"original":"Water","text":"Water"}]).startswith("row1:bad_arabic_text")
    assert term_rejection([{"original":"Water","text":"الماء"}],["DNA"])=="source_label_missing:'DNA'"
    assert m._glyph_reason("نص □") and m._glyph_reason("نص \ufffd")
    with pdf.open() as src:
        p=src.new_page(width=595,height=842)
        p.insert_text((70,95),"Measurement of intensity.",fontsize=14)
        p.draw_circle((140,230),35,color=(0,0,0),width=2)
        p.insert_text((70,400),"The next observation.",fontsize=14)
        assert identifiers_preserved("1-Industrial uses",m._preserve_locant("1-Industrial uses","الاستخدامات الصناعية"))
        repair_prompt=m.document_translation_prompt(src,(1,),{"1":{"text":["1"]}},
                                                    {"1":{"text":{"1":"scientific_identifier_missing:IL-6"}}})
        assert "scientific_identifier_missing:IL-6" in repair_prompt
        box=[100,210,350,340]
        assert safe_missed_box(p,box,[]) is not None
        assert safe_missed_box(p,[0,110,350,340],[]) is None  # cuts a prose line
        assert safe_missed_box(p,box,[safe_missed_box(p,box,[])]) is None
        blocks=m._document_layout(p)[2]
        texts={str(i):"قياس الشدة والملاحظة التالية في التجربة العلمية"
               for i,(_,_,t) in enumerate(blocks,1) if not m._verbatim_source(t)}
        payload={"pages":{"1":{"text":texts,"figures":{},"missed_figures":[
            {"bbox":box,"labels":[{"original":"Intensity","text":"الشدة"}]}]}}}
        raw=m.document_reply_html(json.dumps(payload,ensure_ascii=False),src,require_figure_manifest=True)
        parts=m._parts(raw,1)[0]
        assert m._check_sections(parts,src)==()
        assert len(m._effective_figures(src,parts,m._document_figures(src))[1])==1
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            src.save(folder/"source.pdf")
            m.render_preserved_translation(raw,folder/"source.pdf",folder/"out.pdf",1,strict_pairs=True)
            with pdf.open(folder/"out.pdf") as out:
                assert any(page.get_images() for page in out)
        broken=json.loads(json.dumps(payload))
        broken["pages"]["1"]["missed_figures"][0]["bbox"]=[-1,0,500,500]
        invalid=m.document_reply_html(json.dumps(broken),src,require_figure_manifest=True)
        assert m._check_sections(m._parts(invalid,1)[0],src)
    with pdf.open() as src:
        p=src.new_page(width=595,height=842)
        p.insert_text((85,110),"Nearby source line",fontsize=12)
        q=pdf.Rect(p.get_text("dict")["blocks"][0]["lines"][0]["bbox"])
        candidate=pdf.Rect(75,q.y1+2,185,q.y1+75)
        p.draw_circle(candidate.tl+pdf.Point(candidate.width/2,candidate.height/2),28,color=(0,0,0),width=2)
        box=[round(candidate.x0*1000/p.rect.width),round(candidate.y0*1000/p.rect.height),
             round(candidate.x1*1000/p.rect.width),round(candidate.y1*1000/p.rect.height)]
        accepted=safe_missed_box(p,box,[])
        assert accepted is not None and (accepted&q).get_area()==0
        assert accepted.y0>q.y1  # trim the safety padding to preserve the adjacent line
        missing={"pages":{"1":{"text":texts,"figures":{}}}}
        invalid=m.document_reply_html(json.dumps(missing),src,require_figure_manifest=True)
        assert m._check_sections(m._parts(invalid,1)[0],src)
    with pdf.open() as src:
        p=src.new_page(width=220,height=100)
        p.draw_line((20,20),(180,70),color=(0,0,0),width=2)
        pix=p.get_pixmap(matrix=pdf.Matrix(2,2),alpha=False)
        png=pdf.Pixmap(figure_table_png(pix,[{"original":"Intensity","text":"الشدة"}]))
        assert png.width==pix.width and png.height>pix.height
        assert png.samples[:len(pix.samples)]==pix.samples  # no arrows on source
        old=pdf.Pixmap(legacy_figure_table_png(pix,[{"text":"الشدة"}],[pdf.Rect(20,20,90,45)]))
        offset=(old.width-pix.width)//2
        source_area=pdf.IRect(offset,0,offset+pix.width,pix.height)
        cropped=pdf.Pixmap(old.colorspace,source_area,False)
        cropped.copy(old,source_area)
        assert cropped.samples==pix.samples and old.height>pix.height
    with pdf.open() as scan,pdf.open() as art:
        a=art.new_page(width=595,height=842)
        a.draw_circle((140,230),35,color=(0,0,0),width=3)
        p=scan.new_page(width=595,height=842)
        p.insert_image(p.rect,pixmap=a.get_pixmap())
        assert safe_missed_box(p,[100,210,350,340],[]) is not None
        assert safe_missed_box(p,[600,600,800,800],[]) is None
    with pdf.open() as src:
        p=src.new_page(width=595,height=842)
        frame=pdf.Rect(100,150,490,270)
        p.draw_rect(frame,color=(0,0,0))
        p.draw_line((295,150),(295,270),color=(0,0,0))
        p.draw_line((100,210),(490,210),color=(0,0,0))
        for x,y,t in ((115,185,"Quantity"),(310,185,"Unit"),(115,245,"Voltage"),(310,245,"Volt")):
            p.insert_text((x,y),t,fontsize=12)
        regions=m._framed_vector_regions(p)
        assert len(regions)==1 and regions[0].contains(frame)
        assert not any("Quantity" in t for _,_,t in m._document_layout(p)[2])
        state=m.MixedElementState(src)
        texts={k:"ترجمة علمية واضحة" for k in state.expected["1"]["text"]}
        payload={"pages":{"1":{"text":texts,"figures":{"1":[]},"missed_figures":[]}}}
        raw=m.document_reply_html(json.dumps(payload),src,require_figure_manifest=True)
        assert m._check_sections(m._parts(raw,1)[0],src)  # live labels cannot be omitted
        payload["pages"]["1"]["figures"]["1"]=[
            {"original":label,"text":"مصطلح علمي"} for _,label in m._vector_label_hints(p,regions[0])]
        raw=m.document_reply_html(json.dumps(payload,ensure_ascii=False),src,require_figure_manifest=True)
        assert not m._check_sections(m._parts(raw,1)[0],src)
    with pdf.open() as art,pdf.open() as src:
        a=art.new_page(width=200,height=100)
        a.draw_circle((100,50),30,color=(0,0,0))
        p=src.new_page(width=595,height=842)
        p.insert_text((70,100),"An academic observation.")
        p.insert_image(pdf.Rect(100,180,400,330),pixmap=a.get_pixmap())
        state=m.MixedElementState(src)
        texts={k:"ملاحظة علمية مهمة" for k in state.expected["1"]["text"]}
        payload={"pages":{"1":{"text":texts,"figures":{},"missed_figures":[]}}}
        state.ingest(json.dumps(payload),require_figure_manifest=True)
        assert state.missing()["1"]["figures"]==["1"]
        payload["pages"]["1"]["figures"]={"1":[{"original":"Intensity","text":"الشدة"}]}
        state.ingest(json.dumps(payload),require_figure_manifest=True)
        assert not state.missing()
        assert not m._check_sections(m._parts(state.html(),1)[0],src)

test_academic_figure_contract()
print("ACADEMIC_FIGURE_MANIFEST_TABLE_AND_SYMBOLS_PASS")

def test_running_chrome_flow_and_sparse_gate():
    import json
    import pdf_preservation as m
    with tempfile.TemporaryDirectory() as td, pdf.open() as src:
        folder=Path(td)
        for n in range(3):
            p=src.new_page(width=595,height=842)
            p.insert_text((70,40),"Course header",fontsize=12)
            p.insert_text((70,300),f"Scientific observation number {n+1}.",fontsize=14)
            p.insert_text((70,805),"Course footer",fontsize=12)
        assert m._native_document_flow(src)
        pages={}
        for i,p in enumerate(src,1):
            texts={str(j):"ملاحظة علمية مهمة" for j,(_,_,t) in
                   enumerate(m._document_layout(p)[2],1) if not m._verbatim_source(t)}
            pages[str(i)]={"text":texts,"figures":{},"missed_figures":[]}
        raw=m.document_reply_html(json.dumps({"pages":pages},ensure_ascii=False),src,
                                  require_figure_manifest=True)
        src.save(folder/"source.pdf")
        m.render_preserved_translation(raw,folder/"source.pdf",folder/"out.pdf",3,strict_pairs=True)
        with pdf.open(folder/"out.pdf") as out:
            assert len(out)==1
            text=out[0].get_text()
            assert text.count("Course header")==1 and text.count("Course footer")==1
            assert all(f"observation number {n}" in text for n in (1,2,3))
    # One rebuilt OCR page keeps its own sheet without disabling native flow
    # for compatible pages on either side.
    with tempfile.TemporaryDirectory() as td, pdf.open() as src:
        folder=Path(td)
        for n in range(4):
            page=src.new_page(width=595,height=842)
            if n==1:
                for row,y in enumerate((90,190,290,390,490,590),1):
                    page.insert_text((70,y),f"OCR rebuilt lesson paragraph {row}.",fontsize=12)
            else:
                page.insert_text((70,300),f"Native lesson {n+1} remains in reading order.",fontsize=14)
        src.set_metadata({"keywords":"academic-ocr-rebuilt:2"})
        assert m._native_document_flow(src)
        pages={}
        for i,page in enumerate(src,1):
            texts={str(j):"هذه فقرة مترجمة توضح المحتوى العلمي وتحافظ على ترتيب الصفحة." for j,(_,_,t) in
                   enumerate(m._document_layout(page)[2],1) if not m._verbatim_source(t)}
            pages[str(i)]={"text":texts,"figures":{},"missed_figures":[]}
        raw=m.document_reply_html(json.dumps({"pages":pages},ensure_ascii=False),src,require_figure_manifest=True)
        src.save(folder/"mixed-source.pdf")
        m.render_preserved_translation(raw,folder/"mixed-source.pdf",folder/"mixed-out.pdf",4,strict_pairs=True)
        with pdf.open(folder/"mixed-out.pdf") as out:
            assert len(out)==3,len(out)
            assert "Native lesson 1" in out[0].get_text()
            assert "OCR rebuilt lesson paragraph 1" in out[1].get_text()
            assert "Native lesson 3" in out[2].get_text() and "Native lesson 4" in out[2].get_text()
    with pdf.open() as src:
        for _ in range(2):src.new_page(width=595,height=842).insert_text((70,300),"Rebuilt page",fontsize=12)
        src.set_metadata({"keywords":"academic-ocr-rebuilt:1,2"})
        assert not m._native_document_flow(src)
    with pdf.open() as src,pdf.open() as out:
        src.new_page(width=595,height=842).insert_text((70,300),"Original content")
        for n in range(3):
            out.new_page(width=595,height=842).insert_text((70,40),"Sparse content")
        try:
            m._render_quality(out,src,set(),check_sparse=True)
        except m.TranslationCheck as exc:
            assert str(exc)=="pdf_sparse"
        else:
            raise AssertionError("sparse interior sheet accepted")
    with pdf.open() as src,pdf.open() as out:
        src.new_page(width=595,height=842).insert_text((580,120),"Original overflow",fontsize=12)
        out.new_page(width=595,height=842).insert_text((580,120),"Original overflow",fontsize=12)
        m._render_quality(out,src,set(),check_bounds=True)  # existing source overflow is preserved
    with pdf.open() as src,pdf.open() as out:
        src.new_page(width=595,height=842).insert_text((70,120),"In bounds source",fontsize=12)
        out.new_page(width=595,height=842).insert_text((-18,120),"New overflow text",fontsize=12)
        try:
            m._render_quality(out,src,set(),check_bounds=True)
        except m.TranslationCheck as exc:
            assert str(exc)=="pdf_bounds"
        else:
            raise AssertionError("new text outside page bounds accepted")

    with tempfile.TemporaryDirectory() as td, pdf.open() as src:
        folder=Path(td)
        p=src.new_page(width=595,height=842)
        p.insert_text((72,300),"A long English paragraph establishes the shared content margin.",fontsize=13)
        p.insert_text((72,470),"A second long paragraph confirms both horizontal source boundaries.",fontsize=13)
        bounds=m._source_body_bounds(p,m._document_layout(p)[1])
        assert bounds is not None
        blocks=m._document_layout(p)[2]
        translated={str(j):"توضح هذه الفقرة العربية حدود العمود نفسه وتحافظ على الهوامش."
                    for j,(_,_,text) in enumerate(blocks,1) if not m._verbatim_source(text)}
        payload={"pages":{"1":{"text":translated,"figures":{},"missed_figures":[]}}}
        raw=m.document_reply_html(json.dumps(payload,ensure_ascii=False),src,require_figure_manifest=True)
        src.save(folder/"margins-source.pdf")
        m.render_preserved_translation(raw,folder/"margins-source.pdf",folder/"margins-out.pdf",1,strict_pairs=True)
        with pdf.open(folder/"margins-out.pdf") as out:
            arabic=[pdf.Rect(line["bbox"]) for block in out[0].get_text("dict")["blocks"]
                    for line in block.get("lines",[])
                    if any(m.ARABIC.search(m.normalize("NFKC",span["text"])) for span in line["spans"])]
            assert arabic and all(r.x0>=bounds[0]-2 and r.x1<=bounds[1]+2 for r in arabic)

test_running_chrome_flow_and_sparse_gate()
print("ACADEMIC_RUNNING_CHROME_FLOW_AND_SPARSE_GATE_PASS")

for path in Path(".").glob("*.py"):
    ast.parse(path.read_text(encoding="utf-8-sig"))
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    p=pdf.open();p.new_page(width=595,height=842);p.save(d/"source.pdf");p.close()
    html='<main><section data-page="1" style="background:#eeeeee;max-width:794px;padding:20px"><h1 style="color:#008800">Test heading</h1><table><tr><th style="border-bottom:2px solid red">Header</th></tr><tr><td>H<sub>2</sub>O</td></tr></table></section></main>'+END
    render(html,d/"source.pdf",[0],d/"result.pdf")
    with pdf.open(d/"result.pdf") as out:
        assert len(out)==1 and "Header" in out[0].get_text()
        assert any(s["color"]==0x008800 for b in out[0].get_text("dict")["blocks"] for l in b.get("lines",[]) for s in l["spans"])
        assert len(out[0].get_drawings())>=2
    # A dense section must fit into its own original page without losing rows.
    source=pdf.open();source.new_page(width=595,height=842);source.new_page(width=595,height=842)
    source.save(d/"dense-source.pdf");source.close()
    dense='<main><section data-page="1" style="max-width:794px"><p>First page</p></section><section data-page="2" style="max-width:794px">'+''.join(f'<p style="margin:0;padding:12px;font-size:20px">Row {i:02d} content</p>' for i in range(26))+'</section></main>'+END
    render(dense,d/"dense-source.pdf",[0,1],d/"dense-result.pdf")
    with pdf.open(d/"dense-result.pdf") as out:
        assert len(out)==2
        for i in range(26):
            assert f"Row {i:02d} content" in out[1].get_text()
    doc=Document();doc.add_paragraph("Office smoke test");doc.save(d/"office.docx")
    validate_ooxml(d/"office.docx")
    if os.name!="nt":
        export_pdf(d/"office.docx",d/"office.pdf")
        with pdf.open(d/"office.pdf") as out:
            assert "Office smoke test" in out[0].get_text()

# Regression guard: retain usage report on both delivery and error paths.
# Extract only pure functions from bot.py; importing bot would load runtime settings.
from token_usage import record_usage
import csv, json, re
bot_tree=ast.parse(Path("bot.py").read_text(encoding="utf-8"))
funcs={n.name:n for n in bot_tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
import hashlib
from html_pilot import PilotFailure
# A 36-page mixed order: retain accepted page sections after a failed correction,
# and resume with only the two still-rejected original page IDs.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    source=d/"source.pdf"
    with pdf.open() as doc:
        for i in range(1,37):doc.new_page().insert_text((72,240),f"Thermal equilibrium lecture {i}")
        doc.set_metadata({"keywords":"academic-ocr-rebuilt:1"})
        doc.save(source)
    (d/"prepared.pdf").write_bytes(source.read_bytes())
    job={"id":"scope36","mode":"translate","pages":(36,[0,1,2]),"dir":d,"file":source}
    calls=[]
    repair_reasons=[]
    missing=(3,5,8,9,13)
    def mock_request(j, contents, mode, count, **kwargs):
        scope=kwargs.get("repair_pages")
        calls.append(scope)
        if scope is not None:
            assert isinstance(kwargs.get("repair_reasons"),dict) and kwargs["repair_reasons"]
            repair_reasons.append(kwargs["repair_reasons"])
        rejected=missing if scope is None else (9,13) if len(calls)<=3 else ()
        with pdf.open(stream=contents,filetype="pdf") as doc:
            payload={"pages":{str(i):{"text":{str(k):"" if i in rejected else "التوازن الحراري"
                       for k,(_,_,t) in enumerate(_document_blocks(doc[i-1]),1) if not _immutable(t)},
                       "figures":{},"missed_figures":[]} for i in (scope or range(1,37))}}
            assert kwargs.get("raw_document") is True
            return json.dumps(payload,ensure_ascii=False)
    ns={"json":json,"re":re,"pdf":pdf,"hashlib":hashlib,"model_request":mock_request}
    selected=[funcs[name] for name in ("recover_translation_pages","perform_mixed_element_translation","perform_translation")]
    selected.append(next(v for v in bot_tree.body if isinstance(v,ast.ClassDef) and v.name=="ModelIncomplete"))
    exec(compile(ast.Module(body=selected,type_ignores=[]),"scope36","exec"),ns)
    try:
        list(ns["perform_translation"](job,"pdf"))
    except PilotFailure as e:
        assert str(e)=="content_missing" and tuple(e.pages)==(9,13),str(e)
    else:
        raise AssertionError("Incomplete translation was accepted")
    checkpoint=json.loads((d/"translation-elements.json").read_text(encoding="utf-8"))
    retained=json.loads(checkpoint["response"])["pages"]
    assert {int(k) for k,p in retained.items() if p["text"]}==set(range(1,37))-{9,13}
    assert list(ns["perform_translation"](job,"pdf"))==[36]
    assert calls==[None,missing,(9,13),(9,13)],calls
    assert len(repair_reasons)==3
    assert len(list(d.glob("translation-elements-repair-*.json")))==3
    assert (d/"translation-html.pdf").is_file() and not (d/"translation-elements.json").exists()
print("A4_REPAIR_RETAINS_34_OF_36_PAGES_PASS")

# A previously reconstructed diagram page can still have a large image and sparse
# text. Honor either explicit OCR marker instead of scheduling OCR again.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    rebuilt=d/"rebuilt.pdf"
    processed=d/"processed.pdf"
    legacy_ocr=d/"legacy-ocr.pdf"
    unmarked=d/"unmarked.pdf"
    for path in (rebuilt,processed,legacy_ocr,unmarked):
        with pdf.open() as doc:
            page=doc.new_page(width=200,height=200)
            pix=pdf.Pixmap(pdf.csRGB,pdf.IRect(0,0,100,100),False)
            pix.clear_with(0xFFFFFF)
            page.insert_image(page.rect,pixmap=pix)
            page.insert_text((20,40),"COOH",fontsize=10)
            if path==rebuilt:
                doc.set_metadata({"keywords":"academic-ocr-rebuilt:1"})
            elif path==processed:
                doc.set_metadata({"keywords":"academic-ocr-processed:1"})
            elif path==legacy_ocr:
                add_search_layer(page,[{"text":"COOH","box":[100,100,400,300]}])
            doc.save(path)
    assert scan_pages(rebuilt)==(1,[])
    assert scan_pages(processed)==(1,[])
    assert scan_pages(legacy_ocr)==(1,[])
    assert scan_pages(unmarked)==(1,[0])
print("OCR_REBUILT_PAGE_NOT_RESCHEDULED_PASS")

process=funcs["process"]
assert any(isinstance(k,ast.keyword) and k.arg=="caption"
           and isinstance(k.value,ast.Call) and isinstance(k.value.func,ast.Name)
           and k.value.func.id=="token_report" for k in ast.walk(process))
assert any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="token_report"
           and any(k.arg=="interrupted" and isinstance(k.value,ast.Constant) and k.value.value is True
                   for k in n.keywords) for n in ast.walk(process))
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    ns={"DATA":d,"csv":csv,"json":json,"re":re}
    exec(compile(ast.Module(body=[funcs["token_report"],funcs["recover_translation_pages"]],type_ignores=[]),
                 "bot-smoke","exec"),ns)
    job={"id":"synthetic","mode":"translate","pages":(2,[]),"dir":d}
    record_usage(d/"token_usage.csv",job["id"],"translation","gemini-helium",1,
                 {"total_input_tokens":1000,"total_output_tokens":2000,"total_thought_tokens":1000,"total_tokens":4000},2)
    assert "4,000" in ns["token_report"](job) and "$0.02400" in ns["token_report"](job)
    assert "4,000" in ns["token_report"](job,interrupted=True)
    with pdf.open() as source:
        for text in ("Heat transfer","Thermal equilibrium"):
            source.new_page().insert_text((72,80),text,fontsize=18)
        raw='{"pages":{"1":{"text":{"1":"انتقال الحرارة"},"figures":{}},"2":{"text":{"1":"unfinished'
        assert set(ns["recover_translation_pages"](raw,source,True))=={1}


# Retry after an unavailable provider skips the already completed full translation.
import hashlib
from pdf_preservation import document_reply_html
from html_pilot import PilotFailure
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    source=d/"source.pdf"
    with pdf.open() as doc:
        for label in ("Heat transfer","Thermal equilibrium"):
            doc.new_page().insert_text((72,80),label,fontsize=18)
        doc.save(source)
    job={"id":"cached","mode":"translate","pages":(2,[]),"dir":d,"file":source}
    calls=[]
    class Simulated503(Exception):
        pass
    def mock_request(j, contents, mode, count, **kwargs):
        scope=kwargs.get("repair_pages")
        calls.append(scope)
        assert contents==source.read_bytes()
        if scope==(2,) and calls.count((2,))==1:
            raise Simulated503()
        with pdf.open(source) as doc:
            return document_reply_html(json.dumps({"pages":{
                str(i):{"text":{"1":"انتقال الحرارة" if i==1 else ("التوازن الحراري" if scope else "")},"figures":{}}
                for i in (scope or (1,2))}},ensure_ascii=False),doc)
    ns={"json":json,"re":re,"pdf":pdf,"hashlib":hashlib,"model_request":mock_request}
    selected=[n for n in bot_tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))
              and n.name in {"ModelIncomplete","recover_translation_pages","perform_translation"}]
    exec(compile(ast.Module(body=selected,type_ignores=[]),"cache-smoke","exec"),ns)
    try:
        list(ns["perform_translation"](job,"pdf"))
    except Simulated503:
        pass
    else:
        raise AssertionError("expected temporary correction failure")
    assert (d/"translation-model-response.json").is_file()
    assert list(ns["perform_translation"](job,"pdf"))==[2]
    assert calls==[None,(2,),(2,)],calls
    assert (d/"translation-html.pdf").is_file()

# Regression: isolate provider budget and schema; no network or actual credentials.
from types import SimpleNamespace
import base64, time
from token_usage import LEGACY_FIELDS
from gemini_service import call_with_service_retry as probe_retry
class Probe503(Exception):
    code=503
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    source=pdf.open()
    for label in ("Heat transfer","Thermal equilibrium"):
        source.new_page().insert_text((72,120),label,fontsize=18)
    data=source.tobytes()
    args=[]
    scopes=[]
    retry_waits=[]
    class MockClient:
        def __init__(self, **kwargs):
            self.interactions=SimpleNamespace(create=self.create)
        def create(self, **kwargs):
            args.append(kwargs)
            if len(args)%4:
                raise Probe503()
            # Use the actual source index, not a schema which repeats every ID.
            payload={"pages":{str(i):{"text":{str(k):"انتقال الحرارة"
                        for k,(_,_,t) in enumerate(_document_blocks(source[i-1]),1) if not _immutable(t)},
                        "figures":{}} for i in scopes[-1]}}
            return SimpleNamespace(status="completed",output_text=json.dumps(payload,ensure_ascii=False),
                steps=[SimpleNamespace(type="model_output")],usage={
                    "total_input_tokens":1000,"initial_input_tokens":1000,"total_cached_tokens":400,
                    "total_output_tokens":2000,"total_thought_tokens":1000,"total_tokens":4000,
                    "input_tokens_by_modality":[{"modality":"text","tokens":500},{"modality":"image","tokens":500}]})
        def close(self):
            pass
    local_genai=SimpleNamespace(Client=MockClient,types=SimpleNamespace(
        HttpOptions=lambda **k:k,HttpRetryOptions=lambda **k:k))
    ns={"ROOT":d,"DATA":d,"pdf":pdf,"json":json,"re":re,"base64":base64,"time":time,
        "os":SimpleNamespace(environ={"GEMINI_TRANSLATION_MODEL":"gemini-helium","GEMINI_API_KEY":"synthetic"}),
        "genai":local_genai,"reserve":lambda *a:None,"limits_file":lambda *a:(),
        "call_with_service_retry":lambda fn,**kw:probe_retry(fn,sleep=retry_waits.append,**kw),"register_429":lambda *a:None,
        "record_usage":record_usage,"model_result":lambda a,b:{"status":a.status,"codes":[],"max_output_tokens":b}}
    ns["csv"]=csv
    exec(compile(ast.Module(body=[funcs["document_response_schema"], funcs["model_request"],
                                 funcs["token_report"]],type_ignores=[]),"budget-smoke","exec"),ns)
    job={"id":"budget","mode":"translate","pages":(2,[]),"dir":d}
    for scope in (None,(2,)):
        scopes.append(scope or (1,2))
        raw=ns["model_request"](job,data,"translate",2,repair_pages=scope)
        call=args[-1]
        assert call["generation_config"]=={"max_output_tokens":65536,"thinking_level":"medium"}
        attached=base64.b64decode(call["input"][0]["data"])
        if scope is None:
            assert attached==data
        else:
            with pdf.open(stream=attached,filetype="pdf") as sub:
                assert len(sub)==1 and "Thermal equilibrium" in sub[0].get_text()
            assert "original page IDs [2]" in call["input"][1]["text"]
            assert 'Context-only source page 1: Heat transfer' in call["input"][1]["text"]
        schema=call["response_format"]["schema"]
        assert schema==ns["document_response_schema"](source,(1,2))
        assert schema==ns["document_response_schema"](source,(2,))
        assert "maxItems" not in json.dumps(schema) and "minimum" not in json.dumps(schema)
        node=schema["properties"]["pages"]["additionalProperties"]
        assert node["required"]==["text","figures","missed_figures"] and node["additionalProperties"] is False
        assert node["properties"]["text"]["additionalProperties"]=={"type":"string"}
        assert "exact same page keys and paragraph keys" in call["input"][1]["text"]
        assert "ACADEMIC_HTML_COMPLETE" in raw
    for i in range(18):
        source.new_page().insert_text((72,120),f"Additional source page {i}")
    assert ns["document_response_schema"](source)==schema
    source.close()
    assert len(args)==8 and retry_waits==[30,60,120]*2
    with (d/"token_usage.csv").open(encoding="utf-8",newline="") as f:
        assert [int(row["source_pages"]) for row in csv.DictReader(f)]==[2,1]
    # 2 x (600*1.50 + 400*.075 + 3000*7.50) / million.
    report=ns["token_report"](job)
    assert "$0.04686" in report and "مخزّن: 800" in report and "مقاطع الإخراج: 2" in report
    assert len(report)<1024, report
    old=d/"legacy.csv"
    with old.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(LEGACY_FIELDS);w.writerow([""]*len(LEGACY_FIELDS))
    record_usage(old,"new","translation","gemini-helium",1,
                 {"total_input_tokens":1,"total_output_tokens":2,"total_thought_tokens":3,"total_tokens":6},1)
    with old.open(newline="",encoding="utf-8") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==2 and rows[0]["cached_tokens"]=="" and rows[1]["total_tokens"]=="6"

print("OFFLINE_SMOKE_PASS")


# Regression: only fixed diagnostic codes are stored for HTTP 400.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    ns={"json":json,"error_code":lambda e:400,"GeminiUnavailable":type("GeminiUnavailable",(Exception,),{}),
        "QuotaWait":type("QuotaWait",(Exception,),{})}
    exec(compile(ast.Module(body=[funcs["save_job_failure"]],type_ignores=[]),"diagnostic-smoke","exec"),ns)
    j={"dir":d,"failure_phase":"gemini_translation"}
    for message, expected in (("schema too complex; sentinel-private","SCHEMA_REJECTED"),
                              ("invalid thinking_level; sentinel-private","GENERATION_CONFIG_REJECTED"),
                              ("invalid argument; sentinel-private","INVALID_REQUEST")):
        result=ns["save_job_failure"](j,ValueError(message))
        assert result["provider_reason"]==expected
        assert "sentinel-private" not in (d/"last-job-failure.json").read_text()

# Figure-only pages: running headers are not translatable body prose.
from pdf_preservation import _check_sections, _render_figure_only, document_reply_html, _parts
from html_translation import source_figures
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as doc, pdf.open() as picture, pdf.open() as rendered:
        art=picture.new_page(width=350,height=420)
        art.insert_text((30,70),"Scientific diagram label",fontsize=18)
        png=art.get_pixmap().tobytes("png")
        for i in range(3):
            p=doc.new_page(width=595,height=842)
            p.insert_text((72,36),"University running header - not body",fontsize=10)
            if i==1:
                p.insert_image(pdf.Rect(100,150,450,570),stream=png)
            else:
                p.insert_text((72,250),"Heat transfer" if i==0 else "Thermal equilibrium",fontsize=18)
        assert _document_blocks(doc[1])==[]
        assert len(source_figures(doc)[2])==1
        payload={"pages":{str(i+1):{"text":{str(k):"انتقال الحرارة"
                 for k,(_,_,t) in enumerate(_document_blocks(p),1) if not _immutable(t)},
                 "figures":{}} for i,p in enumerate(doc)}}
        def parts():
            return _parts(document_reply_html(json.dumps(payload,ensure_ascii=False),doc),3)[0]
        assert _check_sections(parts(),doc)==(2,)
        payload["pages"]["2"]["figures"]={"1":[{"text":"تسمية الرسم العلمي","box":[80,100,850,200]}]}
        sections=parts()
        assert _check_sections(sections,doc)==()
        assert _render_figure_only(rendered,doc,doc[1],doc[1],sections[1],pdf.Archive(),source_figures(doc)[2])
        assert "University running header" in rendered[0].get_text()
        assert len(rendered[0].get_images())>=1
        payload["pages"]["2"]["figures"]={"1":[{"text":"untranslated","box":[80,100,850,200]}]}
        assert _check_sections(parts(),doc)==(2,)
        payload["pages"]["2"]["figures"]={"1":[]}
        assert _check_sections(parts(),doc)==()
        payload["pages"]["2"]["figures"]={"2":[]}
        assert _check_sections(parts(),doc)==(2,)

# Paragraph/list and same-line rendering contract; no real model calls.
from pdf_preservation import _sentence_ends, _document_layout, _inline_box, _with_list_marker, _check_sections, render_preserved_translation
from html_translation import _localized_crop
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as source:
        page=source.new_page(width=800,height=800)
        page.insert_text((60,80),"Title",fontname="hebo",fontsize=14)
        page.insert_text((60,110),"First. Second. Third. Fourth. Fifth. Sixth. Seventh. Eighth.",fontsize=12)
        page.insert_text((60,140),"1. First numbered item",fontsize=12)
        page.insert_text((76,154),"continued on a new physical line.",fontsize=12)
        page.insert_text((60,168),"2. Second numbered item",fontsize=12)
        page.insert_text((60,194),"-Apply reagent.",fontsize=12)
        page.insert_text((60,220),"- Rinse with water.",fontsize=12)
        page.insert_text((60,246),". Do not omit content.",fontsize=12)
        _,bands,blocks=_document_layout(page)
        texts=[t for _,_,t in blocks]
        assert texts==["Title","First. Second. Third. Fourth.",
                        "Fifth. Sixth. Seventh. Eighth.","1. First numbered item continued on a new physical line.",
                        "2. Second numbered item","-Apply reagent.","- Rinse with water.",". Do not omit content."],texts
        assert all(len(_sentence_ends(t))<=6 for t in texts)
        assert len(_sentence_ends("Use 1.5 mL. Dr. Smith measured it."))==2
        assert _inline_box(page,bands[0][0],780,"<p>عنوان</p>",pdf.Archive()) is not None
        assert _inline_box(page,bands[0][0],250,"<p>"+("ترجمة طويلة "*35)+"</p>",pdf.Archive()) is None
        assert _with_list_marker("<p>- غسل</p>","-Apply reagent.").count("-")==1
        payload={"pages":{"1":{"text":{str(i):"ترجمة اختبارية للنص الأصلي بدون تغيير" for i in range(1,len(blocks)+1)},"figures":{}}}}
        raw=document_reply_html(json.dumps(payload,ensure_ascii=False),source)
        sections,_=_parts(raw,1)
        assert _check_sections(sections,source)==()
        source.save(d/"source.pdf")
    render_preserved_translation(raw,d/"source.pdf",d/"translated.pdf",1,strict_pairs=True)
    with pdf.open(d/"translated.pdf") as out:
        assert len(out)>=1 and all(p.get_text().strip() for p in out)

# Crowded figure: a failed inline label must not discard successfully placed
# labels. Stripe-filled art needs the approved numbered key, not arrows over ink.
with pdf.open() as doc:
    page=doc.new_page(width=400,height=300)
    # Alternating stripes rule out painting over an occupied region.
    for x in range(0,400,8):
        page.draw_rect(pdf.Rect(x,0,x+4,300),fill=(.1,.2,.3),color=None)
    pix=page.get_pixmap(alpha=False)
    labels=[{"text":"التسمية الأولى","box":[100,100,350,200]},
            {"text":"التسمية الثانية","box":[600,650,850,750]}]
    translated=pdf.Pixmap(_localized_crop(pix,json.dumps(labels,ensure_ascii=False)))
    assert translated.width==pix.width and translated.height>pix.height
    assert translated.samples[:len(pix.samples)]==pix.samples  # no arrow or badge destroys original stripes

# Source color, size, bold and italic must survive actual Arabic PDF rendering.
from unicodedata import normalize
from arabic_style import font_css
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as source:
        page=source.new_page(width=595,height=842)
        page.insert_text((65,90),"Red bold heading",fontname="hebo",fontsize=18,color=(.7,0,0))
        page.insert_text((65,150),"Blue italic text",fontname="heit",fontsize=14,color=(0,0,.8))
        page.insert_text((65,210),"Plain scientific text",fontname="helv",fontsize=12)
        page.insert_text((186,210),"Important",fontname="hebo",fontsize=12,color=(.6,0,.5))
        assert len(_document_blocks(page))==3
        payload={"pages":{"1":{"text":{"1":"عنوان أحمر","2":"نص مائل أزرق",
                                            "3":"نص علمي [[S1]]مهم[[/S1]]"},"figures":{}}}}
        raw=document_reply_html(json.dumps(payload,ensure_ascii=False),source)
        assert "color:#b30000" in raw and "font-weight:bold" in raw and "font-style:italic" in raw
        assert "[[S1]]" not in raw and "color:#990080" in raw
        source.save(d/"source.pdf")
    render_preserved_translation(raw,d/"source.pdf",d/"result.pdf",1,strict_pairs=True)
    with pdf.open(d/"result.pdf") as out:
        spans=[s for p in out for b in p.get_text("dict")["blocks"] for l in b.get("lines",[]) for s in l["spans"]
               if re.search(r"[\u0621-\u064a]",normalize("NFKC",s["text"]))]
        assert any(s["color"]==0xb30000 and s["flags"]&16 and abs(s["size"]-18)<.1 for s in spans)
        assert any(s["color"]==0x0000cc and s["flags"]&2 and abs(s["size"]-14)<.1 for s in spans)
        assert any(s["color"]==0x990080 and s["flags"]&16 for s in spans)

# Expanded translated graphic is placed once, not appended as a second
# source/translation pair; the figure-only source page and header remain.
with pdf.open() as source,pdf.open() as artwork,pdf.open() as output:
    art=artwork.new_page(width=400,height=300)
    for x in range(0,400,8):
        art.draw_rect(pdf.Rect(x,0,x+4,300),fill=(.1,.2,.3),color=None)
    for i in range(3):
        page=source.new_page(width=595,height=842)
        page.insert_text((72,36),"Repeated source header",fontsize=10)
        if i==1:
            page.insert_image(pdf.Rect(100,150,500,450),pixmap=art.get_pixmap(alpha=False))
        else:
            page.insert_text((72,180),"Body text",fontsize=14)
    payload={"pages":{"2":{"text":{},"figures":{"1":[
        {"text":"التسمية الأولى","box":[100,100,350,200]},
        {"text":"التسمية الثانية","box":[600,650,850,750]}]}}}}
    raw=document_reply_html(json.dumps(payload,ensure_ascii=False),source)
    assert _render_figure_only(output,source,source[1],source[1],
             re.search(r'<section[^>]*>(.*?)</section>',raw,re.S)[1],pdf.Archive(),source_figures(source)[2])
    assert len(output)==1 and "Repeated source header" in output[0].get_text()

# Label callouts need a real arrowhead and visible contrast after scaling.
from html_translation import _draw_label_arrow
with pdf.open() as doc:
    page=doc.new_page(width=700,height=550)
    page.draw_rect(pdf.Rect(100,60,640,520),fill=(.16,.35,.37),color=None)
    _draw_label_arrow(page,pdf.Point(85,165),pdf.Point(320,165))
    strokes=page.get_drawings()[-4:]
    assert len(strokes)==4 and strokes[0]["color"]==(1.,1.,1.)
    assert strokes[0]["width"]>strokes[2]["width"]>=2.6
    assert strokes[2]["color"][0]>.7 and strokes[2]["color"][1]<.1
    assert len(strokes[3]["items"])==2  # two sides of the arrowhead


# Mixed scanned/text slides: review must be visibly reconstructed, and the
# translation must use THAT PDF for both text indexing and visual geometry.
from ocr_rebuild import build_page, prompt as rebuild_prompt
from documents import is_reconstructed_page
from pdf_preservation import render_preserved_translation, _check_sections, _document_layout
from html_translation import source_figures, _parts
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as illustration:
        p=illustration.new_page(width=960,height=540)
        p.insert_text((48,55),"Tissue slide",fontsize=22,color=(.1,.2,.7))
        p.draw_rect(pdf.Rect(570,185,860,330),fill=(.8,.9,.9),color=(0,0,0))
        p.insert_text((650,245),"Cell",fontsize=17)
        p.insert_text((55,140),"Left panel",fontsize=18)
        p.insert_text((610,140),"Right panel",fontsize=18)
        raster=p.get_pixmap()
    with pdf.open() as original:
        original.new_page(width=960,height=540).insert_text((60,95),"Ordinary digital page",fontsize=22)
        p=original.new_page(width=960,height=540)
        p.insert_image(p.rect,pixmap=raster)
        original.save(d/"original.pdf")
    job={"id":"mixed","mode":"translate","pages":(2,[1]),"dir":d,"file":d/"original.pdf"}
    payload={"page":2,"visuals":[[590,340,900,620]],"decorations":[],
             "lines":[{"text":"Tissue slide","html":"<b>Tissue slide</b>","box":[45,55,410,130],"font_size":40,"color":"#1933b3","inside_visual":False},
                      {"text":"Left panel","html":"Left panel","box":[50,215,310,285],"font_size":33,"color":"#000000","inside_visual":False},
                      {"text":"Right panel","html":"Right panel","box":[630,215,900,285],"font_size":33,"color":"#000000","inside_visual":False},
                      {"text":"Cell","html":"Cell","box":[660,405,760,480],"font_size":28,"color":"#000000","inside_visual":True}]}
    calls=[]
    def fake_ocr(j,original,missing):
        calls.append(tuple(missing))
        return {1:payload}
    ns={"pdf":pdf,"json":json,"fetch_ocr_pages":fake_ocr}
    exec(compile(ast.Module(body=[funcs["perform_ocr"]],type_ignores=[]),"mixed-smoke","exec"),ns)
    assert list(ns["perform_ocr"](job,[1]))==[2] and calls==[(1,)]
    with pdf.open(d/"prepared.pdf") as clean:
        assert is_reconstructed_page(clean[1]) and not is_reconstructed_page(clean[0])
        assert clean[0].get_text()=="Ordinary digital page\n"
        assert "Tissue slide" in clean[1].get_text()
        assert "Cell" not in clean[1].get_text()
        assert all(t["opacity"]>0 for t in clean[1].get_texttrace())
        assert len(clean[1].get_image_info())==1 and len(source_figures(clean)[2])==1
        _,_,blocks=_document_layout(clean[1])
        assert any(t=="Left panel" for _,_,t in blocks) and any(t=="Right panel" for _,_,t in blocks),blocks
        # Confirm actual crop and native text survive; independent panels
        # cannot be joined merely because they share a baseline.
        ar={str(k):"نص عربي واضح للترجمة العلمية" for k,(_,_,t) in enumerate(blocks,1) if not _immutable(t)}
        raw=document_reply_html(json.dumps({"pages":{
            "1":{"text":{"1":"صفحة رقمية عادية"},"figures":{}},
            "2":{"text":ar,"figures":{"1":[]}}}},ensure_ascii=False),clean)
        assert _check_sections(_parts(raw,2)[0],clean)==()
    render_preserved_translation(raw,d/"prepared.pdf",d/"translated.pdf",2,original_path=d/"prepared.pdf",strict_pairs=True)
    with pdf.open(d/"translated.pdf") as result:
        assert sum(len(p.get_image_info()) for p in result)>=1
        assert any("نص" in p.get_text() or any(ord(c)>=0x600 for c in p.get_text()) for p in result)
    assert "Never merge separate columns" in rebuild_prompt(1,[2],mixed=True)
    assert "Never merge separate columns" not in rebuild_prompt(1,[2])
    # Retry one scanned page without discarding native pages or changing order.
    assert list(ns["perform_ocr"](job,[1]))==[2] and calls==[(1,),(1,)]
    with pdf.open(d/"prepared.pdf") as clean:
        assert len(clean)==2 and clean[0].get_text()=="Ordinary digital page\n"
print("MIXED_OCR_REGRESSION_PASS")


# A failed OCR layout must never discard the other returned pages or make a
# second full request. The actual glyphs, rather than generous cells, matter.
from ocr_rebuild import MixedOCRCheck, check_code
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    source=d/"original.pdf"
    with pdf.open() as doc:
        for _ in range(3):
            p=doc.new_page(width=960,height=540)
            p.insert_text((50,50),"Synthetic image source")
        doc.save(source)
    def block(text,box,html=None):
        return {"text":text,"html":html or text,"box":box,"font_size":26,
                "color":"#000000","inside_visual":False}
    good={"page":2,"lines":[block("Alpha",[40,40,500,160]),
                            block("Beta",[360,40,900,160])],"visuals":[]}
    broken={"page":3,"lines":[block("Membrane",[40,40,500,160],"Wrong text")],"visuals":[]}
    fixed={"page":3,"lines":[block("Membrane",[40,40,500,160],"<b>Membrane</b>")],"visuals":[]}
    job={"id":"repair","mode":"translate","pages":(3,[1,2]),"dir":d,"file":source}
    attempts=[]
    def fake_ocr(j,original,indices):
        attempts.append((tuple(indices),dict(j.get("ocr_repair_codes",{}))))
        if indices==[1,2]:
            return {1:good,2:broken}
        assert indices==[2]
        assert j["ocr_repair_codes"]=={3:"OCR_TEXT_HTML_MISMATCH"}
        # Simulate a failed correction once, then a correct targeted retry.
        return {2:broken if len(attempts)==2 else fixed}
    ns={"pdf":pdf,"json":json,"fetch_ocr_pages":fake_ocr}
    exec(compile(ast.Module(body=[funcs["perform_ocr"]],type_ignores=[]),"ocr-repair-smoke","exec"),ns)
    try:
        list(ns["perform_ocr"](job,[1,2]))
    except MixedOCRCheck as exc:
        assert exc.failures=={3:"OCR_TEXT_HTML_MISMATCH"}
    else:
        raise AssertionError("a failed page must not be sent")
    assert (d/"ocr-rendered-v2-2.pdf").is_file()
    assert (d/"ocr-translation-rebuild-v1-3.json").is_file()
    assert not (d/"prepared.pdf").exists()
    assert attempts==[((1,2),{}),((2,),{3:"OCR_TEXT_HTML_MISMATCH"})]
    assert list(ns["perform_ocr"](job,[1,2]))==[2,3]
    assert attempts[-1]==((2,),{3:"OCR_TEXT_HTML_MISMATCH"}) and len(attempts)==3
    with pdf.open(d/"prepared.pdf") as clean:
        assert len(clean)==3 and "Alpha" in clean[1].get_text() and "Beta" in clean[1].get_text()
        assert "Membrane" in clean[2].get_text()
    # The previous perfectly valid OCR reply was reused, never charged again.
    assert check_code(ValueError("untrusted raw content"))=="OCR_INVALID_DATA"
    with pdf.open(source) as original,pdf.open() as review,pdf.open() as clean:
        try:
            build_page(original,review,clean,{"index":1,"lines":[block("Alpha",[40,40,500,160]),
                 block("Conflicting",[40,40,500,160])],"visuals":[]},mixed=True)
        except ValueError as exc:
            assert check_code(exc)=="OCR_TEXT_OVERLAP"
        else:
            raise AssertionError("real overlapping glyphs must be rejected")
print("OCR_TARGETED_REPAIR_PASS")


# OCR physical-page mapping, complete-row JSON recovery, and no automatic
# full retry on a completely rejected batch.
from ocr_rebuild import parse_mixed_reply,mixed_response_schema
assert parse_mixed_reply('{"pages":[{"page":1,"lines":[],"visuals":[]},{"page":2,"lines":')['pages']==[{"page":1,"lines":[],"visuals":[]}]
assert mixed_response_schema()["properties"]["pages"]["items"]["required"]==["page","lines","visuals"]
assert "html" not in mixed_response_schema()["properties"]["pages"]["items"]["properties"]["lines"]["items"]["required"]
assert "physical page number" in rebuild_prompt(2,[3,11],mixed=True)
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    src=d/"original.pdf"
    with pdf.open() as source:
        for n in range(4):
            source.new_page().insert_text((40,40),f"Source {n+1}")
        source.save(src)
    job={"id":"mixed-batch","mode":"translate","pages":(4,[1,3]),"dir":d,"file":src}
    def bad(index):
        return {"page":index,"visuals":[],"lines":[{"text":"Exact text","html":"Wrong","box":[20,20,600,200],
                         "font_size":20,"color":"#000","inside_visual":False}]}
    calls=[]
    def fake_request(j,contents,mode,count,source_page=None,**kw):
        calls.append(kw["ocr_pages"])
        with pdf.open(stream=contents,filetype="pdf") as subset:
            assert len(subset)==2 and "Source 2" in subset[0].get_text() and "Source 4" in subset[1].get_text()
        return {"pages":[bad(1),bad(2)]}
    ns={"pdf":pdf,"json":json,"model_request":fake_request}
    exec(compile(ast.Module(body=[funcs["fetch_ocr_pages"],funcs["perform_ocr"]],type_ignores=[]),"ocr-map-smoke","exec"),ns)
    try:
        list(ns["perform_ocr"](job,[1,3]))
    except MixedOCRCheck as exc:
        assert exc.failures=={2:"OCR_TEXT_HTML_MISMATCH",4:"OCR_TEXT_HTML_MISMATCH"},exc.failures
    else:
        raise AssertionError("invalid text must not be delivered")
    assert calls==[[2,4]],calls
    assert job["ocr_blocked_all"] and not (d/"prepared.pdf").exists()
    assert json.loads((d/"ocr-translation-rebuild-v1-4.json").read_text())["page"]==4
    # Explicit user retry after a reported complete failure can repair once.
    (d/"last-job-failure.json").write_text(json.dumps({"ocr_failures":{2:"OCR_TEXT_HTML_MISMATCH",4:"OCR_TEXT_HTML_MISMATCH"}}))
    def fixed_request(j,contents,mode,count,source_page=None,**kw):
        calls.append(kw["ocr_pages"])
        assert set(j["ocr_repair_codes"])=={2,4}
        rows=[bad(1),bad(2)]
        for row in rows:
            del row["lines"][0]["html"]
        return {"pages":rows}
    ns["model_request"]=fixed_request
    assert list(ns["perform_ocr"](job,[1,3]))==[2,4]
    assert calls==[[2,4],[2,4]]
    with pdf.open(d/"prepared.pdf") as clean:
        assert "Exact text" in clean[1].get_text() and "Exact text" in clean[3].get_text()
        assert "Source 1" in clean[0].get_text() and "Source 3" in clean[2].get_text()

# Exercise the message actually received by Telegram, not merely the renderer.
import asyncio
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    replies=[]
    class FakeTelegramError(Exception): pass
    class FakeProviderError(Exception): pass
    class FakeBot:
        async def send_message(self, chat, text, **kw):
            replies.append((text,kw))
    def fake_fail(j,pages):
        j["failure_phase"]="ocr_render"
        j["ocr_blocked_all"]=True
        raise MixedOCRCheck({3:"OCR_TEXT_FIT",11:"OCR_PAGE_MAP"})
        yield
    ns={"asyncio":asyncio,"json":json,"os":os,"TelegramError":FakeTelegramError,
        "GeminiUnavailable":FakeProviderError,"QuotaWait":FakeProviderError,
        "BackgroundPending":FakeProviderError,"BackgroundStopped":FakeProviderError,
        "PilotFailure":FakeProviderError,"NEEDS_REVIEW":"review",
        "perform_ocr":fake_fail,"persist":lambda *a:None,"nnext":lambda gen:next(gen,False),
        "transport_failure":lambda e:None,"error_code":lambda e:None,
        "token_report":lambda *a,**kw:"TOKEN_REPORT","keyboard":lambda rows,j:rows}
    exec(compile(ast.Module(body=[funcs["process"],funcs["save_job_failure"]],type_ignores=[]),"ocr-message-smoke","exec"),ns)
    j={"id":"diagnostics","mode":"translate","pages":(14,[2,10]),"dir":d,"chat":1,
       "model_result":{"status":"completed","codes":[],"max_output_tokens":65536}}
    asyncio.run(ns["process"](FakeBot(),j,"ocr"))
    notice,opts=replies[-1]
    assert "3: OCR_TEXT_FIT" in notice and "11: OCR_PAGE_MAP" in notice
    assert "RENDER_UNKNOWN" not in notice and "TOKEN_REPORT" in notice and "HTML" not in notice
    assert any(action=="convert" for row in opts["reply_markup"] for _,action in row)
print("OCR_DIAGNOSTIC_AND_BUDGET_PASS")

# Verify the actual provider request is structured only for mixed OCR, with
# bounded thinking, and that response text is saved before local JSON parsing.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    (d/"prompts").mkdir()
    (d/"prompts"/"ocr.txt").write_text("test prompt")
    calls=[]
    retry_waits=[]
    class OcrClient:
        def __init__(self,**kw):
            self.interactions=SimpleNamespace(create=self.create)
        def create(self,**kw):
            calls.append(kw)
            if len(calls)%4:
                raise Probe503()
            return SimpleNamespace(status="completed",output_text='{"pages":[{"page":1,"lines":[],"visuals":[]}]}',
                                   usage={"total_input_tokens":1,"total_output_tokens":1})
        def close(self): pass
    ns={"ROOT":d,"DATA":d,"pdf":pdf,"json":json,"re":re,"base64":base64,"time":time,
        "os":SimpleNamespace(environ={"GEMINI_OCR_MODEL":"gemini-helium","GEMINI_API_KEY":"synthetic"}),
        "genai":SimpleNamespace(Client=OcrClient,types=SimpleNamespace(HttpOptions=lambda **k:k,HttpRetryOptions=lambda **k:k)),
        "reserve":lambda *a:None,"limits_file":lambda *a:(),"call_with_service_retry":lambda fn,**kw:probe_retry(fn,sleep=retry_waits.append,**kw),
        "register_429":lambda *a:None,"record_usage":lambda *a,**kw:None,
        "model_result":lambda a,b:{"status":a.status,"codes":[],"max_output_tokens":b}}
    exec(compile(ast.Module(body=[funcs["model_request"]],type_ignores=[]),"ocr-provider-smoke","exec"),ns)
    job={"id":"mixed","mode":"translate","dir":d}
    assert "pages" in ns["model_request"](job,b"synthetic","ocr",1,ocr_pages=[4])
    assert calls[-1]["generation_config"]=={"max_output_tokens":65536,"thinking_level":"medium"}
    assert calls[-1]["response_format"]["schema"]==mixed_response_schema()
    assert len(list(d.glob("ocr-raw-*.json")))==1
    job["mode"]="ocr"
    assert "pages" in ns["model_request"](job,b"synthetic","ocr",1,ocr_pages=[4])
    assert "generation_config" not in calls[-1] and "response_format" not in calls[-1]
    assert len(list(d.glob("ocr-raw-*.json")))==1
    assert len(calls)==8 and retry_waits==[30,60,120]*2
print("OCR_PROVIDER_REQUEST_PASS")
print("STANDARD_TRANSLATION_AND_OCR_FOUR_503_ATTEMPTS_PASS")


# Gemini review: token-limited incomplete responses without usable pages are
# distinct from valid completed responses with invalid physical page mapping.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    (d/"prompts").mkdir()
    (d/"prompts"/"ocr.txt").write_text("test")
    response=SimpleNamespace(status="incomplete",output_text='{"pages":[{"page":1,"lines":',
        usage={"total_input_tokens":1,"total_output_tokens":1})
    class CutClient:
        def __init__(self,**kw):
            self.interactions=SimpleNamespace(create=lambda **kw:response)
        def close(self): pass
    ns={"ROOT":d,"DATA":d,"pdf":pdf,"json":json,"re":re,"base64":base64,"time":time,
        "os":SimpleNamespace(environ={"GEMINI_OCR_MODEL":"gemini-helium","GEMINI_API_KEY":"synthetic"}),
        "genai":SimpleNamespace(Client=CutClient,types=SimpleNamespace(HttpOptions=lambda **k:k,HttpRetryOptions=lambda **k:k)),
        "reserve":lambda *a:None,"limits_file":lambda *a:(),"call_with_service_retry":lambda fn,**kw:fn(),
        "register_429":lambda *a:None,"record_usage":lambda *a,**kw:None,
        "model_result":lambda a,b:{"status":a.status,"codes":["MAX_OUTPUT_TOKENS"],"max_output_tokens":b}}
    selected=[n for n in bot_tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in {"ModelIncomplete","model_request","fetch_ocr_pages"}]
    exec(compile(ast.Module(body=selected,type_ignores=[]),"ocr-incomplete-review","exec"),ns)
    job={"id":"cut","mode":"translate","dir":d}
    try:
        ns["model_request"](job,b"synthetic","ocr",2,ocr_pages=[3,11])
    except ns["ModelIncomplete"]:
        pass
    else:
        raise AssertionError("truncation before first page must be MODEL_INCOMPLETE")
    assert len(list(d.glob("ocr-raw-*.json")))==1
    response.output_text='{"pages":[{"page":1,"lines":[{"text":"Valid"}],"visuals":[]},{"page":2,"lines":'
    assert len(ns["model_request"](job,b"synthetic","ocr",2,ocr_pages=[3,11])["pages"])==1
    with pdf.open() as original:
        for _ in range(11):
            original.new_page()
        assert set(ns["fetch_ocr_pages"](job,original,[2,10]))=={2}
        response.output_text='{"pages":[{"page":99,"lines":[{"text":"Not mapped"}],"visuals":[]}]}'
        try:
            ns["fetch_ocr_pages"](job,original,[2,10])
        except ns["ModelIncomplete"]:
            pass
        else:
            raise AssertionError("incomplete response without usable mapped pages must not be OCR_PAGE_MAP")
        response.status="completed"
        assert ns["fetch_ocr_pages"](job,original,[2,10])=={}
print("OCR_INCOMPLETE_REVIEW_PASS")

# A prior failed OCR on this order is a user retry; changed error codes or
# page numbers must not prevent correction of an entirely cached batch.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    src=d/"original.pdf"
    with pdf.open() as source:
        for n in range(4):
            source.new_page().insert_text((40,40),f"Source {n+1}")
        source.save(src)
    job={"id":"review-retry","mode":"translate","pages":(4,[1,3]),"dir":d,"file":src}
    def row(index,broken=True):
        return {"page":index,"index":index-1,"visuals":[],"lines":[{"text":"Exact text","html":"Wrong" if broken else "Exact text",
               "box":[20,20,600,200],"font_size":20,"color":"#000000","inside_visual":False}]}
    for p in (2,4):
        (d/f"ocr-translation-rebuild-v1-{p}.json").write_text(json.dumps(row(p)))
    # The earlier failure was on a different page with a different reason.
    (d/"last-job-failure.json").write_text(json.dumps({"ocr_failures":{"2":"OCR_TEXT_FIT"}}))
    calls=[]
    def fake_request(j,original,indices):
        calls.append(tuple(indices))
        assert j["ocr_repair_codes"]=={2:"OCR_TEXT_HTML_MISMATCH",4:"OCR_TEXT_HTML_MISMATCH"}
        return {i:row(i+1,False) for i in indices}
    ns={"pdf":pdf,"json":json,"fetch_ocr_pages":fake_request}
    exec(compile(ast.Module(body=[funcs["perform_ocr"]],type_ignores=[]),"ocr-changed-error-review","exec"),ns)
    assert list(ns["perform_ocr"](job,[1,3]))==[2,4]
    assert calls==[(1,3)]
    # A new full request after a previous failure can still not cause a
    # second full request in the same click.
    (d/"prepared.pdf").unlink()
    for p in (2,4):
        (d/f"ocr-translation-rebuild-v1-{p}.json").unlink()
        (d/f"ocr-rendered-v2-{p}.pdf").unlink()
    calls=[]
    def failed_request(j,original,indices):
        calls.append(tuple(indices))
        return {i:row(i+1) for i in indices}
    ns["fetch_ocr_pages"]=failed_request
    try:
        list(ns["perform_ocr"](job,[1,3]))
    except MixedOCRCheck:
        pass
    else:
        raise AssertionError("invalid fresh batch should not deliver")
    assert calls==[(1,3)] and job["ocr_blocked_all"]
print("OCR_EXPLICIT_RETRY_REVIEW_PASS")

# Partial interrupted output is retained; the missing source pages carry the
# specific incomplete code rather than a misleading physical-map code.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    src=d/"original.pdf"
    with pdf.open() as source:
        source.new_page().insert_text((40,40),"One")
        source.new_page().insert_text((40,40),"Two")
        source.save(src)
    job={"id":"partial-cut","mode":"translate","pages":(2,[0,1]),"dir":d,"file":src}
    calls=[]
    def partial_fetch(j,original,indices):
        calls.append(tuple(indices))
        if len(calls)==1:
            j["model_result"]={"status":"incomplete"}
            return {0:{"page":1,"visuals":[],"lines":[{"text":"First page","box":[20,20,600,200],
                     "font_size":20,"color":"#000000","inside_visual":False}]}}
        assert j["ocr_repair_codes"]=={2:"OCR_MODEL_INCOMPLETE"}
        j["model_result"]={"status":"completed"}
        return {1:{"page":2,"visuals":[],"lines":[{"text":"Second page","box":[20,20,600,200],
                  "font_size":20,"color":"#000000","inside_visual":False}]}}
    ns={"pdf":pdf,"json":json,"fetch_ocr_pages":partial_fetch}
    exec(compile(ast.Module(body=[funcs["perform_ocr"]],type_ignores=[]),"ocr-partial-code-review","exec"),ns)
    assert list(ns["perform_ocr"](job,[0,1]))==[1,2] and calls==[(0,1),(1,)]
print("OCR_PARTIAL_CODE_REVIEW_PASS")

# On an explicit retry with a missing page and a cached failed page, the
# newly sent page is not charged twice even if the whole batch still fails.
with tempfile.TemporaryDirectory() as d:
    d=Path(d);src=d/"original.pdf"
    with pdf.open() as source:
        source.new_page().insert_text((40,40),"One")
        source.new_page().insert_text((40,40),"Two")
        source.save(src)
    job={"id":"mixed-retry","mode":"translate","pages":(2,[0,1]),"dir":d,"file":src}
    def row(i,valid=False):
        return {"page":i+1,"index":i,"visuals":[],"lines":[{"text":"Exact","html":"Exact" if valid else "Wrong",
               "box":[20,20,600,200],"font_size":20,"color":"#000000","inside_visual":False}]}
    (d/"ocr-translation-rebuild-v1-1.json").write_text(json.dumps(row(0)))
    (d/"last-job-failure.json").write_text(json.dumps({"ocr_failures":{"1":"OCR_TEXT_FIT","2":"OCR_PAGE_MAP"}}))
    calls=[]
    def fetch(j,original,indices):
        calls.append(tuple(indices))
        if indices==[1]:
            return {1:row(1)}
        assert indices==[0] and j["ocr_repair_codes"]=={1:"OCR_TEXT_HTML_MISMATCH"}
        return {0:row(0,True)}
    ns={"pdf":pdf,"json":json,"fetch_ocr_pages":fetch}
    exec(compile(ast.Module(body=[funcs["perform_ocr"]],type_ignores=[]),"ocr-mixed-cached-retry","exec"),ns)
    try:
        list(ns["perform_ocr"](job,[0,1]))
    except MixedOCRCheck as e:
        assert e.failures=={2:"OCR_TEXT_HTML_MISMATCH"}
    else:
        raise AssertionError("the rejected fresh page must remain pending")
    assert calls==[(1,),(0,)] and (d/"ocr-rendered-v2-1.pdf").exists()
print("OCR_CACHED_AND_FRESH_RETRY_PASS")


# Slide-only paired copy path: preserve source and graphics, real Arabic text.
from slide_bilingual import slide_copy_layout,render_slide_pairs,SlideCopyCheck,slide_schema,parse_slide_reply
from PIL import Image
import numpy as np
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    original=d/"slide.pdf"
    with pdf.open() as native:
        p=native.new_page(width=960,height=540)
        p.draw_rect(pdf.Rect(20,20,940,520),fill=(.93,.8,.9),color=(.4,.3,.6))
        p.draw_rect(pdf.Rect(30,120,270,370),fill=(.2,.7,.8),color=None)
        p.insert_text((340,90),"Types of Cartilage",fontsize=24,fontname="hebo")
        p.insert_text((340,170),"General features",fontsize=20,fontname="hebo")
        pix=p.get_pixmap(matrix=pdf.Matrix(2,2),alpha=False)
        with pdf.open() as doc:
            doc.insert_pdf(native)
            doc.new_page(width=960,height=540).insert_image(p.rect,pixmap=pix)
            doc.save(original)
    def coord(r):
        return [round(r[0]/960*1000),round(r[1]/540*1000),round(r[2]/960*1000),round(r[3]/540*1000)]
    with pdf.open(original) as source:
        assert slide_copy_layout(source)
        boxes=[]
        for block in source[0].get_text("dict")["blocks"]:
            for line in block.get("lines",[]):
                text="".join(s["text"] for s in line["spans"])
                r=pdf.Rect(line["bbox"])+pdf.Rect(-3,-3,3,3)
                boxes.append({"original":text,"arabic":{"Types of Cartilage":"أنواع الغضاريف","General features":"السمات العامة"}[text],
                    "box":coord(r),"target":coord(r+pdf.Rect(0,0,60,0)),"color":"#000000",
                    "font_size":round(line["spans"][0]["size"]/540*1000),"bold":True,"align":"right"})
        assert not source[1].get_text().strip()
        original_pixels=[p.get_pixmap().samples for p in source]
    payload={i:{"page":i,"blocks":boxes} for i in (1,2)}
    render_slide_pairs(original,d/"paired.pdf",payload)
    with pdf.open(d/"paired.pdf") as out:
        assert len(out)==4
        for n in (0,1):
            assert out[n*2].get_pixmap().samples==original_pixels[n]
            translated=out[n*2+1]
            assert any("\u0600"<=c<="\u06ff" or "\ufe70"<=c<="\ufeff" for c in translated.get_text())
            assert all(t["opacity"]>0 for t in translated.get_texttrace())
            assert "Types of Cartilage" not in translated.get_text()
            # The photograph/graphic region must remain its original color.
            pix=translated.get_pixmap(clip=pdf.Rect(50,150,250,340))
            assert max(abs(a-b) for a,b in zip(pix.pixel(20,20),(51,178,204)))<=5
    with pdf.open() as ordinary:
        ordinary.new_page(width=595,height=842);assert not slide_copy_layout(ordinary)
    with pdf.open() as ordinary:
        ordinary.new_page(width=842,height=595);assert not slide_copy_layout(ordinary)
    with pdf.open() as classic:
        classic.new_page(width=720,height=540);assert slide_copy_layout(classic)
    try:
        render_slide_pairs(original,d/"bad.pdf",{1:payload[1]})
    except SlideCopyCheck as exc:
        assert exc.slide_failures=={2:"slide_page_map"}
    else:
        raise AssertionError("missing page must not be delivered")
    assert not (d/"bad.pdf").exists()
    assert parse_slide_reply('{"pages":[{"page":1,"blocks":[]},{"page":2,"blocks":',2)=={1:{"page":1,"blocks":[]}}
    # Misregistered AI rectangles must be snapped to independent local words,
    # so the visible raster copy cannot carry the English from the old boxes.
    shifted=[{**b,"box":[b["box"][0]+25,b["box"][1]+30,b["box"][2]+25,b["box"][3]+30]} for b in boxes]
    render_slide_pairs(original,d/"misregistered.pdf",{1:{"page":1,"blocks":shifted},2:{"page":2,"blocks":shifted}})
    with pdf.open(d/"misregistered.pdf") as out:
        assert out[0].get_pixmap().samples==original_pixels[0]
        assert out[2].get_pixmap().samples==original_pixels[1]
        from slide_geometry import raster_words
        scan=out[3].get_pixmap(matrix=pdf.Matrix(2,2),colorspace=pdf.csRGB,alpha=False)
        pixels=np.array(Image.frombytes("RGB",(scan.width,scan.height),scan.samples))
        assert not any(w[0] in ("cartilage","general","features") for w in raster_words(pixels,out[3].rect))
    with pdf.open() as white:
        p=white.new_page(width=960,height=540)
        p.insert_text((30,90),"First ",fontsize=30,color=(0,0,0))
        p.insert_text((98,90),"red text",fontsize=30,color=(1,0,0),fontname="hebo")
        p.insert_text((30,160),"Second statement",fontsize=30)
        white.save(d/"white.pdf")
    native_rows=[{"original":"First red text","arabic":"أول نص أحمر","box":coord((25,55,245,100)),
        "color":"#000000","font_size":56,"align":"left","runs":[
          {"original":"First","arabic":"أول ","color":"#000000"},
          {"original":"red text","arabic":"نص أحمر","color":"#000000"}]},
        {"original":"Second statement","arabic":"الجملة الثانية","box":coord((25,120,280,170)),"color":"#000000","font_size":56,"align":"left"}]
    render_slide_pairs(d/"white.pdf",d/"white-out.pdf",{1:{"page":1,"blocks":native_rows}})
    with pdf.open(d/"white-out.pdf") as result:
        spans=[sp for b in result[1].get_text("dict")["blocks"] for line in b.get("lines",[]) for sp in line["spans"]]
        assert any(sp["color"]==0xff0000 and sp["flags"]&16 for sp in spans)
        assert max(sp["bbox"][2] for sp in spans)>920
        assert min(sp["bbox"][0] for sp in spans)>600
        assert not any("First" in sp["text"] or "Second" in sp["text"] for sp in spans)

    # A bad optional target must not discard an otherwise valid page.
    bad_targets=({**boxes[0],"target":[0,0,5,5]}, {**boxes[0],"target":[0,0,1001]},
                 {**boxes[0],"target":[0,0,1000,1000]})
    from slide_bilingual import _rect,_target_rect
    with pdf.open(original) as doc:
        page=doc[0]
        r=_rect(page,boxes[0]["box"])
        assert all(_target_rect(page,b,r)==r for b in bad_targets)
        assert _rect(page,[-1,10.5,1001,50]).x0==0
        assert _rect(page,[-1,10.5,1001,50]).x1==page.rect.width
        for invalid in ([500,10,20,50],[-50,10,20,50],[0,0,1],[0,0,0,0]):
            try:
                _rect(page,invalid)
            except ValueError as exc:
                assert str(exc)=="slide_source_box"
            else:
                raise AssertionError("unsafe source box accepted")
    alternate={1:{"page":1,"blocks":[bad_targets[0],boxes[1]]},2:payload[2]}
    render_slide_pairs(original,d/"target-repaired.pdf",alternate)
    with pdf.open(d/"target-repaired.pdf") as out:
        assert len(out)==4 and out[0].get_pixmap().samples==original_pixels[0]
        assert "Types of Cartilage" not in out[1].get_text()
    impossible={1:{"page":1,"blocks":[{**boxes[0],"box":[900,20,100,50]},boxes[1]]},2:payload[2]}
    try:
        render_slide_pairs(original,d/"unsafe.pdf",impossible)
    except SlideCopyCheck as exc:
        assert exc.slide_failures=={1:"slide_source_box"}
    else:
        raise AssertionError("unsafe erase must not be delivered")
    assert not (d/"unsafe.pdf").exists()
# Dense, small text with an exact glyph box on a flat colored label.
# Dilation previously consumed nearly the whole box and falsely rejected it.
from slide_bilingual import erase_text
from PIL import ImageDraw, ImageFont
canvas=Image.new("RGB",(300,80),(246,220,235))
draw=ImageDraw.Draw(canvas)
draw.text((20,20),"Organized lamellae",fill=(18,21,43),
          font=ImageFont.truetype("DejaVuSans-Bold.ttf",12))
original_pixels=np.array(canvas)
ys,xs=np.where(np.any(original_pixels!=[246,220,235],axis=2))
tight=pdf.Rect(xs.min(),ys.min(),xs.max()+1,ys.max()+1)
edited=original_pixels.copy()
assert erase_text(edited,tight,pdf.Rect(0,0,300,80),"#12152b")>0
assert np.max(np.abs(edited.astype(int)-[246,220,235]))<=10
assert np.array_equal(edited[:int(tight.y0)],original_pixels[:int(tight.y0)])
assert np.array_equal(edited[int(tight.y1):],original_pixels[int(tight.y1):])
# A uniformly ink-colored rectangle has no verified background and must
# not be painted over just because the provider marked it as a text box.
uncertain=np.zeros((20,40,3),np.uint8)
before=uncertain.copy()
try:
    erase_text(uncertain,pdf.Rect(0,0,40,20),pdf.Rect(0,0,40,20),"#000000")
except ValueError as exc:
    assert str(exc)=="slide_mask_uncertain"
else:
    raise AssertionError("unverified background accepted")
assert np.array_equal(uncertain,before)
# Occluded native title must not be preferred over the visible image.
from slide_geometry import native_words
from slide_bilingual import _safe_erase_rect
with pdf.open() as hidden:
    p=hidden.new_page(width=960,height=540)
    p.insert_text((100,100),"HIDDEN TITLE",fontsize=32)
    overlay=Image.new("RGB",(960,540),"white")
    from io import BytesIO
    buf=BytesIO();overlay.save(buf,format="PNG")
    p.insert_image(p.rect,stream=buf.getvalue(),overlay=True)
    p.insert_text((100,480),"VISIBLE FOOTER",fontsize=24)
    assert [w[0] for w in native_words(p)]==["visible","footer"]
    # Only padding overlaps the neighboring glyph box.
    q=_safe_erase_rect(p,pdf.Rect(10,10,50,30),[pdf.Rect(10,31,50,35)])
    assert q.y1<=31.8
    try:_safe_erase_rect(p,pdf.Rect(10,10,50,35),[pdf.Rect(10,25,50,34)])
    except ValueError as e:assert str(e)=="slide_box_overlap"
    else:raise AssertionError("actual source overlap accepted")
# Source-ID guided native text uses exact source style, even when Gemini
# sends an unusable color or its full Arabic paragraph differs from the
# individually translated, complete source style fragments.
from slide_bilingual import native_plan,_normalize_color
assert _normalize_color("RGB(255, 0, 0)")=="#ff0000"
assert _normalize_color(" black ")=="#000000"
assert _normalize_color("FF0000")=="#ff0000"
assert _normalize_color("#f00")=="#ff0000"
assert _normalize_color("unknown-color") is None
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as src:
        p=src.new_page(width=960,height=540)
        p.insert_text((50,100),"First ",fontsize=30)
        p.insert_text((120,100),"red text",fontsize=30,color=(1,0,0),fontname="hebo")
        p.insert_text((50,200),"Second statement",fontsize=30)
        plan=native_plan(p)
        assert len(plan)==2 and len(plan[0]["fragments"])==2
        src.save(d/"native.pdf")
    rows=[{"source_id":1,"original":"approximate model transcription","arabic":"نص مترجم", "box":[0,0,1,1],"color":"unknown","font_size":30,"align":"right",
           "runs":[{"style_id":1,"original":"First","arabic":"أول ","color":"black"},
                   {"style_id":2,"original":"red text","arabic":"نص أحمر","color":"black"}]},
          {"source_id":2,"original":"Second","arabic":"العبارة الثانية","box":[0,0,1,1],"color":"unknown","font_size":30}]
    render_slide_pairs(d/"native.pdf",d/"native-out.pdf",{1:{"page":1,"blocks":rows}})
    with pdf.open(d/"native-out.pdf") as out:
        spans=[sp for b in out[1].get_text("dict")["blocks"] for l in b.get("lines",[]) for sp in l["spans"]]
        assert any(sp["color"]==0xff0000 and sp["flags"]&16 for sp in spans)
        assert "First" not in out[1].get_text()
print("SLIDE_PAIR_RENDER_PASS")

# Exercise offer and translation dispatch without importing the bot or any
# credentials. OCR and ordinary PDF flows are protected by the previous suite.
with tempfile.TemporaryDirectory() as d:
    d=Path(d); src=d/"original.pdf"
    with pdf.open() as doc:
        doc.new_page(width=960,height=540).insert_text((150,100),"Hello slide",fontsize=24)
        doc.save(src)
    sample={"pages":[{"page":1,"blocks":[{"original":"Hello slide","arabic":"مرحباً بالسلايد","box":[152,125,330,205],
                "target":[150,125,400,207],"color":"#000000","font_size":40,"bold":False}]}]}
    calls=[]
    def request(j,contents,mode,count,**kw):
        calls.append((mode,count,kw))
        return json.dumps(sample,ensure_ascii=False)
    ns={"pdf":pdf,"json":json,"hashlib":hashlib,"model_request":request}
    exec(compile(ast.Module(body=[funcs["perform_slide_translation"],funcs["perform_translation"]],type_ignores=[]),"slide-dispatch","exec"),ns)
    job={"id":"slide","mode":"translate","slide_copy":True,"pages":(1,[0]),"dir":d,"file":src}
    assert list(ns["perform_translation"](job,"pdf"))==[1]
    assert calls==[("translate",1,{})]
    assert (d/"slide-copy-response.json").is_file()
    assert list(ns["perform_translation"](job,"pdf"))==[1] and len(calls)==1
    with pdf.open(d/"translation-html.pdf") as out:
        assert len(out)==2
print("SLIDE_COPY_DISPATCH_PASS")

# Actual request routing: slides use direct spatial translation JSON; regular
# PDF/standalone OCR behavior remains covered by the preceding tests.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as source:
        source.new_page(width=960,height=540).insert_text((150,100),"Slide test")
        contents=source.tobytes()
    calls=[]
    class MockSlideClient:
        def __init__(self,**kw):
            self.interactions=SimpleNamespace(create=self.create)
        def create(self,**kw):
            calls.append(kw)
            return SimpleNamespace(status="completed",output_text='{"pages":[{"page":1,"blocks":[]}]}',usage={})
        def close(self): pass
    ns={"ROOT":d,"DATA":d,"pdf":pdf,"json":json,"re":re,"base64":base64,"time":time,
        "os":SimpleNamespace(environ={"GEMINI_TRANSLATION_MODEL":"gemini-helium","GEMINI_API_KEY":"synthetic"}),
        "genai":SimpleNamespace(Client=MockSlideClient,types=SimpleNamespace(HttpOptions=lambda **k:k,HttpRetryOptions=lambda **k:k)),
        "reserve":lambda *a:None,"limits_file":lambda *a:(),"call_with_service_retry":lambda fn,**kw:fn(),
        "register_429":lambda *a:None,"record_usage":lambda *a,**kw:None,
        "model_result":lambda a,b:{"status":a.status,"codes":[],"max_output_tokens":b}}
    exec(compile(ast.Module(body=[funcs["model_request"]],type_ignores=[]),"slide-request-smoke","exec"),ns)
    j={"mode":"translate","id":"slide","dir":d,"slide_copy":True,"pages":(1,[0])}
    assert json.loads(ns["model_request"](j,contents,"translate",1))["pages"][0]["page"]==1
    call=calls[-1]
    assert call["response_format"]["schema"]==slide_schema()
    assert "Arabic-only copy" in call["input"][1]["text"]
    assert base64.b64decode(call["input"][0]["data"])==contents
    assert call["generation_config"]=={"max_output_tokens":65536,"thinking_level":"medium"}
    # A repair sends only failed physical slides, then maps the returned
    # physical numbering back to original IDs without resending good pages.
    with pdf.open() as deck:
        for i in range(1,5):
            deck.new_page(width=960,height=540).insert_text((150,100),f"Unique slide {i}")
        all_bytes=deck.tobytes()
    j["pages"]=(4,[])
    j["slide_repair_codes"]={"2":"slide_text_fit","4":"slide_geometry_missing"}
    repaired=json.loads(ns["model_request"](j,all_bytes,"translate",4,repair_pages=(2,4)))
    assert repaired["pages"][0]["page"]==2
    call=calls[-1]
    with pdf.open(stream=base64.b64decode(call["input"][0]["data"]),filetype="pdf") as subset:
        assert len(subset)==2 and "Unique slide 2" in subset[0].get_text() and "Unique slide 4" in subset[1].get_text()
    assert "physical attachment order" in call["input"][1]["text"]
    saved=list(d.glob("slide-copy-repair-raw-*.json"))
    assert len(saved)==1 and json.loads(saved[0].read_text())["scope"]==[2,4]
    assert json.loads(json.loads(saved[0].read_text())["raw"])["pages"][0]["page"]==1
    charged=[]
    ns["record_usage"]=lambda *a,**kw:charged.append(a)
    MockSlideClient.create=lambda self,**kw:SimpleNamespace(status="completed",output_text="malformed repair",usage={})
    try:ns["model_request"](j,all_bytes,"translate",4,repair_pages=(2,4))
    except ValueError as error:assert str(error)=="slide_page_map"
    else:raise AssertionError("malformed repair was accepted")
    assert len(charged)==1
    preserved=[json.loads(path.read_text()) for path in d.glob("slide-copy-repair-raw-*.json")]
    assert len(preserved)==2 and {"scope":[2,4],"raw":"malformed repair"} in preserved
print("SLIDE_DIRECT_PROVIDER_PASS")
print("SLIDE_MALFORMED_REPAIR_RAW_PRESERVED_PASS")

# Confirm the mixed scanned deck receives direct PDF and does not incur a
# separate OCR quote. Portrait documents still receive the old convert action.
import asyncio
class MockOffer:
    def __init__(self): self.msg=[]
    async def send_message(self, chat,text,**kw): self.msg.append((text,kw))
ns={"setting_number":lambda key:250 if "IQD" in key else 10,
    "keyboard":lambda rows,j:rows}
exec(compile(ast.Module(body=[funcs["quote"],funcs["offer"]],type_ignores=[]),"slide-offer-smoke","exec"),ns)
b=MockOffer()
j={"id":"slide-quote","mode":"translate","chat":1,"slides":True,"slide_copy":True,"pages":(2,[1]),"speed":"standard"}
asyncio.run(ns["offer"](b,j))
assert "المجموع: 250 د.ع" in b.msg[-1][0] and "لا يوجد تحويل OCR منفصل" in b.msg[-1][0]
assert b.msg[-1][1]["reply_markup"][0][0][1]=="pdf"
j={"id":"normal-quote","mode":"translate","chat":1,"pages":(2,[1]),"speed":"standard"}
asyncio.run(ns["offer"](b,j))
assert "المجموع: 750 د.ع" in b.msg[-1][0] and b.msg[-1][1]["reply_markup"][0][0][1]=="convert"
print("SLIDE_ONLY_OFFER_PASS")

# A redundant same-style run must not replace or truncate the full Arabic
# paragraph, and a conflicting real emphasis must still require correction.
from slide_bilingual import _text_story, _compact
from collections import Counter
row={"arabic":"أنواع الغضاريف الثلاثة","color":"#222222","bold":True,"align":"center","_slide_block_index":2,
     "runs":[{"arabic":"أنواع الغضاريف","color":"#222222","bold":True}]}
with pdf.open() as test:
    p=test.new_page(width=500,height=80)
    spare,_=p.insert_htmlbox(p.rect,_text_story(row,22,pdf.Archive()))
    assert spare>=0 and Counter(_compact(p.get_text()))==Counter(_compact(row["arabic"]))
    contrasting={**row,"runs":[{**row["runs"][0],"color":"#ff0000"}]}
    try:_text_story(contrasting,22,pdf.Archive())
    except ValueError as e:assert str(e)=="slide_style_missing_b2"
    else:raise AssertionError("mixed emphasis discarded")
# Re-measure conflicting OCR boxes using independent, complete lexical
# matches; a genuinely overlapping reading remains rejected.
import slide_geometry as geo
import numpy as np
old_raster=geo.raster_words
try:
    with pdf.open() as demo:
        page=demo.new_page(width=300,height=200)
        rows=[(pdf.Rect(40,10,260,60),{"original":"Large title"}),
              (pdf.Rect(100,45,160,75),{"original":"Small label"})]
        overlap=[(pdf.Rect(40,10,260,60),rows[0][1],[pdf.Rect(40,10,260,60)]),
                 (pdf.Rect(100,45,160,75),rows[1][1],[pdf.Rect(100,45,160,75)])]
        geo.raster_words=lambda image,rect,psm=6:[("large",pdf.Rect(45,13,110,31),(1,1),96),("title",pdf.Rect(120,13,185,31),(1,1),96)]
        refined=geo._refine_overlapping_regions(page,rows,overlap,np.full((400,600,3),255,np.uint8))
        assert refined[0][0].y1==31 and (refined[0][0]&refined[1][0]).is_empty
finally:geo.raster_words=old_raster
print("SLIDE_STYLE_AND_CONFLICT_RECOVERY_PASS")

# Small two-line callout next to repeated words: global OCR may miss the
# first line, but an independently reread narrow crop can restore it.
from PIL import Image as PILImage, ImageDraw, ImageFont
with pdf.open() as sample:
    page=sample.new_page(width=400,height=240)
    canvas=PILImage.new("RGB",(800,480),(248,220,232))
    pen=ImageDraw.Draw(canvas)
    face=ImageFont.truetype("DejaVuSans.ttf",27)
    pen.text((192,180),"Marrow",font=face,fill=(12,12,12))
    pen.text((198,214),"spaces",font=face,fill=(12,12,12))
    pen.text((450,180),"Irregular marrow spaces",font=face,fill=(12,12,12))
    pixels=np.array(canvas)
    hint=pdf.Rect(93,88,166,125)
    global_words=[("spaces",pdf.Rect(96,105,154,122),(1,1),74)]
    found,_=geo.locate(page,[(hint,{"original":"Marrow spaces"})],global_words,pixels)
    assert found[0][0].y0<104 and found[0][0].y1>115
print("SLIDE_SMALL_MULTILINE_RECOVERY_PASS")

# Regression: tight ownership, dark banners, local reservations and short token verification.
import pymupdf as p
import slide_geometry as g
import numpy as np
from PIL import Image,ImageDraw,ImageFont
with p.open() as d:
 page=d.new_page(width=960,height=540)
 rows=[(p.Rect(590,246,850,272),{'original':'Irregular marrow spaces'}),(p.Rect(560,275,618,309),{'original':'Marrow spaces'})]
 det=[('irregular',p.Rect(600,250,672,268),(1,1),95),('marrow',p.Rect(675,250,736,268),(1,1),95),
      ('marrow',p.Rect(565,278,612,291),(2,1),96),('spaces',p.Rect(565,293,612,306),(2,2),96)]
 located,used=g.locate(page,rows,det)
 assert located[0][0].y1 <= 272 and located[1][0].y0>=275 and (located[0][0]&located[1][0]).is_empty
 det.append(('spaces',p.Rect(745,250,810,268),(1,1),95))
 located,used=g.locate(page,rows,det)
 assert len(used)==5 and located[0][0].x1>=810 and located[1][0].y0>=275
 print('TIGHT_OWNERSHIP_BOTH_CASES_PASS')
 image=Image.new("RGB",(1920,1080),(250,250,250));pen=ImageDraw.Draw(image)
 pen.rectangle((780,300,1100,420),fill=(20,56,85))
 pen.text((810,330),"FIBRES",font=ImageFont.truetype("DejaVuSans-Bold.ttf",48),fill="white")
 pixels=np.array(image);before=pixels.copy()
 h=p.Rect(402,168,530,197)
 located,used=g.locate(page,[(h,{"original":"FIBRES"})],[],pixels)
 assert (located[0][0]&h).get_area()>0 and np.array_equal(pixels,before)
 print('DARK_WHITE_FIBRES_REAL_OCR_PASS')
 used=set();g._mark_covered_tokens(used,det,[p.Rect(564,277,613,307)],['marrow','spaces'])
 assert used=={2,3}
 print('MARK_COVERED_PASS')
 original=g.raster_words
 try:
  g.raster_words=lambda *args,**kw:[('fibre',p.Rect(411,173,505,193),(1,1),98)]
  assert g._re_read_local(page,h,{'original':'FIBRES'},['fibres'],pixels,0) is None
 finally:g.raster_words=original
 print('STRICT_SHORT_LOCAL_PASS')

# Regression from owner review: an overwide paragraph hint overlaps a separate
# shifted label. Release only unconsumed reservations of a fully matched owner.
with pdf.open() as demo:
    page=demo.new_page(width=960,height=540)
    rows=[(pdf.Rect(500,215,900,300),{"original":"Irregular marrow spaces"}),
          (pdf.Rect(525,300,650,327),{"original":"Marrow spaces"})]
    det=[("irregular",pdf.Rect(605,231,679,250),(1,1),95),
         ("marrow",pdf.Rect(688,231,744,250),(1,1),95),
         ("spaces",pdf.Rect(752,231,819,250),(1,1),95),
         ("marrow",pdf.Rect(540,272,585,287),(2,1),96),
         ("spaces",pdf.Rect(595,272,644,287),(2,1),96)]
    located,used=geo.locate(page,rows,det)
    assert len(used)==5 and located[0][0].y1==250 and located[1][0].y0==272
    assert (located[0][0]&located[1][0]).is_empty
print("SLIDE_OVERWIDE_HINT_OWNER_RELEASE_PASS")

# Native source IDs may appear out of order; the diagnostic suffix must refer
# to the physical reply-block index, not the native source ID.
from slide_bilingual import SlideCopyCheck
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as src:
        p=src.new_page(width=960,height=540)
        p.insert_text((50,100),"First ",fontsize=30)
        p.insert_text((120,100),"red text",fontsize=30,color=(1,0,0),fontname="hebo")
        p.insert_text((50,200),"Second statement",fontsize=30)
        assert len(native_plan(p))==2 and len(native_plan(p)[0]["fragments"])==2
        src.save(d/"native.pdf")
    rows=[{"source_id":2,"original":"Second statement","arabic":"العبارة الثانية","box":[0,0,1,1],"color":"#000000","font_size":30},
          {"source_id":1,"original":"First red text","arabic":"النص الأول","box":[0,0,1,1],"color":"#000000","font_size":30,"runs":[]}]
    try:render_slide_pairs(d/"native.pdf",d/"out.pdf",{1:{"page":1,"blocks":rows}})
    except SlideCopyCheck as error:
        assert error.slide_failures=={1:"slide_style_missing_b2"}
        assert error.slide_diagnostics=={1:"First red text"}
    else:raise AssertionError("missing mixed style accepted")
print("SLIDE_SOURCE_ID_DIAGNOSTIC_PASS")

# Geometry metadata is derived from the parsed reply, only the affected
# element and matching boxes, and never shown to a non-owner.
import slide_bilingual as sb
rows=[{"original":"Irregular marrow spaces","box":[10,20,50,60]},
      {"original":"Marrow spaces","box":[100,200,300,400]},
      {"original":"marrow spaces contain marrow spaces","box":[400,500,600,700]},
      {"original":"unrelated","box":[1,1,2,2]}]
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as src:
        src.new_page(width=960,height=540)
        src.save(d/"mock.pdf")
    old=sb._render_arabic
    try:
        def fail_geometry(*args):raise ValueError("slide_geometry_missing_b2")
        sb._render_arabic=fail_geometry
        try:sb.render_slide_pairs(d/"mock.pdf",d/"out.pdf",{1:{"blocks":rows}})
        except SlideCopyCheck as error:
            assert error.slide_diagnostics=={1:"Marrow spaces"}
            meta=error.slide_geometry_details[1]
            assert meta["box"]==[100,200,300,400] and meta["occurrences"]==4 and meta["exact_blocks"]==1
            assert [v["b"] for v in meta["matching_boxes"]]==[1,2,3]
            ns={"owner_ids":lambda:{123,124},"json":json}
            exec(compile(ast.Module(body=[funcs["slide_owner_diagnostic"]],type_ignores=[]),"private-diagnostic","exec"),ns)
            assert ns["slide_owner_diagnostic"](error,456)=="" and ns["slide_owner_diagnostic"](error,None)==""
            assert ns["slide_owner_diagnostic"](error,124)
            report=ns["slide_owner_diagnostic"](error,123)
            assert "Marrow spaces" in report and "[100,200,300,400]" in report and '"occurrences":4' in report
            assert "unrelated" not in report and not (d/"out.pdf").exists()
        else:raise AssertionError("geometry failure accepted")
    finally:sb._render_arabic=old
print("SLIDE_PRIVATE_GEOMETRY_DIAGNOSTIC_PASS")

# Flat-card rescue never changes adjacent art, crosses neighboring regions,
# or accepts a nonuniform/obstructed panel. Exercise real pixels and OCR.
import slide_bilingual as sb
from PIL import ImageDraw,ImageFont
panel=Image.new("RGB",(640,300),(242,214,230))
pen=ImageDraw.Draw(panel)
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",36)
pen.text((100,100),"Marrow spaces",font=font,fill=(20,24,42))
rect=pdf.Rect(*pen.textbbox((100,100),"Marrow spaces",font=font))
image=np.array(panel)
original=image.copy()
sb._flat_card_cover(image,rect,pdf.Rect(0,0,640,300),"#14182a")
assert np.array_equal(image,np.full_like(image,(242,214,230)))
# Outside the measured padded card stays identical.
assert np.array_equal(image[:90],original[:90])
# A line or textured illustration crossing the text must not be painted.
for kind in ("crossing","texture","neighbor"):
    image=original.copy(); neighbors=[]
    if kind=="crossing":image[125:128,80:410]=(20,24,42)
    elif kind=="texture":
        image[94:155,95:130]=(50,130,180)
    else:neighbors=[pdf.Rect(rect.x0+1,rect.y0,rect.x0+20,rect.y1)]
    before=image.copy()
    try:sb._flat_card_cover(image,rect,pdf.Rect(0,0,640,300),"#14182a",neighbors)
    except ValueError as e:assert str(e)=="slide_mask_uncertain"
    else:raise AssertionError("unsafe card was erased: "+kind)
    assert np.array_equal(before,image)
# Actual fallback triggered by a mask error, with strict local pixels and
# original word rectangles. No API; no alternative PDF page is added.
with pdf.open() as doc:
    page=doc.new_page(width=640,height=300)
    old=sb.erase_text
    attempts=[]
    def uncertain(*args,**kwargs):
        attempts.append(1)
        raise ValueError("slide_mask_uncertain")
    try:
        sb.erase_text=uncertain
        image=original.copy()
        sb._erase_measured_region(image,page,rect,[],["#14182a"],{"runs":[]})
        assert len(attempts)==2 and np.array_equal(image,np.full_like(image,(242,214,230)))
    finally:sb.erase_text=old
print("SLIDE_FLAT_CARD_SAFE_LOCAL_RESCUE_PASS")

# Persistent unsafe geometry stops after three scoped automatic repairs.
with tempfile.TemporaryDirectory() as d:
    d=Path(d);src=d/"source.pdf"
    with pdf.open() as doc:
        for i in (1,2):doc.new_page(width=960,height=540).insert_text((150,100),"Hello slide",fontsize=24)
        doc.save(src)
    row={"original":"Hello slide","arabic":"مرحباً بالسلايد","box":[152,125,330,205],"color":"#000000","font_size":40}
    payload={i:{"page":i,"blocks":[row]} for i in (1,2)}
    calls=[]; old=sb._render_arabic
    def unmaskable(page,out,data):
        if page.number==1:raise ValueError("slide_mask_uncertain_b1")
        return old(page,out,data)
    def request(j,contents,mode,count,**kw):
        calls.append(kw.get("repair_pages",()))
        return json.dumps({"pages":[payload[2]] if kw else list(payload.values())},ensure_ascii=False)
    try:
        sb._render_arabic=unmaskable
        ns={"pdf":pdf,"json":json,"hashlib":hashlib,"model_request":request}
        exec(compile(ast.Module(body=[funcs["perform_slide_translation"]],type_ignores=[]),"slide-mask-auto-repair","exec"),ns)
        job={"id":"safe","mode":"translate","slide_copy":True,"pages":(2,[]),"dir":d,"file":src}
        try:list(ns["perform_slide_translation"](job))
        except SlideCopyCheck as e:assert e.slide_failures=={2:"slide_mask_uncertain_b1"}
        else:raise AssertionError("unmaskable slide must not be delivered")
        assert calls==[(),(2,),(2,),(2,)] and not (d/"translation-html.pdf").exists()
        assert (d/"slide-copy-response.json").exists()
    finally:sb._render_arabic=old
print("SLIDE_AUTOMATIC_SCOPED_REPAIR_NO_UNSAFE_OUTPUT_PASS")

# Actual recovery path: 503 on a targeted repair, then a second rejection,
# then success, all in one job without any user input. Keep original pages.
from gemini_service import call_with_service_retry as retry_google, GeminiUnavailable as RetryUnavailable
class Fake503(Exception):
    code=503
class Fake429(Exception):
    code=429
waits=[]; attempts=[]
def provider():
    attempts.append(1)
    if len(attempts)<4:raise Fake503()
    return "ok"
assert retry_google(provider,sleep=waits.append,max_attempts=4,max_wait=180)=="ok"
assert waits==[30,60,120] and len(attempts)==4
for error in (Fake429(),__import__("httpx").ReadTimeout("test")):
    waits=[]; attempts=[]
    def failing():
        attempts.append(1)
        raise error
    try:retry_google(failing,sleep=waits.append,max_attempts=4,max_wait=180)
    except type(error):pass
    else:raise AssertionError("unsafe replay")
    assert len(attempts)==1 and not waits
waits=[]; attempts=[]
def unavailable():
    attempts.append(1)
    raise Fake503()
try:retry_google(unavailable,sleep=waits.append,max_attempts=4,max_wait=180)
except RetryUnavailable:pass
else:raise AssertionError("503 retry bound")
assert len(attempts)==4 and waits==[30,60,120]

with tempfile.TemporaryDirectory() as d:
    d=Path(d); src=d/"source.pdf"
    with pdf.open() as doc:
        for i in (1,2,3):doc.new_page(width=960,height=540).insert_text((150,100),"Hello slide",fontsize=24)
        doc.save(src)
    calls=[]; renders=[]; waits=[]
    row={"original":"Hello slide","arabic":"مرحباً بالسلايد","box":[152,125,330,205],"color":"#000000","font_size":40}
    payload={i:{"page":i,"blocks":[row]} for i in (1,2,3)}
    old_render=sb.render_slide_pairs
    def render(source,temporary,pages,**kwargs):
        renders.append(tuple(sorted(pages)))
        if len(renders)==1:raise SlideCopyCheck({2:"slide_mask_uncertain_b1",3:"slide_geometry_missing_b1"})
        if len(renders)==2:raise SlideCopyCheck({3:"slide_geometry_missing_b1"})
        return old_render(source,temporary,pages,**kwargs)
    def request(j,contents,mode,count,**kw):
        scope=kw.get("repair_pages",())
        def send():
            calls.append(scope)
            if len(calls)==2:raise Fake503()
            return json.dumps({"pages":[payload[i] for i in scope or (1,2,3)]},ensure_ascii=False)
        return retry_google(send,sleep=waits.append,max_attempts=4,max_wait=180)
    try:
        sb.render_slide_pairs=render
        ns={"pdf":pdf,"json":json,"hashlib":hashlib,"model_request":request}
        exec(compile(ast.Module(body=[funcs["perform_slide_translation"]],type_ignores=[]),"slide-auto-resume","exec"),ns)
        job={"id":"automatic","mode":"translate","slide_copy":True,"pages":(3,[]),"dir":d,"file":src}
        sent=[]
        class DeliveryBot:
            async def send_message(self,chat,text,**kw):return None
            async def send_document(self,chat,file,**kw):sent.append((file,kw))
        ns.update({"asyncio":asyncio,"time":time,"TelegramError":type("FakeTelegramError",(Exception,),{}),
                   "persist":lambda *a:None,"nnext":lambda gen:next(gen,False),
                   "perform_translation":lambda j,suffix:ns["perform_slide_translation"](j),
                   "token_report":lambda *a,**kw:"TOKEN_REPORT","keyboard":lambda rows,j:rows})
        exec(compile(ast.Module(body=[funcs["process"]],type_ignores=[]),"slide-delivery","exec"),ns)
        job["chat"]=1
        asyncio.run(ns["process"](DeliveryBot(),job,"translate",suffix="pdf"))
        assert job["stage"]=="done" and len(sent)==1 and sent[0][1]["caption"]=="TOKEN_REPORT"
        assert calls==[(),(2,3),(2,3),(3,)] and waits==[30]
        assert not (d/"slide-copy-failure.json").exists()
        assert "slide_pending_failures" not in job
        with pdf.open(d/"translation-html.pdf") as out:assert len(out)==6
        assert list(ns["perform_slide_translation"](job))==[3] and len(calls)==4
    finally:sb.render_slide_pairs=old_render
print("SLIDE_AUTO_RECOVERY_503_AND_SHRINKING_SCOPE_PASS")

# Passed pairs survive failed render rounds and are reused only for the exact source/reply.
with tempfile.TemporaryDirectory() as d:
    d=Path(d); source=d/"source.pdf"
    with pdf.open() as doc:
        for _ in range(3):doc.new_page(width=960,height=540).insert_text((150,100),"Hello slide",fontsize=24)
        doc.save(source)
    def row(text):
        return {"original":"Hello slide","arabic":text,"box":[152,125,330,205],"color":"#000000","font_size":40}
    pages={i:{"page":i,"blocks":[row("مرحباً بالسلايد")]} for i in (1,2,3)}
    called=[]; progress=[]; old=sb._render_arabic
    def render_one(page,out,data):
        called.append(page.number)
        if page.number==1 and len(called)<=3:
            raise ValueError("slide_mask_uncertain_b1")
        return old(page,out,data)
    try:
        sb._render_arabic=render_one
        cache=d/"cache"
        try:sb.render_slide_pairs(source,d/"result.pdf",pages,cache_dir=cache,progress=lambda *args:progress.append(args))
        except SlideCopyCheck as exc:assert exc.slide_failures=={2:"slide_mask_uncertain_b1"}
        else:raise AssertionError("unsafe partial must not be delivered")
        assert called==[0,1,2] and not (d/"result.pdf").exists()
        assert len(list(cache.glob("*.pdf")))==2
        assert progress[-1]==(3,3,2)
        pages[2]={"page":2,"blocks":[row("أهلاً بالسلايد")]}
        sb.render_slide_pairs(source,d/"result.pdf",pages,cache_dir=cache)
        assert called==[0,1,2,1]
        with pdf.open(source) as orig,pdf.open(d/"result.pdf") as out:
            assert len(out)==6
            for i in range(3):
                assert orig[i].get_pixmap().samples==out[2*i].get_pixmap().samples
                assert out[2*i+1].get_text().strip()
        # The finished page is invalidated if its translation changes.
        pages[1]={"page":1,"blocks":[row("مرحباً بكم")]}
        sb.render_slide_pairs(source,d/"changed.pdf",pages,cache_dir=cache)
        assert called==[0,1,2,1,0]
        # Discarding a corrupt cached PDF must re-render it, not deliver it.
        for p in cache.glob("3-*.pdf"):p.write_bytes(b"not a PDF")
        sb.render_slide_pairs(source,d/"recovered.pdf",pages,cache_dir=cache)
        assert called==[0,1,2,1,0,2]
        # A different source fingerprint cannot reuse prior validated pairs.
        with pdf.open(source) as doc:
            doc.set_metadata({"title":"New source fingerprint"})
            doc.save(d/"other.pdf")
        sb.render_slide_pairs(d/"other.pdf",d/"other-out.pdf",pages,cache_dir=cache)
        assert called==[0,1,2,1,0,2,0,1,2]
    finally:sb._render_arabic=old
print("SLIDE_VALIDATED_PAIR_CACHE_ONLY_FAILED_RERENDER_PASS")

# Progress during a still-running worker is emitted without cancellation/re-submission.
with tempfile.TemporaryDirectory() as d:
    d=Path(d); updates=[]; calls=[]; sent=[]
    job={"id":"progress","mode":"translate","slide_copy":True,"pages":(17,[]),"dir":d,"chat":1}
    class Message:
        async def edit_text(self,text,**kw):updates.append(text)
    class DeliveryBot:
        async def send_message(self,*args,**kwargs):return Message()
        async def send_document(self,*args,**kwargs):sent.append(1)
    def slow(j,suffix):
        calls.append(1)
        j["slide_progress"]="Google تصحح 2 سلايد فقط."
        time.sleep(.08)
        yield 17
    async def fast_wait(tasks,timeout):
        return await asyncio.wait(tasks,timeout=.02)
    ns={"asyncio":SimpleNamespace(create_task=asyncio.create_task,to_thread=asyncio.to_thread,wait=fast_wait),
        "time":time,"TelegramError":type("FakeTelegramError",(Exception,),{}),"persist":lambda *a:None,
        "nnext":lambda gen:next(gen,False),"perform_translation":slow,
        "token_report":lambda *a,**kw:"TOKEN_REPORT","keyboard":lambda rows,j:rows}
    exec(compile(ast.Module(body=[funcs["process"]],type_ignores=[]),"slide-progress","exec"),ns)
    asyncio.run(ns["process"](DeliveryBot(),job,"translate",suffix="pdf"))
    assert calls==[1] and sent==[1] and job["stage"]=="done"
    assert any("Google تصحح 2" in u and "الوقت المنقضي" in u for u in updates)
    assert updates[-1].startswith("١٠٠٪")
print("SLIDE_PROGRESS_HEARTBEAT_NO_REPLAY_PASS")

# Digital text over a genuinely decorative full-page image must not be mistaken
# for raster labels. Preserve the artwork and exclude actual illustrated pages.
with tempfile.TemporaryDirectory() as d:
    d=Path(d); src=d/"template.pdf"; bg=Image.new("RGB",(720,540))
    for y in range(540):
        tone=250-y//12
        ImageDraw.Draw(bg).line((0,y,719,y),fill=(tone,tone,tone))
    buf=BytesIO();bg.save(buf,format="PNG");background=buf.getvalue()
    with pdf.open() as doc:
        p=doc.new_page(width=720,height=540)
        p.insert_image(p.rect,stream=background)
        p.draw_rect(pdf.Rect(50,0,670,28),color=None,fill=(.7,0,0))
        p.draw_rect(pdf.Rect(50,486,670,488),color=None,fill=(.7,0,0))
        p.insert_text((25,80),"Cells:",fontname="tibo",fontsize=22,color=(1,0,0))
        p.insert_text((95,80),"salts and cells",fontname="tiro",fontsize=22)
        q=doc.new_page(width=720,height=540)
        q.insert_image(q.rect,stream=background)
        q.insert_text((25,80),"Visible text",fontsize=20)
        q.insert_image(pdf.Rect(100,100,400,400),stream=background)
        r=doc.new_page(width=720,height=540)
        r.insert_text((25,80),"Hidden text",fontsize=20)
        r.insert_image(r.rect,stream=background)
        doc.save(src)
    with pdf.open(src) as doc:
        assert sb._text_template(doc[0]) and not sb._text_template(doc[1]) and not sb._text_template(doc[2])
        plan=sb.native_plan(doc[0])
        blocks=[]
        for e in plan:
            fragments=e["fragments"];base=fragments[0]["style"]
            # Lam-alef and lam-hamza combinations in both styled runs.
            values=["الخلايا:" if f["text"].startswith("Cells") else "الأملاح والخلايا" for f in fragments]
            runs=[{**f["style"],"style_id":f["style_id"],"original":f["text"],"arabic":a} for f,a in zip(fragments,values)] if len(fragments)>1 else []
            blocks.append({**base,"original":e["original"],"arabic":" ".join(values),"box":e["box"],
                           "font_size":base["size"]*1000/540,"source_id":e["source_id"],"runs":runs})
        assert any(len(e["fragments"])>1 for e in plan)
        with pdf.open() as out:
            assert sb._render_arabic(doc[0],out,{"blocks":blocks})
            text=out[0].get_text()
            from collections import Counter
            assert not (Counter(sb._compact("".join(b["arabic"] for b in blocks)))-Counter(sb._compact(text)))
            spans=[sp for b in out[0].get_text("dict")["blocks"] for l in b.get("lines",[]) for sp in l["spans"]]
            assert any(sp["color"]==0xff0000 and sp["flags"]&16 for sp in spans)
            assert any(sp["color"]==0 for sp in spans)
            assert "Cells" not in text
print("SLIDE_DECORATIVE_BACKGROUND_NATIVE_MIXED_FONT_FALLBACK_PASS")

# Local PDF text extraction failure cannot be repaired by repeating the model.
with tempfile.TemporaryDirectory() as d:
    d=Path(d);src=d/"source.pdf"
    with pdf.open() as doc:
        doc.new_page(width=720,height=540).insert_text((25,80),"Text")
        doc.save(src)
    calls=[]; old=sb.render_slide_pairs
    def fail(*args,**kwargs):raise SlideCopyCheck({1:"slide_text_integrity_b1"})
    def request(j,contents,mode,count,**kw):
        calls.append(kw)
        return '{"pages":[{"page":1,"blocks":[]}]}'
    try:
        sb.render_slide_pairs=fail
        ns={"pdf":pdf,"json":json,"hashlib":hashlib,"model_request":request}
        exec(compile(ast.Module(body=[funcs["perform_slide_translation"]],type_ignores=[]),"local-integrity","exec"),ns)
        job={"id":"local","mode":"translate","slide_copy":True,"pages":(1,[]),"dir":d,"file":src}
        try:list(ns["perform_slide_translation"](job))
        except SlideCopyCheck as e:assert e.slide_failures=={1:"slide_text_integrity_b1"}
        else:raise AssertionError("corrupt PDF must not be delivered")
        assert calls==[{}] and not (d/"translation-html.pdf").exists()
        assert (d/"slide-copy-response.json").exists()
    finally:sb.render_slide_pairs=old
print("SLIDE_LOCAL_TEXT_INTEGRITY_NO_PROVIDER_REPLAY_PASS")

# Native source IDs describe a particular dict extraction, not the independent
# word extractor's block indexes. A numbering mismatch must not hide text.
with tempfile.TemporaryDirectory() as d:
    d=Path(d);src=d/"native.pdf"
    with pdf.open() as doc:
        page=doc.new_page(width=720,height=540)
        page.insert_text((30,90),"Kidney function",fontsize=22)
        page.insert_text((30,150),"Kidney blood flow",fontsize=22)
        doc.save(src)
    with pdf.open(src) as doc:
        page=doc[0];plan=sb.native_plan(page)
        blocks=[]
        for e,a in zip(plan,("وظيفة الكلية","تدفق الدم الكلوي")):
            base=e["fragments"][0]["style"]
            blocks.append({**base,"source_id":e["source_id"],"original":e["original"],"arabic":a,
                           "box":e["box"],"font_size":base["size"]*1000/540,"runs":[]})
        real_words=sb.native_words
        native=real_words(page)
        rows=sb._layout_blocks(page,{"blocks":blocks})
        shifted=[(word,r,(ids[0]+100,ids[1]+10),conf) for word,r,ids,conf in native]
        located,used=sb._guided_native_locations(page,rows,shifted,{e["source_id"]:e for e in plan})
        assert len(used)==len(native) and all(regions for _,_,regions in located)
        # A text item not in the trusted guide remains rejected and identified.
        bad=shifted+[("invented",pdf.Rect(300,300,360,320),(999,999),100)]
        try:sb._guided_native_locations(page,rows,bad,{e["source_id"]:e for e in plan})
        except sb.NativeTextMissing as exc:
            assert str(exc)=="slide_native_mapping_local" and exc.word=="invented"
        else:raise AssertionError("unmapped word accepted")
        try:
            sb.native_words=lambda page: [(word,r,(ids[0]+100,ids[1]+10),conf)
                                        for word,r,ids,conf in real_words(page)]
            with pdf.open() as out:
                assert sb._render_arabic(page,out,{"blocks":blocks})
                assert "Kidney" not in out[0].get_text()
        finally:sb.native_words=real_words
print("SLIDE_NATIVE_SOURCE_WORD_GEOMETRY_ID_MISMATCH_PASS")

# A local deterministic error holds the entire job; an exhausted order cannot
# obtain another set of correction calls by pressing Retry.
with tempfile.TemporaryDirectory() as d:
    d=Path(d);src=d/"source.pdf"
    with pdf.open() as doc:
        for _ in range(2):doc.new_page(width=720,height=540).insert_text((25,80),"Text")
        doc.save(src)
    calls=[];old=sb.render_slide_pairs
    def request(j,contents,mode,count,**kw):
        calls.append(kw.get("repair_pages",()))
        return '{"pages":[{"page":1,"blocks":[]},{"page":2,"blocks":[]}]}'
    ns={"pdf":pdf,"json":json,"hashlib":hashlib,"model_request":request}
    exec(compile(ast.Module(body=[funcs["perform_slide_translation"]],type_ignores=[]),"slide-budget","exec"),ns)
    def run(job,expected):
        try:list(ns["perform_slide_translation"](job))
        except SlideCopyCheck as e:assert e.slide_failures==expected
        else:raise AssertionError("unsafe PDF must not be delivered")
    try:
        job={"id":"budget","mode":"translate","slide_copy":True,"pages":(2,[]),"dir":d,"file":src}
        mixed={1:"slide_native_mapping_local",2:"slide_text_fit_b1"}
        sb.render_slide_pairs=lambda *a,**k: (_ for _ in ()).throw(SlideCopyCheck(mixed))
        run(job,mixed)
        assert calls==[()] and job["slide_stop_reason"]=="local"
        # Once the local defect is fixed, only three scoped attempts are allowed.
        remaining={2:"slide_text_fit_b1"}
        sb.render_slide_pairs=lambda *a,**k: (_ for _ in ()).throw(SlideCopyCheck(remaining))
        run(job,remaining)
        assert calls==[(),(2,),(2,),(2,)] and job["slide_stop_reason"]=="budget"
        run(job,remaining)
        assert calls==[(),(2,),(2,),(2,)]
        assert json.loads((d/"slide-copy-response.json").read_text())["repair_attempts"]==3
        assert not (d/"translation-html.pdf").exists()
    finally:sb.render_slide_pairs=old
print("SLIDE_LOCAL_HOLD_AND_PERSISTED_CORRECTION_BUDGET_PASS")

# The actual Telegram failure path holds the order for support and offers
# no retry button that could trigger another paid correction.
with tempfile.TemporaryDirectory() as d:
    d=Path(d); messages=[]; persisted=[]
    class DeliveryBot:
        async def send_message(self,chat,text,**kw):
            messages.append((text,kw));return None
    def local_failure(j,suffix):
        j["slide_stop_reason"]="local"
        j["failure_phase"]="pdf_render"
        raise SlideCopyCheck({1:"slide_native_mapping_local"},{1:"erythropoietin"})
        yield
    class OtherFailure(Exception):pass
    ns={"asyncio":asyncio,"time":time,"TelegramError":OtherFailure,
        "BackgroundPending":OtherFailure,"BackgroundStopped":OtherFailure,
        "QuotaWait":OtherFailure,"GeminiUnavailable":OtherFailure,"PilotFailure":OtherFailure,
        "NEEDS_REVIEW":"review","persist":lambda j,state:persisted.append(state),
        "nnext":lambda gen:next(gen,False),"perform_translation":local_failure,
        "save_job_failure":lambda j,e:{"phase":"pdf_render","http":None,"error_types":[]},
        "transport_failure":lambda e:None,"error_code":lambda e:None,
        "slide_owner_diagnostic":lambda e,chat:"\n"+e.slide_diagnostics[1],
        "token_report":lambda *a,**kw:"TOKEN_REPORT","keyboard":lambda rows,j:rows}
    exec(compile(ast.Module(body=[funcs["process"]],type_ignores=[]),"slide-local-support","exec"),ns)
    job={"id":"hold","mode":"translate","slide_copy":True,"pages":(2,[]),"dir":d,"chat":1}
    asyncio.run(ns["process"](DeliveryBot(),job,"translate",suffix="pdf"))
    assert job["stage"]=="support_review" and persisted[-1]=="review"
    notice,opts=messages[-1]
    assert "erythropoietin" in notice and "slide_native_mapping_local" in notice
    assert opts["reply_markup"]==[[("الدعم لهذا الطلب","help")]]
print("SLIDE_LOCAL_FAILURE_SUPPORT_NO_RETRY_BUTTON_PASS")

# Both translation and OCR have a 2-second heartbeat with a job-scoped stop
# button. Invoke the actual callback while a slow worker is still running.
from gemini_service import ProcessingCancelled,check_cancelled,job_sleep
from threading import Event
for kind in ("translate","ocr"):
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); updates=[]; sent=[]; calls=[]; persisted=[]; timeouts=[]
        job={"id":"1234567890","mode":"translate" if kind=="translate" else "ocr",
             "pages":(2,[] if kind=="translate" else [0,1]),"dir":d,"chat":1}
        class Message:
            async def edit_text(self,text,**kw):updates.append((text,kw))
            async def edit_reply_markup(self,**kw):pass
            async def reply_text(self,text,**kw):updates.append((text,kw))
        msg=Message()
        class Bot:
            async def send_message(self,chat,text,**kw):updates.append((text,kw));return msg
            async def send_document(self,*args,**kw):sent.append(1)
        class Query:
            message=msg
            async def answer(self):pass
        q=Query()
        def slow(j,*arg):
            calls.append("submitted")
            # A synchronous call cannot be forcibly interrupted.
            time.sleep(.12)
            calls.append("returned")
            yield 1
            calls.append("second request")
            yield 2
        async def fast_wait(tasks,timeout):
            timeouts.append(timeout)
            return await asyncio.wait(tasks,timeout=.02)
        class FakeTelegramError(Exception):pass
        ns={"asyncio":SimpleNamespace(create_task=asyncio.create_task,to_thread=asyncio.to_thread,wait=fast_wait),
            "time":time,"re":re,"TelegramError":FakeTelegramError,
            "persist":lambda j,state:persisted.append(state),"nnext":lambda gen:next(gen,False),
            "perform_translation":slow,"perform_ocr":slow,
            "token_report":lambda *a,**kw:"TOKEN_REPORT","keyboard":lambda rows,j=None:rows,
            "active":{1:job},"allowed":lambda u:True,"probe_running":False}
        exec(compile(ast.Module(body=[funcs["process"],funcs["click"],funcs["busy_other"]],type_ignores=[]),"stop-click","exec"),ns)
        async def scenario():
            task=asyncio.create_task(ns["process"](Bot(),job,kind,suffix="pdf"))
            await asyncio.sleep(.035)
            q.data=job["id"]+":stop_processing_stale"
            await ns["click"](SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=1)),SimpleNamespace())
            assert not job["stop_event"].is_set()
            q.data=job["id"]+":"+job["stop_action"]
            await ns["click"](SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=1)),SimpleNamespace())
            assert job["stage"]=="busy" and job["stop_event"].is_set()
            await task
        asyncio.run(scenario())
        assert calls==["submitted","returned"] and not sent
        assert job["stage"]=="cancelled" and persisted[-1]=="ملغى"
        assert all(t==2 for t in timeouts) and len(timeouts)>=2
        assert any("الوقت المنقضي" in text and kw.get("reply_markup") for text,kw in updates)
        assert any("جاري الإيقاف الآمن" in text and kw.get("reply_markup") is None for text,kw in updates)
        assert "تم إيقاف المعالجة" in updates[-1][0] and "TOKEN_REPORT" in updates[-1][0]
        assert "stop_event" not in job
print("TRANSLATION_AND_OCR_TWO_SECOND_STOP_CALLBACK_PASS")

# Cancellation during 503 backoff prevents another provider submission.
attempts=[];job={"stop_event":Event()}
class Stop503(Exception):code=503
def provider():
    attempts.append(1)
    job["stop_event"].set()
    raise Stop503()
try:retry_google(provider,sleep=lambda seconds:job_sleep(job,seconds),max_attempts=4,max_wait=180)
except ProcessingCancelled:pass
else:raise AssertionError("stop not observed during backoff")
assert attempts==[1]
print("STOP_DURING_BACKOFF_NO_REPLAY_PASS")

# A confirmed background interaction is cancelled once; never submit twice
# or guess an ID. Test with the actual model_request and checkpoint logic.
with tempfile.TemporaryDirectory() as d:
    d=Path(d);(d/"prompts").mkdir();(d/"prompts"/"ocr.txt").write_text("test")
    job={"id":"bgstop","mode":"ocr","dir":d,"ocr_background_trial":True,"stop_event":Event()}
    calls=[];usage=[]
    class BackgroundClient:
        def __init__(self,**kw):
            self.interactions=SimpleNamespace(create=self.create,cancel=self.cancel,get=self.get)
        def create(self,**kw):
            calls.append("submit")
            job["stop_event"].set()
            return SimpleNamespace(id="known-interaction",status="in_progress",output_text="")
        def cancel(self,**kw):
            assert kw["id"]=="known-interaction"
            calls.append("cancel")
            return SimpleNamespace(status="cancelled",usage={"total_input_tokens":1})
        def get(self,**kw):raise AssertionError("stop should not poll")
        def close(self):pass
    ns={"ROOT":d,"DATA":d,"pdf":pdf,"json":json,"re":re,"base64":base64,"time":time,"hashlib":hashlib,
        "os":SimpleNamespace(environ={"GEMINI_OCR_MODEL":"gemini-helium","GEMINI_API_KEY":"synthetic"}),
        "genai":SimpleNamespace(Client=BackgroundClient,types=SimpleNamespace(HttpOptions=lambda **k:k,HttpRetryOptions=lambda **k:k)),
        "reserve":lambda *a,**kw:None,"limits_file":lambda *a:(),
        "register_429":lambda *a:None,"record_usage":lambda *a,**kw:usage.append(a)}
    exec(compile(ast.Module(body=[funcs["model_request"]],type_ignores=[]),"background-stop","exec"),ns)
    try:ns["model_request"](job,b"synthetic","ocr",1,ocr_pages=[1])
    except ProcessingCancelled:pass
    else:raise AssertionError("background stop not propagated")
    assert calls==["submit","cancel"] and len(usage)==1
    assert job["remote_stop_status"]=="cancelled"
    assert json.loads((d/"background-ocr.json").read_text())["id"]=="known-interaction"
print("BACKGROUND_CONFIRMED_ID_CANCEL_NO_REPLAY_PASS")

# Native A4 badge background and safe cross-page continuation. No model calls.
from pdf_preservation import _native_badges, _plain_badge_flow
from PIL import Image
from io import BytesIO
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    bg=BytesIO()
    Image.new("RGB",(300,60),(214,225,237)).save(bg,format="PNG")
    with pdf.open() as source:
        for n in range(2):
            page=source.new_page(width=595,height=842)
            page.insert_image(pdf.Rect(65,95,245,131),stream=bg.getvalue())
            page.insert_text((75,117),("First heading" if n==0 else "Next heading"),
                             fontname="hebo",fontsize=14,color=(1,0,0))
            page.insert_text((65,155),("Body sentence." if n==0 else "Different body sentence."),fontsize=12)
            page.insert_text((65,190),("A fresh line." if n==0 else "Another separate line."),fontsize=12)
            assert len(_native_badges(page))==1
        assert all(_plain_badge_flow(page,()) for page in source)
        payload={"pages":{str(i):{"text":{"1":"عنوان أول" if i==1 else "عنوان تال",
                         "2":"الجملة الأولى","3":"سطر جديد"},"figures":{}} for i in (1,2)}}
        assert all(len(_document_layout(page)[2])==3 for page in source)
        raw=document_reply_html(json.dumps(payload,ensure_ascii=False),source)
        source.save(tmp/"badge-source.pdf")
    render_preserved_translation(raw,tmp/"badge-source.pdf",tmp/"badge-out.pdf",2,strict_pairs=True)
    with pdf.open(tmp/"badge-out.pdf") as output:
        assert len(output)==1
        page=output[0]
        assert "First heading" in page.get_text() and "Next heading" in page.get_text()
        red_ar=[pdf.Rect(s["bbox"]) for b in page.get_text("dict")["blocks"] for l in b.get("lines",[])
                for s in l["spans"] if s["color"]==0xff0000 and re.search(r"[\u0621-\u064a]",s["text"])]
        assert len(red_ar)>=2
        shapes=[pdf.Rect(i["bbox"]) for i in page.get_image_info()]
        assert all(any((r&q).get_area()>=.9*r.get_area() for q in shapes) for r in red_ar)
        found=page.search_for("Next heading")
        assert found and found[0].y0<page.rect.height*.7
print("NATIVE_A4_BADGE_AND_CONTINUATION_PASS")

# Wide native two-line heading backplates must not break a continuous
# portrait body, and translated prose must stay inside the native column.
from pdf_preservation import _document_figures, _source_body_bounds
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    bg=BytesIO()
    Image.new("RGB",(500,70),(214,225,237)).save(bg,format="PNG")
    with pdf.open() as source:
        for n in range(2):
            page=source.new_page(width=612,height=792)
            bounds=pdf.Rect(88,95,270,132) if n==0 else pdf.Rect(78,95,550,151)
            page.insert_image(bounds,stream=bg.getvalue(),keep_proportion=False)
            page.insert_text((99,117),("First heading" if n==0 else "Second heading covers two lines"),
                             fontname="hebo",fontsize=14,color=(1,0,0))
            if n:
                page.insert_text((99,137),"within one decorative backplate",fontname="hebo",fontsize=14,color=(1,0,0))
            # Long text lines at a deliberately broad left/right margin.
            for k,line in enumerate((
                "The sample has a carefully measured chemical concentration that is recorded for analysis.",
                "The laboratory technician repeats the entire measurement using a calibrated instrument.")):
                page.insert_text((90,178+k*19),line if n==0 else line.replace("The ","This ",1),fontsize=10)
        assert 2 in source_figures(source)
        assert _document_figures(source)=={}
        assert all(_plain_badge_flow(page,()) for page in source)
        assert "\n" in _document_layout(source[1])[2][0][2]
        limits=[_source_body_bounds(page,_document_layout(page)[1]) for page in source]
        assert all(left>=89 and right<550 for left,right in limits)
        payload={"pages":{}}
        for i,page in enumerate(source,1):
            blocks=_document_layout(page)[2]
            values={str(j):("عنوان أول" if i==1 else "عنوان ثان\nداخل إطار واحد")
                    if j==1 else "يُقاس تركيز المادة الكيميائية في العينة بدقة ويُسجل للتحليل وتُعاد العملية للتحقق من النتيجة."
                    for j in range(1,len(blocks)+1)}
            payload["pages"][str(i)]={"text":values,"figures":{}}
        raw=document_reply_html(json.dumps(payload,ensure_ascii=False),source)
        source.save(tmp/"wide-source.pdf")
    render_preserved_translation(raw,tmp/"wide-source.pdf",tmp/"wide-out.pdf",2,strict_pairs=True)
    with pdf.open(tmp/"wide-out.pdf") as output:
        assert len(output)==1 and "Second heading covers two lines" in output[0].get_text()
        arabic_spans=[pdf.Rect(s["bbox"]) for b in output[0].get_text("dict")["blocks"]
                      for l in b.get("lines",[]) for s in l["spans"]
                      if re.search(r"[\u0621-\u064a]",s["text"])]
        assert arabic_spans
        assert all(r.x0>=min(x[0] for x in limits)-1 and r.x1<=max(x[1] for x in limits)+1 for r in arabic_spans)
print("NATIVE_WIDE_HEADING_FLOW_AND_COLUMN_BOUNDS_PASS")


# Intake regression: no local page ceiling; still reject corrupt or encrypted PDFs.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    for count in (1,20,21,36,101):
        path=d/f"source-{count}.pdf"
        with pdf.open() as doc:
            for i in range(count):
                doc.new_page().insert_text((72,80),"Readable page")
            doc.save(path)
        assert scan_pages(path)==(count,[])
    encrypted=d/"encrypted.pdf"
    with pdf.open() as doc:
        doc.new_page()
        doc.save(encrypted,encryption=pdf.PDF_ENCRYPT_AES_256,owner_pw="owner-test",user_pw="user-test")
    corrupt=d/"corrupt.pdf"
    corrupt.write_bytes(b"not a PDF")
    for path in (encrypted,corrupt):
        try:
            scan_pages(path)
        except (ValueError,RuntimeError):
            pass
        else:
            raise AssertionError(f"Unexpected acceptance of {path.name}")
print("UNLIMITED_LOCAL_PAGE_COUNT_PASS")




# Mixed cost report: per scanned page, including two OCR replies, not per whole PDF.
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    ns={"DATA":d,"csv":csv,"json":json,"re":re}
    exec(compile(ast.Module(body=[funcs["token_report"]],type_ignores=[]),"mixed-cost","exec"),ns)
    job={"id":"mixed","mode":"translate","pages":(36,[0,1,2]),"dir":d}
    for stage,pages,nums in [("translation",36,(20000,10000,5000,35000)),("translation",5,(3000,1000,500,4500)),
                              ("ocr",3,(1000,2000,1000,4000)),("ocr",1,(1000,2000,1000,4000))]:
        usage=dict(zip(("total_input_tokens","total_output_tokens","total_thought_tokens","total_tokens"),nums))
        usage.update({"total_cached_tokens":0,"initial_input_tokens":nums[0]})
        record_usage(d/"token_usage.csv",job["id"],stage,"gemini-helium",1,usage,pages)
    report=ns["token_report"](job,interrupted=True)
    assert "الترجمة (36 صفحة): 39,500 توكن" in report and "OCR (3 صفحة): 8,000 توكن" in report,report
    assert "79.2 د.ع (26.4/صفحة)" in report,report
    assert len(report)<1024,report
print("MIXED_USAGE_SEPARATE_COST_PER_SCANNED_PAGE_PASS")


# Mixed source: overlapping image layers are a single rendered crop.
# Keep correct paragraphs and figures across a correction, reject omissions.
from pdf_preservation import MixedElementState, document_translation_prompt, _check_sections
from html_translation import SECTION
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    def png(color):
        buffer=BytesIO()
        Image.new("RGB",(420,240),color).save(buffer,format="PNG")
        return buffer.getvalue()
    with pdf.open() as doc:
        for i in range(1,37):
            page=doc.new_page(width=595,height=842)
            page.insert_text((72,380),"1. An academic paragraph about thermal energy.")
            page.insert_text((72,640),"2. A separate statement for the reader.")
            if i in (3,5,8,9,13):
                page.insert_image(pdf.Rect(95,190,495,350),stream=png("white"),keep_proportion=False)
                if i in (5,9,13):
                    page.insert_image(pdf.Rect(100,195,490,345),stream=png("lightblue"),keep_proportion=False)
                if i in (9,13):
                    page.insert_image(pdf.Rect(95,410,495,550),stream=png("pink"),keep_proportion=False)
                    page.insert_image(pdf.Rect(100,415,490,545),stream=png("yellow"),keep_proportion=False)
        doc.set_metadata({"keywords":"academic-ocr-rebuilt:11,24,29"})
        assert [len(_document_figures(doc)[i]) for i in (3,5,8,9,13)]==[1,1,1,2,2]
        state=MixedElementState(doc)
        missing_ids=("3","5","8","9","13")
        complete={"pages":{k:{"text":{n:"ترجمة أكاديمية سليمة للمعلومات الواردة في الفقرة" for n in p["text"]},
                    "figures":{n:[] for n in p["figures"]}} for k,p in state.expected.items()}}
        first=json.loads(json.dumps(complete))
        for k in missing_ids:
            first["pages"][k]["figures"].pop("1")
        first["pages"]["9"]["text"].pop("2")
        state.ingest(json.dumps(first,ensure_ascii=False))
        old=state.data["3"]["text"].copy()
        scope=state.missing()
        assert tuple(scope)==missing_ids and scope["9"]=={"text":["2"],"figures":["1"]},scope
        assert not scope["3"]["text"] and scope["13"]["figures"]==["1"]
        prompt=document_translation_prompt(doc,tuple(map(int,scope)),scope)
        assert "ELEMENT repair" in prompt and "PAGE-relative rectangles" in prompt
        assert "Source page 3 (paragraph ID to original text): {}" in prompt
        assert "Source page 9 (paragraph ID to original text):" in prompt
        correction={"pages":{k:{"text":{n:complete["pages"][k]["text"][n] for n in v["text"]},
                   "figures":{n:[] for n in v["figures"]}} for k,v in scope.items()}}
        correction["pages"]["3"]["text"]={"1":"نص مختلف لا يجوز أن يكتب فوق الترجمة الصحيحة"}
        state.ingest(json.dumps(correction,ensure_ascii=False),scope)
        assert not state.missing() and state.data["3"]["text"]==old
        parts=[m[2] for m in SECTION.finditer(state.html())]
        assert _check_sections(parts,doc)==()
        doc.save(d/"mixed-source.pdf")
        render_preserved_translation(state.html(),d/"mixed-source.pdf",d/"mixed-output.pdf",36,strict_pairs=True)
        with pdf.open(d/"mixed-output.pdf") as result:
            assert len(result)>=36 and any(re.search(r"[\u0621-\u064a]",page.get_text()) for page in result)
        # Missing labels must never be synthesized by the bot; invalid
        # response figures or missing Arabic remain pending.
        negative=MixedElementState(doc)
        first["pages"]["3"]["figures"]["1"]=[{"text":"English only"}]
        negative.ingest(json.dumps(first,ensure_ascii=False))
        assert negative.missing()["3"]["figures"]==["1"]
        assert _check_sections([m[2] for m in SECTION.finditer(negative.html())],doc)
        assert MixedElementState.parse('{"pages":{"1":{"text":{"1":"ترجمة"},"figures":{}},"2":{"text":',partial=True).keys()=={"1"}
print("MIXED_LAYERED_FIGURES_ELEMENT_REPAIR_PASS")


# Scientific symbols must not be requested as Arabic and must keep the
# pre-existing paragraph IDs. A model's echo of prose still fails validation.
from pdf_preservation import _scientific_verbatim, _verbatim_source, MixedElementState
notation=[
    "HC CH C C", "C C C C", "H OHOH",
    "R C=CR > R C=CHR > R C=CH , RCH=CHR > RCH=CH > CH =CH",
    "R 2 C=CR 2 > R 2 C=CHR > R 2 C=CH 2 , RCH=CHR > RCH=CH 2 > CH 2 =CH 2",
    "\uf064","H R B H","C C C C","R R \uf064 R X R X",
    "25 mol/L","10 µm","5 kg/m³","120 mmHg","PV = nRT","E = mc²","A ⇒ B",
    "CH3COOH","H2SO4 + 2NaOH ⇒ Na2SO4 + 2H2O","https://doi.org/10.1000/x"]
for value in notation:
    assert _verbatim_source(value),repr(value)
for value in ("BONE","HEAT","ACID","MASS","WATER","AIM","TIP","DNA","EDTA","ATP","NO",
              "INTRODUCTION","Ethanol","The cell is large.","of the DNA","α-helix",
              "HR","AI","OK","LAW","TAX","CASE","VAT","CPU","RAM","MRI","FIBRES","BLOOD",
              "HEAT 10","WATER + ACID","TIP P","TIP 20","2. BONE"):
    assert not _verbatim_source(value),repr(value)
print("NINE_SCIENTIFIC_ELEMENTS_AND_PROSE_NEGATIVES_PASS")

with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    source=d/"original.pdf"
    prepared=d/"prepared.pdf"
    lines=["PV = nRT","C C C C","H OHOH","25 mol/L","HEAT","WATER","DNA","EDTA",
           "The laboratory technician measures temperature in every sample and records the change carefully."]
    with pdf.open() as doc:
        page=doc.new_page(width=595,height=842)
        for n,line in enumerate(lines):
            page.insert_text((72,80+n*70),line,fontsize=11)
        doc.set_metadata({"keywords":"academic-ocr-rebuilt:2"})
        doc.save(prepared)
        state=MixedElementState(doc)
        blocks=_document_blocks(doc[0])
        indices={text.strip():str(i) for i,(_,_,text) in enumerate(blocks,1)}
        assert set(lines)==set(indices),indices
        expected=state.expected["1"]["text"]
        assert set(expected)=={indices[v] for v in lines[4:]},expected
        prompt=document_translation_prompt(doc)
        index=json.JSONDecoder().raw_decode(prompt.split("Source page 1 (paragraph ID to original text): ",1)[1])[0]
        assert set(index)==set(expected),index
        invalid={indices["HEAT"]:"",indices["DNA"]:"DNA",indices["EDTA"]:"[[KEEP]]",indices[lines[-1]]:"أ"}
        state.ingest(json.dumps({"pages":{"1":{"text":invalid,"figures":{}}}}))
        reasons=state.missing_reasons()["1"]["text"]
        assert reasons[indices["HEAT"]]=="empty"
        assert reasons[indices["WATER"]]=="missing_key"
        assert reasons[indices["DNA"]]=="no_arabic" and reasons[indices["EDTA"]]=="no_arabic"
        assert reasons[indices[lines[-1]]]=="short_arabic"
        assert _check_sections([m[2] for m in SECTION.finditer(state.html())],doc)==(1,)
        translated={indices[line]:ar for line,ar in zip(lines[4:],
             ["الحرارة","الماء","الحمض النووي (DNA)","حمض الإيثيلين ثنائي الأمين رباعي الأسيتيك (EDTA)",
              "يقيس فني المختبر درجة الحرارة في كل عينة ويسجل التغير بعناية."])}
        state.ingest(json.dumps({"pages":{"1":{"text":translated,"figures":{}}}},ensure_ascii=False))
        assert not state.missing()
        assert _check_sections([m[2] for m in SECTION.finditer(state.html())],doc)==()
        # A returned KEEP marker or missing prose remains invalid in the
        # normal HTML conversion too, not just in the mixed state.
        unsafe=document_reply_html(json.dumps({"pages":{"1":{"text":invalid,"figures":{}}}}),doc)
        assert _check_sections([m[2] for m in SECTION.finditer(unsafe)],doc)==(1,)
        # A saved completed set of Arabic prose, without scientific IDs,
        # must resume locally and deliver without another model request.
        (d/"translation-elements.json").write_text(json.dumps({
            "version":1,"fingerprint":hashlib.sha256(prepared.read_bytes()).hexdigest(),
            "response":state.raw()},ensure_ascii=False),encoding="utf-8")
    source.write_bytes(prepared.read_bytes())
    job={"id":"scientific","mode":"translate","pages":(1,[0]),"dir":d,"file":source}
    def forbidden_request(*a,**kw):raise AssertionError("verified source notation must not cause a provider retry")
    ns={"json":json,"re":re,"pdf":pdf,"hashlib":hashlib,"model_request":forbidden_request}
    exec(compile(ast.Module(body=[funcs["perform_mixed_element_translation"],funcs["perform_translation"]],
                            type_ignores=[]),"scientific-resume","exec"),ns)
    assert list(ns["perform_translation"](job,"pdf"))==[1]
    with pdf.open(d/"translation-html.pdf") as output:
        joined=" ".join(p.get_text() for p in output)
        for v in lines[:4]:
            assert v in joined,v
        assert re.search(r"[\u0621-\u064a]",joined)
print("SCIENTIFIC_KEEP_LOCAL_RESUME_FINAL_PDF_AND_REJECTION_DETAILS_PASS")


# Two trusted test identities; never expose another chat's jobs or callbacks.
import sqlite3
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    env={"OWNER_TELEGRAM_ID":"101","ADDITIONAL_OWNER_TELEGRAM_IDS":"202, 303,202"}
    def fake_db():
        return sqlite3.connect(d/"isolated.sqlite3")
    ns={"os":SimpleNamespace(getenv=lambda key,default="":env.get(key,default)),
        "sqlite3":sqlite3,"db":fake_db,"re":re,"time":time,"DATA":d,
        "asyncio":asyncio,"active":{},"probe_running":False,
        "keyboard":lambda rows,j=None:rows,"HOME":[]}
    names=("owner","additional_owner_ids","owner_ids","allowed","busy_other","ensure_jobs_schema","persist","resume_ocr","click")
    exec(compile(ast.Module(body=[funcs[name] for name in names],type_ignores=[]),"multi-owner","exec"),ns)
    def update(chat, user=None, kind="private",query=None):
        return SimpleNamespace(effective_chat=SimpleNamespace(id=chat,type=kind),
                               effective_user=SimpleNamespace(id=chat if user is None else user),
                               callback_query=query)
    assert ns["owner_ids"]()=={101,202,303}
    assert all(ns["allowed"](update(i)) for i in (101,202,303))
    assert not ns["allowed"](update(404)) and not ns["allowed"](update(202,kind="group"))
    assert not ns["allowed"](update(202,user=101))
    for invalid in ("202,","202,foo","-5","0","9223372036854775808"):
        env["ADDITIONAL_OWNER_TELEGRAM_IDS"]=invalid
        try:ns["additional_owner_ids"]()
        except ValueError:pass
        else:raise AssertionError("invalid additional ID accepted")
    env["ADDITIONAL_OWNER_TELEGRAM_IDS"]="202"
    with fake_db() as con:
        con.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY,kind TEXT,state TEXT,updated INTEGER)")
        con.execute("INSERT INTO jobs VALUES (?,?,?,?)",("a"*10,"translate","توقّف، تگدر تعيد المحاولة",1))
        ns["ensure_jobs_schema"](con,101)
        ns["ensure_jobs_schema"](con,101)
        assert con.execute("SELECT chat_id FROM jobs").fetchone()==(101,)
    job1={"id":"a"*10,"mode":"translate","chat":101,"dir":d,"stage":"review"}
    job2={"id":"b"*10,"mode":"translate","chat":202,"dir":d,"stage":"quote"}
    ns["persist"](job2,"بانتظار موافقتك")
    ns["active"].update({101:job1,202:job2})
    assert ns["resume_ocr"]("a"*10,202,"pdf") is None
    assert ns["resume_ocr"]("b"*10,101,"pdf") is None
    class Message:
        def __init__(self):self.replies=[]
        async def reply_text(self,text,**kw):self.replies.append(text)
    class Query:
        def __init__(self,data):self.data=data;self.message=Message()
        async def answer(self):pass
    async def test_accounts():
        q1=Query("orders");q2=Query("orders");q3=Query("orders")
        await ns["click"](update(101,query=q1),SimpleNamespace())
        await ns["click"](update(202,query=q2),SimpleNamespace())
        await ns["click"](update(404,query=q3),SimpleNamespace())
        assert "a"*10 in q1.message.replies[0] and "b"*10 not in q1.message.replies[0]
        assert "b"*10 in q2.message.replies[0] and "a"*10 not in q2.message.replies[0]
        assert not q3.message.replies
        foreign=Query("a"*10+":cancel")
        await ns["click"](update(202,query=foreign),SimpleNamespace())
        assert job1["stage"]=="review" and job2["stage"]=="quote" and not foreign.message.replies
        foreign_help=Query("a"*10+":help")
        await ns["click"](update(202,query=foreign_help),SimpleNamespace())
        assert not foreign_help.message.replies
        own=Query("b"*10+":cancel")
        await ns["click"](update(202,query=own),SimpleNamespace())
        assert job2["stage"]=="cancelled" and job1["stage"]=="review"
        job1["stage"]="busy"
        assert ns["busy_other"](202) and not ns["busy_other"](101)
        busy=Query("translate")
        await ns["click"](update(202,query=busy),SimpleNamespace())
        assert busy.message.replies and ns["active"][202] is job2
    asyncio.run(test_accounts())
print("OWNER_ALLOWLIST_ACCOUNT_ISOLATION_AND_MIGRATION_PASS")


# Native framed scientific diagrams must be copied intact, not sliced where
# individually positioned atom labels happen to share a baseline. Word-style
# wrapping with trailing alignment spaces is not a new paragraph.
from pdf_preservation import _framed_vector_regions, _verbatim_source, MixedElementState
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as source:
        page=source.new_page(width=595,height=842)
        frame=pdf.Rect(110,80,480,220)
        page.draw_rect(frame,color=(0,0,0),width=1.5)
        page.draw_line((190,140),(230,140),color=(0,0,0),width=1)
        page.draw_line((190,144),(230,144),color=(0,0,0),width=1)
        page.draw_line((240,133),(275,110),color=(0,0,0),width=1)
        page.insert_text((165,146),"H2C",fontsize=12)
        page.insert_text((232,146),"CH",fontsize=12)
        page.insert_text((277,112),"CH3",fontsize=12)
        page.insert_text((210,185),"1-propene",fontsize=12)
        page.insert_text((180,130),"1",fontsize=8,color=(1,0,0))
        page.insert_text((245,130),"2",fontsize=8,color=(1,0,0))
        # An orthogonal grid must not be classified as a vector diagram.
        table=pdf.Rect(110,600,480,690)
        page.draw_rect(table,color=(0,0,0))
        page.draw_line((295,600),(295,690))
        page.draw_line((110,645),(480,645))
        page.insert_text((125,630),"First column",fontsize=12)
        page.insert_text((310,630),"Second column",fontsize=12)
        # Separate PDF text blocks, but three actual paragraphs.
        lines=[
            "Boiling point rises as the number of carbon atoms increases",
            "and the intermolecular forces become stronger between them",
            "until the chain requires more energy to separate molecules.",
            "Solubility depends on the interaction of these compounds with",
            "the solvent.                                                    ",
            "Notice: The carbon bond changes the electron distribution in",
            "the molecule."
        ]
        for j,line in enumerate(lines):
            page.insert_text((70,260+24*j),line,fontsize=14)
        regions=_framed_vector_regions(page)
        assert len(regions)==1 and regions[0].contains(frame),regions
        _,bands,blocks=_document_layout(page)
        assert blocks[0][2]=="0" and bands[blocks[0][0]-1][0].contains(frame),blocks
        assert [next(t for _,_,t in blocks if t.startswith(prefix)) for prefix in
                ("Boiling point","Solubility","Notice:")]==[
                    " ".join(s.strip() for s in lines[:3]),
                    " ".join(s.strip() for s in lines[3:5]),
                    " ".join(s.strip() for s in lines[5:])],blocks
        # Table rows still remain normal text entries, never absorbed.
        assert any("First column" in t for _,_,t in blocks)
        state=MixedElementState(source)
        assert state.expected["1"]["figures"]=={"1"}
        assert all("1-propene" not in t for t in state.expected["1"]["text"].values())
        payload={"pages":{"1":{"text":{
            key:"ترجمة عربية كاملة للنص العلمي المذكور في المستند" for key in state.expected["1"]["text"]
        },"figures":{"1":[{"label_id":1,"text":"بروبين","box":[0,0,10,10]}]}}}}
        state.ingest(json.dumps(payload,ensure_ascii=False))
        assert not state.missing(),state.missing()
        assert state.data["1"]["figures"]["1"][0]["box"]!=[0,0,10,10]
        assert "Native figure label IDs" in document_translation_prompt(source)
        raw=state.html()
        source.save(d/"native.pdf")
    render_preserved_translation(raw,d/"native.pdf",d/"translated.pdf",1,strict_pairs=True)
    with pdf.open(d/"translated.pdf") as output:
        # The full chemical frame and individual paths still exist in the
        # output; the translation is not a substitute for the vector graphic.
        assert any(p.get_images() for p in output), "annotated source figure missing"
        assert any("Boiling point" in p.get_text() for p in output)
print("NATIVE_VECTOR_FRAME_AND_WRAPPED_PARAGRAPH_PASS")

# Balanced groups obey the six-sentence cap and never cut a sentence merely
# to satisfy the approximate 90-word reading guideline.
from pdf_preservation import _balanced_sentence_targets
r=pdf.Rect(0,0,1,1)
def planned(text):
    return _balanced_sentence_targets([(r,text)])
assert planned("One. Two. Three. Four. Five. Six. Seven.")==[4,3]
assert planned("One. Two. Three. Four. Five. Six.")==[6]
assert planned("One. Two. Three. Four. Five. Six. Seven. Eight.")==[4,4]
assert planned("One. Two. Three. Four. Five. Six. Seven")==[4,3]
assert planned(" ".join(["word"]*180)+".")==[1]
assert planned((" ".join(["word"]*70)+". ")*3)==[2,1]
with pdf.open() as source:
    page=source.new_page(width=595,height=842)
    page.insert_text((55,100),"One. Two. Three. Four. Five. Six. Seven.",fontsize=12)
    _,_,blocks=_document_layout(page)
    assert [t for _,_,t in blocks]==["One. Two. Three. Four.","Five. Six. Seven."],blocks
print("BALANCED_SENTENCE_GROUPS_SOFT_WORD_TARGET_PASS")



# Filled strips from a Word-exported double border form one real graphic,
# not 24 separate text/image pieces. Gemini supplies individualized labels.
from pdf_preservation import _vector_label_hints, _relative_box, _compact_figure_flow
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    with pdf.open() as source:
        page=source.new_page(width=595,height=842)
        frame=pdf.Rect(110,200,510,430)
        for inset in (0,3):
            x0,y0,x1,y1=frame+pdf.Rect(inset,inset,-inset,-inset)
            for rect in (pdf.Rect(x0,y0,x1,y0+2),pdf.Rect(x0,y1-2,x1,y1),
                         pdf.Rect(x0,y0+2,x0+2,y1-2),pdf.Rect(x1-2,y0+2,x1,y1-2)):
                page.draw_rect(rect,color=None,fill=(0,0,0))
        for x,label in ((180,"1-propene"),(370,"1-butene")):
            page.draw_line((x,265),(x+25,285),width=1)
            page.draw_line((x+25,285),(x+50,265),width=1)
            page.insert_text((x-18,263),"CH3",fontsize=10)
            page.insert_text((x-24,320),label,fontsize=12)
        page.insert_text((72,100),"Molecular structure and classification.",fontsize=14)
        page.insert_text((72,500),"This sentence must follow the graphic.",fontsize=14)
        regions=_framed_vector_regions(page)
        assert len(regions)==1 and regions[0].contains(frame),regions
        figure=_document_figures(source)[1][0]
        assert figure==regions[0] and _compact_figure_flow(page,[figure])
        hints=_vector_label_hints(page,figure)
        assert [label for _,label in hints]==["1-propene","1-butene"],hints
        state=MixedElementState(source)
        text={n:"ترجمة النص العلمي بصورة أكاديمية صحيحة" for n in state.expected["1"]["text"]}
        assert len(text)==2,state.expected
        def reply(rows):
            return json.dumps({"pages":{"1":{"text":text,"figures":{"1":rows}}}},ensure_ascii=False)
        state.ingest(reply([]))
        assert state.missing()=={"1":{"text":[],"figures":["1"]}}
        rows=[{"label_id":n,"text":t,"box":[0,0,1,1]} for n,t in enumerate(("بروبين","بيوتين"),1)]
        state.ingest(reply(rows[:1]))
        assert state.missing()["1"]["figures"]==["1"]
        state.ingest(reply(rows))
        assert not state.missing()
        assert [r["box"] for r in state.data["1"]["figures"]["1"]]==[_relative_box(a,figure) for a,_ in hints]
        raw=state.html()
        assert _check_sections(_parts(raw,1)[0],source)==()
        source.save(d/"border.pdf")
    render_preserved_translation(raw,d/"border.pdf",d/"translated.pdf",1,strict_pairs=True)
    with pdf.open(d/"translated.pdf") as result:
        assert any(p.get_images() for p in result)
        assert any("This sentence must follow the graphic." in p.get_text() for p in result)
print("COMPOSITE_VECTOR_FRAME_GEMINI_LABEL_IDS_AND_LOCKED_CROP_PASS")

# A sparse final continuation sheet can be reused by the next compatible
# portrait page, even when the previous original page was complex.
from pdf_preservation import _paired_continuation, _part_html
with pdf.open() as doc, pdf.open() as out:
    for t in ("First source paragraph.", "Next original paragraph."):
        page=doc.new_page(width=595,height=842)
        page.insert_text((72,120),t,fontsize=14)
    payload={"pages":{str(i):{"text":{"1":"ترجمة الفقرة العلمية"},"figures":{}} for i in (1,2)}}
    parts=_parts(document_reply_html(json.dumps(payload,ensure_ascii=False),doc),2)[0]
    archive=pdf.Archive()
    registered=set()
    carry={}
    assert _paired_continuation(out,doc,doc[0],parts[0],archive,
        lambda part:_part_html(part,doc,1,archive,registered,{}),(),carry_out=carry)
    assert len(out)==1 and carry["y"]<300
    assert _paired_continuation(out,doc,doc[1],parts[1],archive,
        lambda part:_part_html(part,doc,2,archive,registered,{}),(),flow=carry)
    assert len(out)==1 and all(t in out[0].get_text() for t in ("First source paragraph.","Next original paragraph."))
print("NATIVE_A4_SPARSE_CONTINUATION_TAIL_REUSE_PASS")


# The source label may be a large multiline explanation (not a proposed
# painting area). A bounded source anchor is safe; the target stays strict.
from html_translation import _figure_box, _localized_crop
with pdf.open() as graphic:
    page=graphic.new_page(width=710,height=284)
    page.draw_line((90,80),(240,120),width=2)
    page.draw_line((240,120),(380,80),width=2)
    page.insert_text((30,220),"A multiline explanation about this diagram.",fontsize=18,color=(1,0,0))
    page.insert_text((30,243),"Keep the source text and graphic unchanged.",fontsize=18,color=(1,0,0))
    page.insert_text((30,266),"Add the corresponding Arabic explanation.",fontsize=18,color=(1,0,0))
    pix=page.get_pixmap(alpha=False)
    box=[48,720,970,985]
    assert _figure_box(box,pix,anchor=True).get_area()>.22*pix.width*pix.height
    try:_figure_box(box,pix)
    except ValueError:pass
    else:raise AssertionError("oversized target accepted")
    row={"text":"شرح علمي يوضح فكرة الرسم ويجب أن يحافظ على النص الأصلي بموضعه مع إضافة الترجمة العربية المناسبة.","box":box}
    png=_localized_crop(pix,json.dumps([row],ensure_ascii=False))
    assert pdf.Pixmap(png).width>=pix.width
    source_png=pix.tobytes("png")
with tempfile.TemporaryDirectory() as d, pdf.open() as doc:
    d=Path(d)
    page=doc.new_page(width=595,height=842)
    page.insert_text((72,100),"The following scientific figure illustrates the mechanism.",fontsize=12)
    page.insert_image(pdf.Rect(100,180,500,340),stream=source_png)
    page.insert_image(pdf.Rect(100,400,500,560),stream=source_png)
    doc.set_metadata({"keywords":"academic-ocr-rebuilt:99"})
    state=MixedElementState(doc)
    text={n:"ترجمة علمية أكاديمية صحيحة للنص السابق" for n in state.expected["1"]["text"]}
    assert state.expected["1"]["figures"]=={"1","2"}
    invalid={**row,"box":[48,720,1100,985]}
    first={"pages":{"1":{"text":text,"figures":{"1":[row],"2":[invalid]}}}}
    state.ingest(json.dumps(first,ensure_ascii=False))
    assert state.missing()=={"1":{"text":[],"figures":["2"]}},state.missing()
    assert state.missing_reasons()["1"]["figures"]["2"]=="invalid_label_bounds"
    assert state.data["1"]["text"]==text
    correction={"pages":{"1":{"text":{},"figures":{"2":[row]}}}}
    state.ingest(json.dumps(correction,ensure_ascii=False),state.missing())
    assert not state.missing()
    raw=state.html()
    assert _check_sections(_parts(raw,1)[0],doc)==()
    doc.save(d/"wide-label.pdf")
    render_preserved_translation(raw,d/"wide-label.pdf",d/"out.pdf",1,strict_pairs=True)
    with pdf.open(d/"out.pdf") as result:
        assert any(p.get_images() for p in result)
        assert any("scientific figure" in p.get_text() for p in result)
print("LARGE_SOURCE_LABEL_DISTINCT_TARGET_AND_SCOPED_IMAGE_PREFLIGHT_PASS")


# Paid-service quality gate: actual MuPDF rendering must retain scientific
# glyphs including superscript plus, not merely preserve the response string.
from pdf_preservation import _render_quality, _preserve_locant, _LIST_START, _translation_complete, _paired_continuation, TranslationCheck
from arabic_style import styled_paragraph, font_css
from html_translation import _dedupe_figure_labels, _segment_crosses
assert _LIST_START.match("3- dehalogenation")
assert not _LIST_START.match("2-Hexene")
assert _preserve_locant("2-Hexene","٢. هكسين")=="2-هكسين"
assert _preserve_locant("1,4-Hexadiene","١،٤. هكسادايين")=="1,4-هكسادايين"
assert not _translation_complete("الترجمة □","Normal words")
assert _translation_complete("الترجمة □","Check □")
with pdf.open() as source, pdf.open() as output:
    source.new_page(width=595,height=842).insert_text((30,50),"Source formula")
    page=output.new_page(width=595,height=842)
    archive=pdf.Archive()
    science="شحنة ⁺Br و CH₂=CH₂ ⇒ α، فاصلة , ونقطة . و ± × ÷ ∫ ∑ ∞ ≤ ≥"
    html=styled_paragraph(science,(0,14,False,False,False,0),[])
    spare,_=page.insert_htmlbox(pdf.Rect(40,40,555,140),html,css=font_css(archive),archive=archive,scale_low=1)
    assert spare>=0
    rendered=page.get_text()
    assert all(c in rendered for c in "⁺₂⇒α,.;" if c!=";"),repr(rendered)
    assert "⁺Br" in rendered.replace("\u200e","").replace("\n",""),repr(rendered)
    assert not any(c[1]==0 for span in page.get_texttrace() for c in span["chars"] if c[0] not in (8206,8207))
    output.new_page(width=595,height=842)
    _render_quality(output,source,set())
    assert len(output)==1
    output.new_page(width=595,height=842)
    _render_quality(output,source,{1})
    assert len(output)==2
    # A genuine .notdef in a known font must be caught, not silently sent.
    broken=output[0]
    broken.insert_text((30,200),"x",fontname="helv")
    original_trace=pdf.Page.get_texttrace
    def injected_trace(p,*args,**kwargs):
        traces=original_trace(p,*args,**kwargs)
        if p.parent is output and p.number==0:
            traces.append({"font":"TestMissingGlyph","chars":[(65533,0,(10,10),(10,10,15,15))]})
        return traces
    pdf.Page.get_texttrace=injected_trace
    try:
        try:
            _render_quality(output,source,{1})
            raise AssertionError("missing glyph accepted")
        except TranslationCheck as error:
            assert str(error)=="pdf_glyph_missing" and error.pages==(1,)
    finally:
        pdf.Page.get_texttrace=original_trace
assert _segment_crosses(pdf.Point(0,0),pdf.Point(10,10),pdf.Point(0,10),pdf.Point(10,0))
assert not _segment_crosses(pdf.Point(0,0),pdf.Point(10,0),pdf.Point(0,10),pdf.Point(10,10))
with pdf.open() as doc:
    p=doc.new_page(width=300,height=200)
    p.insert_text((40,40),"Label")
    pix=p.get_pixmap()
    labels=[{"text":"تسمية","box":[100,100,300,250]},
            {"text":"تسمية","box":[105,102,305,250]},
            {"text":"تسمية","box":[600,100,800,250]}]
    assert len(_dedupe_figure_labels(labels,pix))==2
print("PAID_QUALITY_GLYPH_LOCANT_BLANK_AND_LABEL_DEDUP_PASS")


from pdf_preservation import _detached_source_art
from html_translation import _verify_source_pixels
with pdf.open() as original, pdf.open() as canvas:
    p=original.new_page(width=595,height=842)
    p.insert_text((45,80),"First complete paragraph.")
    p.insert_text((45,420),"Second complete paragraph.")
    # Standalone unframed connected molecular drawing.
    p.draw_line(pdf.Point(150,160),pdf.Point(230,210),color=(0,0,0),width=2)
    p.draw_line(pdf.Point(230,210),pdf.Point(310,160),color=(0,0,0),width=2)
    p.draw_line(pdf.Point(310,160),pdf.Point(380,210),color=(0,0,0),width=2)
    _,bands,_=_document_layout(p)
    graphics=_detached_source_art(p,bands,[])
    assert len(graphics)==1 and graphics[0].contains(pdf.Rect(150,160,380,210))
    pix=p.get_pixmap(clip=graphics[0],alpha=False)
    q=canvas.new_page(width=pix.width,height=pix.height)
    q.insert_image(q.rect,pixmap=pix)
    _verify_source_pixels(q,pix)
    q.draw_rect(pdf.Rect(50,0,70,40),fill=(1,1,1),color=None)
    try:
        _verify_source_pixels(q,pix)
        raise AssertionError("erased portion of original graphic passed")
    except ValueError as exc:
        assert "visual content changed" in str(exc)
print("DETACHED_SOURCE_GRAPHIC_AND_VISUAL_PIXEL_GUARD_PASS")


# The actual alkene lecture revealed a lower-margin subscript clipped by the
# folio filter, and Symbol-font list bullets parsed as ordinary prose.
from pdf_preservation import _generic_bands, _adjacent_numeric_fragment, _with_list_marker
assert _LIST_START.match("\uf0b7 Unsaturated = contain a double bond")
assert "\uf0b7" not in _with_list_marker("<p>ترجمة</p>","\uf0b7 Unsaturated")
assert "•" in _with_list_marker("<p>ترجمة</p>","\uf0b7 Unsaturated")
with pdf.open() as source:
    page=source.new_page(width=595,height=842)
    page.insert_text((45,710),"The most substituted alkene is",fontname="hebo",fontsize=14)
    page.insert_text((45,730),"favoured.",fontname="hebo",fontsize=14)
    page.insert_text((75,760),"CH",fontname="hebo",fontsize=14)
    x=75+pdf.get_text_length("CH",fontname="hebo",fontsize=14)
    page.insert_text((x,764),"2",fontname="hebo",fontsize=9)
    page.insert_text((295,825),"1",fontsize=10)
    rows=_generic_bands(page)
    assert any(t.endswith("2") and r.x1>x+2 for r,t in rows),rows
    assert not any(t=="1" for _,t in rows),rows
    assert any("alkene is favoured." in t for _,_,t in _document_blocks(page)),_document_blocks(page)
print("LOW_MARGIN_SUBSCRIPT_SYMBOL_BULLET_AND_BOLD_WRAP_PASS")


# Every visible non-Arabic input character is routed to a font which
# actually contains it; uncommon maths are not in a fixed regex whitelist.
from arabic_style import unsupported_glyphs, _glyph_family, styled_paragraph
from pdf_preservation import _source_symbol_map, _normalized_translation, _glyph_reason
broad="فواصل , . ; شحنة ⁺Br و CH₂=CH₂ ⇒ α ∲ ⨌ ⏞ 𝛿 ℏ ℃ ⟂ ∞ ≤ ≥ ← → ⋯ ⦿ ±"
assert not unsupported_glyphs(broad),unsupported_glyphs(broad)
assert _glyph_family("⏞")=="AcademicMath" or _glyph_family("⏞") is not None
with pdf.open() as d:
    page=d.new_page(width=800,height=200)
    archive=pdf.Archive()
    html=styled_paragraph(broad,(0,16,False,False,False,0),[])
    spare,_=page.insert_htmlbox(pdf.Rect(20,20,780,160),html,css=font_css(archive),archive=archive,scale_low=1)
    assert spare>=0
    assert not any(c[1]==0 for span in page.get_texttrace() for c in span["chars"]
                   if c[0] not in (9,10,13,32,8204,8205,8206,8207))
    assert "⁺Br" in page.get_text().replace("\n","").replace("\u200e","")
# Only the same actual original PUA glyph from a verified Symbol span
# is converted. A custom-font code must never be guessed.
class SymbolPage:
    def get_text(self,*a,**kw):
        return {"blocks":[{"lines":[{"spans":[
            {"font":"ABCDEF+SymbolMT","text":"\uf02c\uf064\uf0b7"},
            {"font":"Wingdings","text":"\uf021"}]}]}]}
mapping=_source_symbol_map(SymbolPage())
assert mapping=={"\uf02c":",","\uf064":"δ","\uf0b7":"•"},mapping
assert _normalized_translation("العربية \uf02c \uf064","source \uf02c \uf064",mapping)=="العربية , δ"
assert _glyph_reason(_normalized_translation("ترجمة \uf021","source \uf021",mapping))=="unsupported_glyph_U+F021"
assert _glyph_reason(_normalized_translation("ترجمة \uf064","different source",mapping))=="unsupported_glyph_U+F064"
with pdf.open() as source:
    pg=source.new_page(width=595,height=842)
    pg.insert_text((50,100),"First paragraph is independent.")
    pg.insert_text((50,160),"Second paragraph is independent.")
    state=MixedElementState(source)
    wanted=state.expected["1"]["text"]
    assert len(wanted)==2,wanted
    a,b=list(wanted)
    state.ingest(json.dumps({"pages":{"1":{"text":{a:"ترجمة سليمة للفكرة الأولى",b:"ترجمة الفكرة الثانية \uf021"},"figures":{}}}},ensure_ascii=False))
    assert state.missing()=={"1":{"text":[b],"figures":[]}}
    assert state.missing_reasons()["1"]["text"][b]=="unsupported_glyph_U+F021"
    state.ingest(json.dumps({"pages":{"1":{"text":{b:"ترجمة سليمة للفكرة الثانية"},"figures":{}}}},ensure_ascii=False),state.missing())
    assert not state.missing()
    assert state.data["1"]["text"][a]=="ترجمة سليمة للفكرة الأولى"
print("GENERAL_FONT_COVERAGE_LEGACY_SYMBOL_AND_SCOPED_GLYPH_REPAIR_PASS")

# A valid paid figure response must survive a failed local arrow/overlay
# layout without asking Gemini again. Keep the source pixels untouched.
from unittest.mock import patch
from html_translation import FigureLabelError, _localized_crop
import numpy as np
with pdf.open() as d:
    pg=d.new_page(width=664,height=229)
    pg.draw_rect(pdf.Rect(1,1,663,228),color=(0,0,0),width=2)
    pg.insert_text((24,35),"Electrophilic Addition",fontsize=18)
    pg.insert_text((24,90),"Step 1: Pi electrons attack the electrophile.",fontsize=16)
    pg.draw_line((44,107),(342,107),color=(0,0,0),width=1)
    pg.insert_text((24,155),"Step 2: Nucleophile attacks the carbocation.",fontsize=16)
    pix=pg.get_pixmap(alpha=False)
    rows=[{"box":[35,70,400,165],"text":"الإضافة الإلكتروفيلية"},
          {"box":[35,315,970,415],"text":"الخطوة الأولى: تهاجم إلكترونات الرابطة π الكاشف الإلكتروفيلي."},
          {"box":[35,615,970,700],"text":"الخطوة الثانية: يهاجم النيوكليوفيل الكربوكاتيون."}]
    with patch("html_translation._localized_crop_impl",side_effect=ValueError("figure source visual content changed")):
        out=pdf.Pixmap(_localized_crop(pix,json.dumps(rows,ensure_ascii=False)))
        assert out.height>pix.height and out.width==pix.width
        assert out.samples[:len(pix.samples)]==pix.samples
        # No malformed glyph is hidden by the layout fallback.
        try:
            _localized_crop(pix,json.dumps([{"box":[35,70,400,165],"text":"ترجمة \uf021"}]))
            raise AssertionError("unsupported glyph accepted")
        except FigureLabelError as exc:
            assert exc.code=="label_unsupported_glyph_U+F021",exc.code
    # Normal safe-placement route must still render.
    assert _localized_crop(pix,json.dumps(rows,ensure_ascii=False))
print("FIGURE_LOCAL_LAYOUT_RESCUE_AND_PRECISE_GLYPH_REASON_PASS")
#
# Nested raster layers and their matching frames must share one figure ID.
def test_duplicate_figure_regions():
    from pdf_preservation import _unique_figure_regions
    outer=pdf.Rect(100,100,490,240)
    inner=pdf.Rect(103,103,484,234)
    inset=pdf.Rect(120,110,210,150)
    other=pdf.Rect(100,270,490,410)
    assert _unique_figure_regions([inner,other,outer,inset])==[outer,inset,other]
    assert _unique_figure_regions([inner,outer,other],vectors=[inner])==[inner,other]
    assert _unique_figure_regions([outer,outer,other])==[outer,other]
    # Adjacent and materially different figures must remain separate.
    assert len(_unique_figure_regions([outer,pdf.Rect(105,105,480,220)]))==2

test_duplicate_figure_regions()
print("PDF_DUPLICATE_FIGURE_REGIONS_PASS")

def test_layered_figure_pagination():
    import json
    import pdf_preservation as m
    with tempfile.TemporaryDirectory() as td, pdf.open() as art, pdf.open() as source:
        folder=Path(td)
        graphic=art.new_page(width=390,height=130)
        graphic.draw_line((10,20),(380,110),color=(0,0,0),width=2)
        pixels=graphic.get_pixmap()
        page=source.new_page(width=595,height=842)
        page.insert_text((80,100),"Here is the reaction mechanism",fontsize=14)
        page.insert_image(pdf.Rect(100,150,490,280),pixmap=pixels,keep_proportion=False)
        page.insert_image(pdf.Rect(103,153,484,274),pixmap=pixels,keep_proportion=False)
        page.insert_text((80,320),"The reaction forms a transition state.",fontsize=14)
        assert len(m.source_figures(source)[1])==2
        assert len(m._document_figures(source)[1])==1
        values={str(i):"هذه آلية التفاعل وتتكون الحالة الانتقالية عند اجتماع المواد المتفاعلة."
                for i,(_,_,t) in enumerate(m._document_layout(page)[2],1) if not m._verbatim_source(t)}
        raw=m.document_reply_html(json.dumps({"pages":{"1":{"text":values,"figures":{}}}},
                                             ensure_ascii=False),source)
        source.save(folder/"source.pdf")
        m.render_preserved_translation(raw,folder/"source.pdf",folder/"out.pdf",1,strict_pairs=True)
        with pdf.open(folder/"out.pdf") as result:
            assert len(result)==1
            assert any("\u0621"<=c<="\u064a" or "\ufe70"<=c<="\ufeff" for c in result[0].get_text())

test_layered_figure_pagination()
print("PDF_LAYERED_FIGURE_PAGINATION_PASS")

def test_native_document_shared_sheets():
    import json
    import pdf_preservation as m
    with tempfile.TemporaryDirectory() as td, pdf.open() as art, pdf.open() as source:
        folder=Path(td)
        for title in ("First short paragraph","Second short paragraph","Third short paragraph"):
            page=source.new_page(width=595,height=842)
            page.insert_text((80,100),title,fontsize=14)
        source.new_page(width=595,height=842)  # trailing blank
        assert m._native_document_flow(source)
        pages={}
        for i,page in enumerate(source,1):
            texts={str(j):"هذه فقرة علمية قصيرة" for j,(_,_,t) in
                   enumerate(m._document_layout(page)[2],1) if not m._verbatim_source(t)}
            pages[str(i)]={"text":texts,"figures":{}}
        raw=m.document_reply_html(json.dumps({"pages":pages},ensure_ascii=False),source)
        source.save(folder/"source.pdf")
        m.render_preserved_translation(raw,folder/"source.pdf",folder/"out.pdf",4,strict_pairs=True)
        with pdf.open(folder/"out.pdf") as result:
            assert len(result)==1
            text=result[0].get_text()
            assert all(t in text for t in ("First short paragraph","Second short paragraph","Third short paragraph"))

test_native_document_shared_sheets()
print("PDF_NATIVE_DOCUMENT_SHARED_SHEETS_PASS")
