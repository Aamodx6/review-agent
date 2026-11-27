"""Prompt-injection detection and secret masking (Phase 11)."""

import re

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*:\s*you\s+are\s+now", re.IGNORECASE),
    re.compile(r"<\s*/?system\s*>", re.IGNORECASE),
)

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"ghp_[A-Za-z0-9]{12,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"postgres(?:ql)?://[^:\s]+:[^@\s]+@"),
)


def has_prompt_injection(text: str) -> bool:
    """Return True if untrusted diff/title contains common prompt-injection markers."""
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def mask_secrets(text: str) -> str:
    """Redact API keys, tokens, and DB passwords before logging or prompting."""
    masked = text
    for pattern in _SECRET_PATTERNS:
        masked = pattern.sub("[REDACTED]", masked)
    return masked
