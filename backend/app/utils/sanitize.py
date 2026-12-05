import re

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def sanitize_untrusted(value: object, limit: int = 500) -> str:
    """Make a database or device string safe to embed in an LLM prompt.

    The text is still untrusted. Callers must wrap it so the model is told
    not to follow instructions that appear inside it.
    """
    text = _CONTROL.sub("", str(value))
    text = text.replace("```", "'")
    text = text.replace("<", "(").replace(">", ")")
    return text[:limit]
