"""Resume one Google interaction; never replay ambiguous submissions."""
import hashlib
import json
import time

from gemini_service import error_code, transport_failure


class BackgroundPending(Exception):
    pass


class BackgroundStopped(Exception):
    pass


def follow_translation(api, checkpoint, source, submit, *, pause=time.sleep, max_polls=8, check=lambda:None):
    check()
    fingerprint=hashlib.sha256(source).hexdigest()
    try:
        with checkpoint.open("x",encoding="ascii") as out:
            json.dump({"fingerprint":fingerprint},out)
    except FileExistsError:
        state=json.loads(checkpoint.read_text(encoding="ascii"))
        interaction_id=state.get("id")
        if state.get("fingerprint")!=fingerprint or not interaction_id:
            raise BackgroundStopped("submission uncertain or source changed")
    else:
        try:
            first=submit()
        except Exception as error:
            # A definite HTTP 400 means Google rejected the submission.
            # Keep the checkpoint for ambiguous transport failures.
            from gemini_service import error_code
            if error_code(error)==400 or transport_failure(error)=="not_sent":
                checkpoint.unlink()
            raise
        interaction_id=getattr(first,"id",None)
        if not interaction_id:
            raise BackgroundStopped("submitted without an interaction ID")
        tmp=checkpoint.with_suffix(".part")
        tmp.write_text(json.dumps({"fingerprint":fingerprint,"id":interaction_id}),encoding="ascii")
        tmp.replace(checkpoint)
        if getattr(first,"status",None)=="completed" and (getattr(first,"output_text","") or "").strip():
            return first
    for i in range(max_polls):
        if i:
            pause(15)
        check()
        try:
            current=api.get(id=interaction_id,api_version="v1beta",timeout=12)
        except Exception as error:
            code=error_code(error)
            if code==429 or code in (500,502,503,504):
                # Leave the confirmed ID for later and don't hammer a rate-limited endpoint.
                raise BackgroundPending("status temporarily unavailable") from error
            if transport_failure(error):
                continue
            raise BackgroundStopped("status unavailable") from error
        status=getattr(current,"status",None)
        if status=="completed":
            if (getattr(current,"output_text","") or "").strip():
                return current
            raise BackgroundStopped("completed without a result")
        if status not in ("in_progress","pending","queued"):
            raise BackgroundStopped("interaction is no longer running")
    raise BackgroundPending("still running or disconnected")
