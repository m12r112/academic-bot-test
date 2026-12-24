"""Prepare local, macro-free Office files for the existing PDF workflow."""
import os
import shutil
import tempfile
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile, BadZipFile

SUFFIXES = {".pdf", ".docx", ".pptx", ".xlsx"}
SIZE_CAP = 20_000_000
MARKERS = {".docx": "word/document.xml", ".pptx": "ppt/presentation.xml", ".xlsx": "xl/workbook.xml"}
SCRIPT = Path(__file__).resolve().with_name("office_export.ps1")


class UnsupportedOffice(ValueError):
    pass


def validate_ooxml(src):
    ext = src.suffix.lower()
    if ext not in MARKERS:
        raise UnsupportedOffice("Unsupported Office format")
    try:
        with ZipFile(src) as z:
            entries = z.infolist()
            if len(entries) > 4000 or sum(e.file_size for e in entries) > 150_000_000:
                raise UnsupportedOffice("Office archive exceeds safe limits")
            names = {e.filename.lower() for e in entries}
            if MARKERS[ext] not in names or "[content_types].xml" not in names:
                raise UnsupportedOffice("The contents do not match the Office extension")
            for e in entries:
                name = e.filename.lower()
                if any(h in name for h in ("vbaproject", "vbasignature", "/activex/", "/externallinks/", "/embeddings/", "/querytables/", "connections.xml", "macrosheet", "/customui/")):
                    raise UnsupportedOffice("Active or linked content is not allowed")
                if name.endswith(".rels"):
                    for tag in re.findall(rb"<(?:[A-Za-z0-9_-]+:)?Relationship\b[^>]*>", z.read(e), re.I):
                        if re.search(rb'''TargetMode\s*=\s*["']External["']''', tag, re.I) and not re.search(rb'''Type\s*=\s*["'][^"']*/hyperlink["']''', tag, re.I):
                            raise UnsupportedOffice("External Office content is not allowed")
                if name.startswith("word/") and name.endswith(".xml"):
                    raw = z.read(e)
                    if re.search(rb"\b(?:DDE|DDEAUTO|INCLUDETEXT|INCLUDEPICTURE|LINK)\b", re.sub(rb"</?[^>]+>", b"", raw), re.I):
                        # Only apply the check to field instructions, not to ordinary words in the document.
                        code = b" ".join(re.findall(rb"<w:instrText\b[^>]*>(.*?)</w:instrText>", raw, re.S))
                        if re.search(rb"\b(?:DDE|DDEAUTO|INCLUDETEXT|INCLUDEPICTURE|LINK)\b", code, re.I) or re.search(rb'''w:instr\s*=\s*["'][^"']*\b(?:DDE|DDEAUTO|INCLUDETEXT|INCLUDEPICTURE|LINK)\b''', raw, re.I):
                            raise UnsupportedOffice("Active Word fields are not allowed")
    except (BadZipFile, RuntimeError) as e:
        raise UnsupportedOffice("The Office file is invalid or encrypted") from e


def export_pdf(source, dest):
    if source.suffix.lower() not in MARKERS:
        raise UnsupportedOffice("Unsupported Office format")
    validate_ooxml(source)
    if os.name != "nt":
        exe = shutil.which("libreoffice") or shutil.which("soffice")
        if not exe:
            raise UnsupportedOffice("LibreOffice not installed")
        with tempfile.TemporaryDirectory(prefix="academic-office-") as tmp:
            d = Path(tmp)
            done = subprocess.run([exe, "-env:UserInstallation=" + (d / "profile").as_uri(),
                                 "--headless", "--norestore", "--convert-to", "pdf", "--outdir", str(d), str(source.resolve())],
                                 cwd=d, capture_output=True, timeout=90)
            result = d / (source.stem + ".pdf")
            if done.returncode or not result.is_file() or not result.stat().st_size:
                raise UnsupportedOffice("Office could not export the document")
            shutil.copyfile(result, dest)
        return dest
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    done = subprocess.run([str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(SCRIPT),
                         "-Source", str(source), "-Destination", str(dest)],
                        cwd=dest.parent, capture_output=True, timeout=90,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode or not dest.is_file() or dest.stat().st_size == 0:
        if b"OFFICE_BUSY" in done.stdout:
            raise UnsupportedOffice("Office is open; close that app and try again")
        raise UnsupportedOffice("Office could not export the document")
    return dest
