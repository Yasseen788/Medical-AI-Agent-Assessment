import re

_PATTERNS = (
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    re.compile(r"(?<!\d)(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\d)"),
    re.compile(r"\b\d{3}[ -]\d{3}[ -]\d{3}\b"),
    re.compile(r"\b[A-Z]\d[A-Z][ ]?\d[A-Z]\d\b", re.I),
)

def contains_identifier(value):
    return any(pattern.search(value) for pattern in _PATTERNS)
