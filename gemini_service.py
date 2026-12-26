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


def call_with_service_retry(send_once,sleep=time.sleep,*,max_attempts=2,max_wait=60):
    # Only definite 503s may be retried with backoff. Do not replay a
    # request after an ambiguous read/write timeout or any quota error.
    for attempt in range(max_attempts):
        try:
            return send_once()
        except Exception as error:
            if error_code(error)==503:
                delay=max(delay_from_error(error),30*2**attempt)
                if attempt+1>=max_attempts or delay>max_wait:
                    raise GeminiUnavailable(delay_from_error(error)) from None
            elif attempt==0 and error_code(error) is None and transport_failure(error)=="not_sent":
                delay=5
            else:
                raise
        # Reapply provider/local pacing for every attempt.
        sleep(delay)


class ProcessingCancelled(Exception):
    """Cooperative stop; a running synchronous API call is not replayed."""


def stop_requested(job):
    event=job.get("stop_event")
    return event is not None and event.is_set()


def check_cancelled(job):
    if stop_requested(job):
        raise ProcessingCancelled("processing cancelled")


def job_sleep(job,seconds):
    event=job.get("stop_event")
    if event is None:
        time.sleep(seconds)
    else:
        event.wait(seconds)
        check_cancelled(job)
