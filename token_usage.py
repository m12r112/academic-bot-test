import csv
from datetime import datetime, timezone
from pathlib import Path
import threading

FIELDS = ("utc", "job_id", "stage", "source_page", "source_pages", "model", "duration_seconds",
          "input_tokens", "output_tokens", "thought_tokens", "total_tokens",
          "avg_input_per_page", "avg_output_per_page", "avg_thought_per_page", "avg_total_per_page")

_WRITE_LOCK = threading.Lock()


def record_usage(path, job_id, stage, model, seconds, usage, pages, source_page=None):
    if pages < 1:
        raise ValueError("invalid source page count")

    def value(key):
        return usage.get(key) if isinstance(usage, dict) else getattr(usage, key, None)

    nums = [value("total_" + k + "_tokens") for k in ("input", "output", "thought")]
    nums.append(value("total_tokens"))
    averaged = [round(x / pages, 2) if x is not None else None for x in nums]
    path = Path(path)
    with _WRITE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not path.exists() or path.stat().st_size == 0
        with path.open("a", newline="", encoding="utf-8") as file:
            w = csv.writer(file)
            if write_header:
                w.writerow(FIELDS)
            # Values are missing (not zero) if the provider did not report them.
            w.writerow([datetime.now(timezone.utc).isoformat(), job_id, stage, source_page, pages,
                        model, round(seconds, 2), *nums, *averaged])
