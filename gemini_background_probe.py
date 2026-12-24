"""Owner-only synthetic one-submission experiment; normal documents never use it."""

import json
import time

from gemini_service import error_code, transport_failure


def background_probe(api, checkpoint, submit, *, pause=time.sleep, max_polls=8,
                     minimum_reads=3):
    try:
        with checkpoint.open("x", encoding="ascii") as out:
            out.write("{}")
    except FileExistsError:
        job = json.loads(checkpoint.read_text(encoding="ascii"))
        interaction_id = job.get("id")
        if not interaction_id:
            return "submission_unknown", 0, 0
        submissions = 0
    else:
        try:
            first = submit()
        except Exception as error:
            if transport_failure(error) == "not_sent":
                checkpoint.unlink()
            raise
        interaction_id = getattr(first, "id", None)
        if not interaction_id:
            return "submission_unknown", 1, 0
        tmp = checkpoint.with_suffix(".part")
        tmp.write_text(json.dumps({"id": interaction_id}), encoding="ascii")
        tmp.replace(checkpoint)
        submissions = 1

    reads = 0
    status = "pending"
    for _ in range(max_polls):
        if reads:
            pause(8)
        reads += 1
        try:
            result = api.get(id=interaction_id, api_version="v1beta", timeout=20)
        except Exception as error:
            code=error_code(error)
            if code in (400,401,403,404,429):
                return f"status_http_{code}", submissions, reads
            if code in (500,502,503,504):
                return f"status_http_{code}", submissions, reads
            if transport_failure(error) is None:
                raise
            status="status_connection_interrupted"
            continue
        status = getattr(result, "status", None)
        if status == "completed":
            if reads >= minimum_reads:
                status = "completed" if (getattr(result, "output_text", "") or "").strip() else "empty"
                break
        elif status in ("failed","cancelled","requires_action","incomplete"):
            break
    return status or "pending", submissions, reads
