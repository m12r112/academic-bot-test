import ast, os, tempfile
from pathlib import Path
import pymupdf as pdf
from ocr_html_chromium import render, END
from docx import Document
from office_intake import validate_ooxml, export_pdf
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

print("OFFLINE_SMOKE_PASS")
