import csv
from datetime import datetime, timezone
from pathlib import Path
import threading

FIELDS = ("utc", "job_id", "stage", "source_page", "source_pages", "model", "duration_seconds",
          "input_tokens", "output_tokens", "thought_tokens", "total_tokens",
          "avg_input_per_page", "avg_output_per_page", "avg_thought_per_page", "avg_total_per_page")
EXTRA_FIELDS = ("initial_input_tokens", "cached_tokens", "input_text_tokens", "input_image_tokens",
                "output_characters", "model_output_steps")
LEGACY_FIELDS = FIELDS
FIELDS += EXTRA_FIELDS

_WRITE_LOCK = threading.Lock()


def record_usage(path, job_id, stage, model, seconds, usage, pages, source_page=None, *, answer=None):
    if pages < 1:
        raise ValueError("invalid source page count")

    def value(key):
        return usage.get(key) if isinstance(usage, dict) else getattr(usage, key, None)

    nums = [value("total_" + k + "_tokens") for k in ("input", "output", "thought")]
    nums.append(value("total_tokens"))
    averaged = [round(x / pages, 2) if x is not None else None for x in nums]
    def field(obj,key):
        return obj.get(key) if isinstance(obj,dict) else getattr(obj,key,None)
    def number(n):
        return n if isinstance(n,int) and not isinstance(n,bool) and n>=0 else None
    modality=field(usage,"input_tokens_by_modality")
    def modality_total(name):
        if modality is None:
            return None
        selected=[number(field(row,"tokens")) for row in modality if field(row,"modality")==name]
        return sum(selected) if all(n is not None for n in selected) else None
    output=field(answer,"output_text")
    steps=field(answer,"steps")
    extras=[number(value("initial_input_tokens")),number(value("total_cached_tokens")),
            modality_total("text"),modality_total("image"),
            len(output) if isinstance(output,str) else None,
            sum(field(step,"type")=="model_output" for step in steps) if steps is not None else None]
    path = Path(path)
    with _WRITE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not path.exists() or path.stat().st_size == 0
        if not write_header:
            # Upgrade old session CSVs without inventing metadata for old rows.
            with path.open(newline="",encoding="utf-8") as file:
                reader=csv.reader(file)
                header=tuple(next(reader))
                if header==LEGACY_FIELDS:
                    old_rows=list(reader)
                elif header!=FIELDS:
                    raise ValueError("unrecognized token usage header")
            if header==LEGACY_FIELDS:
                temporary=path.with_suffix(".next")
                with temporary.open("w",newline="",encoding="utf-8") as file:
                    w=csv.writer(file)
                    w.writerow(FIELDS)
                    w.writerows(row+[""]*len(EXTRA_FIELDS) for row in old_rows)
                temporary.replace(path)
        with path.open("a", newline="", encoding="utf-8") as file:
            w = csv.writer(file)
            if write_header:
                w.writerow(FIELDS)
            # Values are missing (not zero) if the provider did not report them.
            w.writerow([datetime.now(timezone.utc).isoformat(), job_id, stage, source_page, pages,
                        model, round(seconds, 2), *nums, *averaged, *extras])
