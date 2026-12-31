"""Bounded, content-free hints for rejected Gemini requests."""
import re


def _chain(error):
    seen = set()
    pending = [error]
    for _ in range(12):
        if not pending:
            break
        item = pending.pop()
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        yield item
        pending.extend((item.__context__, item.__cause__))


def classify_rejection(error):
    """Return a fixed hint, never provider text or document contents."""
    fields = []
    messages = []

    def inspect(value, depth=0):
        if depth > 5:
            return
        if isinstance(value, dict):
            for key in ("field", "fieldName"):
                if isinstance(value.get(key), str):
                    fields.append(value[key][:512])
            for key in ("message", "description", "reason"):
                if isinstance(value.get(key), str):
                    messages.append(value[key][:4096])
            for key in ("error", "details", "errors", "fieldViolations", "field_violations"):
                if key in value:
                    inspect(value[key], depth + 1)
        elif isinstance(value, (list, tuple)):
            for part in value[:32]:
                inspect(part, depth + 1)

    for item in _chain(error):
        inspect(getattr(item, "details", None))
        try:
            messages.append(str(item)[:4096])
        except Exception:
            pass

    def normalized(text):
        return re.sub(r"[^a-z0-9]", "", text.lower())

    field_text = " ".join(normalized(s) for s in fields)
    message_text = " ".join(normalized(s) for s in messages)
    groups = (
        ("SCHEMA_REJECTED", ("responseschema", "responseformat", "jsonschema", "schema", "grammar", "additionalproperties")),
        ("GENERATION_CONFIG_REJECTED", ("thinkinglevel", "thinkingconfig", "maxoutputtokens", "generationconfig")),
        ("DOCUMENT_REJECTED", ("invalidpdf", "corruptpdf", "malformedpdf", "invaliddocument", "documentparse", "applicationpdf", "unsupportedpdf")),
        ("PAYLOAD_TOO_LARGE", ("payloadtoolarge", "requesttoolarge", "exceedsthemaximumrequest", "requestsizelimit")),
        ("API_OPTION_REJECTED", ("background", "apiversion", "unsupportedparameter", "unknownparameter", "unknownfield")),
    )
    # Structured field paths take priority over free-form messages.
    for text in (field_text, message_text):
        for code, terms in groups:
            if any(term in text for term in terms):
                return code
    return "INVALID_REQUEST"


def request_summary(*, size, pages, schema, generation, background):
    """Keep only non-content request metadata for the current job."""
    return {
        "pdf_bytes": int(size),
        "pages": int(pages),
        "schema": bool(schema),
        "generation_config": bool(generation),
        "background": bool(background),
    }
