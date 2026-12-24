"""Bounded owner-only test with safe public CI output."""
import json, os, subprocess, sys, time, signal
from pathlib import Path
required=("TELEGRAM_BOT_TOKEN","GEMINI_API_KEY","GEMINI_TRANSLATION_MODEL","GEMINI_OCR_MODEL","OWNER_TELEGRAM_ID")
if any(not os.getenv(x,"").strip() for x in required) or not os.getenv("OWNER_TELEGRAM_ID","").isdigit():
    raise SystemExit("CONFIGURATION_REQUIRED: fill all five required secrets; owner ID must be digits.")
proc=subprocess.Popen([sys.executable,"-u","bot.py"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
ready=Path("data/bot-ready.json")
deadline=time.monotonic()+115*60
reported=False
def stop(*_):
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        try: proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
    raise SystemExit(0)
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
while time.monotonic()<deadline:
    code=proc.poll()
    if code is not None:
        print("BOT_EXITED",flush=True)
        sys.exit(code)
    if not reported and ready.is_file():
        try: reported=json.loads(ready.read_text()).get("pid")==proc.pid
        except (OSError, ValueError): pass
        if reported: print("TELEGRAM_READY",flush=True)
    if not reported and time.monotonic()>deadline-113*60:
        print("STARTUP_NOT_CONFIRMED",flush=True)
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill();proc.wait()
        sys.exit(1)
    time.sleep(2)
stop()
