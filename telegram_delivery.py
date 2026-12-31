"""Persist and resend completed PDFs without invoking translation."""
import json
from pathlib import Path
import time

FILES={"translation.pdf":"translation-html.pdf","converted.pdf":"prepared.pdf"}


def _write(directory,record):
    target=Path(directory)/"telegram-delivery.json"
    temp=target.with_suffix(".tmp")
    temp.write_text(json.dumps(record),encoding="utf-8")
    temp.replace(target)


def prepare(directory,filename,review=False):
    if filename not in FILES or not (Path(directory)/FILES[filename]).is_file():
        raise FileNotFoundError("completed PDF unavailable")
    _write(directory,{"filename":filename,"review":bool(review),"status":"pending","attempts":0})


def pending(directory,legacy=False,mode=None):
    directory=Path(directory)
    manifest=directory/"telegram-delivery.json"
    if manifest.is_file():
        record=json.loads(manifest.read_text(encoding="utf-8"))
        if (record.get("status")!="pending" or record.get("filename") not in FILES or
                not (directory/FILES[record["filename"]]).is_file()):
            return None
        return record
    if legacy:
        failure=directory/"last-job-failure.json"
        if not failure.is_file() or json.loads(failure.read_text(encoding="utf-8")).get("phase")!="telegram_delivery":
            return None
        candidates=[(name,directory/path) for name,path in FILES.items() if (directory/path).is_file()]
        if candidates:
            name,_=max(candidates,key=lambda item:item[1].stat().st_mtime_ns)
            prepare(directory,name,review=name=="converted.pdf" and mode=="translate")
            return pending(directory)
    return None


async def send_saved(bot,chat,directory,caption,markup):
    directory=Path(directory)
    record=pending(directory)
    if not record:
        raise FileNotFoundError("pending PDF unavailable")
    filename=record["filename"]
    record["attempts"]=int(record.get("attempts",0))+1
    _write(directory,record)
    with (directory/FILES[filename]).open("rb") as document:
        message=await bot.send_document(chat,document,filename=filename,caption=caption,reply_markup=markup,
            read_timeout=180,write_timeout=180,connect_timeout=30,pool_timeout=30)
    record.update(status="confirmed",message_id=getattr(message,"message_id",None),confirmed_at=int(time.time()))
    try:
        _write(directory,record)
    except OSError:
        # Telegram has already confirmed delivery. Never resend automatically.
        pass
    return message
