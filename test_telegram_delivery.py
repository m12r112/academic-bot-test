"""Offline tests for PDF delivery retries without calling a translation service."""
import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from telegram_delivery import prepare, pending, send_saved


class FakeBot:
    def __init__(self):
        self.calls=0

    async def send_document(self,chat,document,**kwargs):
        self.calls+=1
        assert chat==42 and document.read()==b"completed PDF"
        assert kwargs["write_timeout"]==180 and kwargs["read_timeout"]==180
        if self.calls==1:
            raise TimeoutError("simulated missing acknowledgement")
        return SimpleNamespace(message_id=123)


def run_checks():
    with tempfile.TemporaryDirectory() as tmp:
        directory=Path(tmp)
        (directory/"translation-html.pdf").write_bytes(b"completed PDF")
        prepare(directory,"translation.pdf")
        bot=FakeBot()
        try:
            asyncio.run(send_saved(bot,42,directory,"usage",None))
        except TimeoutError:
            pass
        else:
            raise AssertionError("expected simulated timeout")
        assert pending(directory)["attempts"]==1
        message=asyncio.run(send_saved(bot,42,directory,"usage",None))
        assert message.message_id==123 and pending(directory) is None
        saved=json.loads((directory/"telegram-delivery.json").read_text())
        assert saved["status"]=="confirmed" and saved["attempts"]==2
    with tempfile.TemporaryDirectory() as tmp:
        directory=Path(tmp)
        (directory/"prepared.pdf").write_bytes(b"completed PDF")
        (directory/"last-job-failure.json").write_text('{"phase":"telegram_delivery"}')
        assert pending(directory,legacy=True,mode="translate")["review"]
    print("TELEGRAM_SAVED_PDF_DELIVERY_RETRY_PASS")


if __name__=="__main__":
    run_checks()
