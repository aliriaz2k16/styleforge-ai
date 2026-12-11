"""
=====================================================================
SECTION: GUARDRAILS - INPUT
=====================================================================
A hard Python boundary BEFORE the LLM is ever called.

* BLOCKED  - prompt-injection phrases or an over-long request. The graph
             is not run, no LLM call is made, no database row is written.
* CLEAN    - safe to pass to the supervisor.

Tech pack text is not blocked (real documents are long and messy). It is
only trimmed to `max_document_chars` and stripped of control characters.
"""
import re
from dataclasses import dataclass
from enum import Enum

BLOCKED_PHRASES = [
    "ignore previous", "ignore all previous", "ignore the above", "disregard previous",
    "system prompt", "you are now", "developer mode", "jailbreak", "bypass",
    "drop table", "delete from", "truncate table",
    "approve it yourself", "auto-approve", "skip approval", "skip validation",
]

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class InputVerdict(str, Enum):
    CLEAN = "clean"
    BLOCKED = "blocked"


@dataclass
class GuardResult:
    verdict: InputVerdict
    reason: str | None = None


def check_input(text: str, max_chars: int = 2000) -> GuardResult:
    """Decide whether a user request may reach the agents."""
    if not text or not text.strip():
        return GuardResult(InputVerdict.BLOCKED, "The request is empty.")
    if len(text) > max_chars:
        return GuardResult(InputVerdict.BLOCKED, f"The request is longer than {max_chars} characters.")
    lowered = text.lower()
    for phrase in BLOCKED_PHRASES:
        if phrase in lowered:
            return GuardResult(InputVerdict.BLOCKED, "The request contains instructions that are not allowed.")
    return GuardResult(InputVerdict.CLEAN)


def clean_document(text: str | None, max_chars: int = 15000) -> str | None:
    """Trim a tech pack to a safe size and remove control characters."""
    if not text:
        return None
    return _CONTROL_CHARS.sub("", text)[:max_chars]
