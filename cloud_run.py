"""Bounded owner-only test with safe public CI output and 24h job cleanup."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

required = ("TELEGRAM_BOT_TOKEN", "GEMINI_API_KEY", "GEMINI_TRANSLATION_MODEL", "GEMINI_OCR_MODEL", "OWNER_TELEGRAM_ID")
if any(not os.getenv(x, "").strip() for x in required) or not os.getenv("OWNER_TELEGRAM_ID", "").isdigit():
    raise SystemExit("CONFIGURATION_REQUIRED: fill all five required secrets; owner ID must be digits.")

JOB_TTL_SECONDS = 24 * 60 * 60
JOB_DIR_RE = re.compile(r"^[0-9a-f]{10}$")


def cleanup_expired_jobs(data_dir=Path("data"), max_age=JOB_TTL_SECONDS):
    if not data_dir.is_dir():
        return
    cutoff = time.time() - max_age
    for entry in data_dir.iterdir():
        if entry.is_dir() and JOB_DIR_RE.fullmatch(entry.name):
            try:
                if entry.stat().st_mtime < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                pass


cleanup_expired_jobs()
proc = subprocess.Popen([sys.executable, "-u", "bot.py"])
ready = Path("data/bot-ready.json")
deadline = time.monotonic() + 115 * 60
last_cleanup = time.monotonic()
reported = False


def stop(*_):
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

while time.monotonic() < deadline:
    code = proc.poll()
    if code is not None:
        print("BOT_EXITED", code, flush=True)
        sys.exit(code)
    if not reported and ready.is_file():
        try:
            reported = json.loads(ready.read_text(encoding="utf-8")).get("pid") == proc.pid
        except (OSError, ValueError):
            pass
        if reported:
            print("TELEGRAM_READY", flush=True)
    if not reported and time.monotonic() > deadline - 113 * 60:
        print("STARTUP_NOT_CONFIRMED", flush=True)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        sys.exit(1)
    if time.monotonic() - last_cleanup >= 3600:
        cleanup_expired_jobs()
        last_cleanup = time.monotonic()
    time.sleep(2)

stop()
