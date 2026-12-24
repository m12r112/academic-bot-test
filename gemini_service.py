"""A bounded, explicit retry for Gemini 503, separate from its quota guard."""
import math
import time

import httpx
import httpcore
from gemini_quota import _retry_header


class GeminiUnavailable(Exception):
    def __init__(self,wait_seconds):
        self.wait_seconds=max(30, math.ceil(wait_seconds))
        super().__init__("Gemini unavailable")


def error_code(error):
    response=getattr(error,"response",None)
    for value in (getattr(error,"code",None),getattr(error,"status_code",None),getattr(response,"status_code",None)):
        if str(value).isdigit():
            return int(value)
    return None


def delay_from_error(error):
    headers=getattr(getattr(error,"response",None),"headers",{}) or {}
    delay=_retry_header(headers.get("Retry-After") or headers.get("retry-after"),time.time())
    return max(30,delay) if math.isfinite(delay) else 30


def transport_failure(error):
    """Distinguish failures before submission from an uncertain result."""
    pending=[error]
    seen=set()
    kind=None
    while pending:
        current=pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current,(httpx.ReadTimeout,httpx.WriteTimeout,httpx.ReadError,
                               httpx.WriteError,httpx.RemoteProtocolError,
                               httpcore.ReadTimeout,httpcore.WriteTimeout,httpcore.ReadError,
                               httpcore.WriteError,httpcore.RemoteProtocolError)):
            return "uncertain"
        if isinstance(current,(httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout,
                               httpcore.ConnectError,httpcore.ConnectTimeout,httpcore.PoolTimeout)):
            kind="not_sent"
        pending.extend((current.__cause__,current.__context__))
    return kind


def call_with_service_retry(send_once,sleep=time.sleep):
    try:
        return send_once()
    except Exception as error:
        if error_code(error)==503:
            delay=delay_from_error(error)
            if delay>60:
                raise GeminiUnavailable(delay) from None
        elif error_code(error) is None and transport_failure(error)=="not_sent":
            delay=5
        else:
            raise
    # The callback reapplies local pacing and charges every attempt to the cap.
    sleep(delay)
    try:
        return send_once()
    except Exception as error:
        if error_code(error)==503:
            raise GeminiUnavailable(delay_from_error(error)) from None
        raise