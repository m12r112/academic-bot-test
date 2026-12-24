"""Stable source snapshot for owner-only resumable OCR requests."""
import hashlib
import json
import pymupdf as pdf

def snapshot(job, original, missing):
    folder=job["dir"]
    path=folder/"background-ocr-input.pdf"
    manifest=folder/"background-ocr-pages.json"
    checkpoint=folder/"background-ocr.json"
    fingerprint=hashlib.sha256(job["file"].read_bytes()).hexdigest()
    if manifest.exists():
        state=json.loads(manifest.read_text(encoding="ascii"))
        indices=state["indices"]
        data=path.read_bytes()
        if state["source"]!=fingerprint or state["payload"]!=hashlib.sha256(data).hexdigest():
            raise ValueError("OCR trial source changed")
        if not set(missing).issubset(indices):
            raise ValueError("OCR trial pages changed")
        return data,indices
    if checkpoint.exists():
        raise ValueError("OCR trial snapshot missing")
    indices=list(missing)
    with pdf.open() as subset:
        for i in indices:
            subset.insert_pdf(original,from_page=i,to_page=i)
        data=subset.tobytes()
    state={"source":fingerprint,"payload":hashlib.sha256(data).hexdigest(),"indices":indices}
    tmp=path.with_suffix(".part"); tmp.write_bytes(data); tmp.replace(path)
    tmp=manifest.with_suffix(".part"); tmp.write_text(json.dumps(state),encoding="ascii");tmp.replace(manifest)
    return data,indices

