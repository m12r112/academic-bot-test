"""Persistent, conservative Gemini request limits; no credentials or HTTP calls."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
from pathlib import Path
import re
import sqlite3
import time

WINDOW = 86400


class QuotaWait(Exception):
    def __init__(self, reason, seconds):
        self.reason, self.seconds = reason, max(1, math.ceil(seconds))
        super().__init__(reason)


def limits_file(path):
    data=json.loads(Path(path).read_text(encoding="utf-8-sig"))
    gap=data["minimum_seconds_between_requests"]
    cap=data["max_attempts_in_24_hours"]
    if type(gap) is not int or not 1<=gap<=600 or (cap is not None and (type(cap) is not int or not 1<=cap<=500)):
        raise ValueError("Invalid gemini_limits.json")
    return gap,None if data.get("disable_local_daily_cap") is True else cap


def _connection(path):
    con=sqlite3.connect(path,timeout=10)
    con.execute("CREATE TABLE IF NOT EXISTS gemini_attempts(started REAL NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS gemini_pause(id INTEGER PRIMARY KEY CHECK (id=1), until REAL NOT NULL, reason TEXT NOT NULL)")
    return con


def reserve(path, gap, cap, clock=time.time, sleep=time.sleep):
    """Count attempted HTTP calls, even when Google declines one."""
    con=_connection(path)
    try:
        while True:
            now=clock()
            with con:
                con.execute("BEGIN IMMEDIATE")
                paused=con.execute("SELECT until, reason FROM gemini_pause WHERE id=1").fetchone()
                if paused and paused[0]>now:
                    raise QuotaWait(paused[1],paused[0]-now)
                con.execute("DELETE FROM gemini_attempts WHERE started<=?",(now-WINDOW,))
                n,latest=con.execute("SELECT COUNT(*), MAX(started) FROM gemini_attempts").fetchone()
                if cap is not None and n>=cap:
                    first=con.execute("SELECT started FROM gemini_attempts ORDER BY started DESC LIMIT 1 OFFSET ?",(cap-1,)).fetchone()[0]
                    raise QuotaWait("local_daily",first+WINDOW-now)
                wait=max(0,(latest+gap-now)) if latest is not None else 0
                if not wait:
                    con.execute("INSERT INTO gemini_attempts VALUES (?)",(now,))
                    return
            sleep(wait)
    finally:
        con.close()


def _retry_header(value, now):
    if not value:
        return 0
    try:
        return max(0,float(value))
    except ValueError:
        try:
            date=parsedate_to_datetime(value)
            if date.tzinfo is None:
                date=date.replace(tzinfo=timezone.utc)
            return max(0,date.timestamp()-now)
        except (ValueError,TypeError,OverflowError):
            return 0


def _response_objects(node):
    if isinstance(node,dict):
        yield node
        for val in node.values():
            yield from _response_objects(val)
    elif isinstance(node,(list,tuple)):
        for val in node:
            yield from _response_objects(val)


def register_429(path, error, clock=time.time):
    """Fail closed on 429 without any automatic replay."""
    now=clock()
    resp=getattr(error,"response",None)
    headers=getattr(resp,"headers",{}) or {}
    retry=_retry_header(headers.get("Retry-After") or headers.get("retry-after"),now)
    code=getattr(error,"code",None) or getattr(error,"status_code",None) or getattr(resp,"status_code",None)
    if str(code)!="429":
        return None
    detail=getattr(error,"response_json",None) or getattr(error,"details",None)
    if not detail and callable(getattr(resp,"json",None)):
        try:
            detail=resp.json()
        except ValueError:
            detail=None
    daily=False
    for obj in _response_objects(detail):
        hint=" ".join(str(obj.get(k,"")) for k in ("quotaId","quotaMetric","quotaUnit","description","message","quota_id"))
        if re.search(r"per[\s_/-]*day|/d(?:/|\b)|daily|\bRPD\b",hint,re.I):
            daily=True
        secs=obj.get("retryDelay",obj.get("retry_delay"))
        if isinstance(secs,str) and re.fullmatch(r"\d+(?:\.\d+)?s",secs):
            retry=max(retry,float(secs[:-1]))
    if not math.isfinite(retry):
        retry=0
    reason="google_daily" if daily else "google_busy"
    # Do not invent a cooldown: only store the delay Google actually returned.
    if not retry:
        return QuotaWait(reason,1)
    seconds=retry
    con=_connection(path)
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("INSERT INTO gemini_pause VALUES (1,?,?) ON CONFLICT(id) DO UPDATE SET until=excluded.until, reason=excluded.reason WHERE excluded.until>gemini_pause.until",
                        (now+seconds,reason))
            stop,reason=con.execute("SELECT until, reason FROM gemini_pause WHERE id=1").fetchone()
    finally:
        con.close()
    return QuotaWait(reason,stop-now)