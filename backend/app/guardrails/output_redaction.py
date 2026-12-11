"""
=====================================================================
SECTION: GUARDRAILS - OUTPUT (data-loss prevention)
=====================================================================
Exceptions from LLM clients and Google libraries sometimes echo the
credential they were given. Every message that leaves the service passes
through redact() so a key can never reach the UI, a log or a report.
"""
import re

_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"lsv2_[0-9A-Za-z_]{20,}"), "[REDACTED_LANGSMITH_KEY]"),
    (re.compile(r"sk-[0-9A-Za-z_\-]{20,}"), "[REDACTED_OPENAI_KEY]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
     "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"postgres(?:ql)?(?:\+\w+)?://[^:\s]+:[^@\s]+@"), "postgresql://[REDACTED]@"),
]


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_all(messages: list[str]) -> list[str]:
    return [redact(m) for m in messages]
