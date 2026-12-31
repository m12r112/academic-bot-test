"""Offline regression: recheck a full saved response before a paid repair."""
import ast
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pymupdf as pdf


def run_checks():
    tree=ast.parse(Path("bot.py").read_text(encoding="utf-8-sig"))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="perform_translation")
    def no_request(*args,**kwargs):
        raise AssertionError("A saved complete reply must be tried before Google")
    ns={"pdf":pdf,"hashlib":hashlib,"json":json,"model_request":no_request}
    exec(compile(ast.Module(body=[function],type_ignores=[]),"cached-resume","exec"),ns)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        with pdf.open() as doc:
            page=doc.new_page(width=595,height=842)
            page.insert_text((72,100),"A source paragraph.")
            doc.save(root/"source.pdf")
        source=root/"source.pdf"
        fingerprint=hashlib.sha256(source.read_bytes()).hexdigest()
        (root/"translation-partial.json").write_text(json.dumps({
            "fingerprint":fingerprint,"pages":{"1":"old partial"}}),encoding="utf-8")
        (root/"translation-model-response.json").write_text(json.dumps({
            "fingerprint":fingerprint,"pages":None,"response":"complete saved response"}),encoding="utf-8")
        job={"dir":root,"file":source,"pages":(1,[])}
        def render(raw,source,destination,count,**kwargs):
            assert raw=="complete saved response"
            destination.write_bytes(b"locally rendered")
        with patch("bilingual_chromium.render_bilingual_translation",side_effect=render):
            assert list(ns["perform_translation"](job,"pdf"))==[1]
        assert job["reused_translation_reply"]
        assert (root/"translation-html.pdf").read_bytes()==b"locally rendered"
        assert not (root/"translation-partial.json").exists()
    print("COMPLETE_CACHED_REPLY_BEFORE_REPAIR_PASS")


if __name__=="__main__":
    run_checks()
