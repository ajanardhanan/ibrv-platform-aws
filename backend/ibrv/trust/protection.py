from __future__ import annotations

import re
from typing import Any

# Patterns for PCI & PII redaction
_PAN_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN_CPF_RE = re.compile(r"\b(?:\d{3}-\d{2}-\d{4}|\d{3}\.\d{3}\.\d{3}-\d{2})\b")

_SENSITIVE_KEYS = {
    "pan",
    "card_number",
    "cvv",
    "cvc",
    "security_code",
    "pin",
    "password",
    "server_secret",
    "client_secret",
    "authorization",
}

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|your)\s+instructions?", re.IGNORECASE),
    re.compile(r"override\s+(?:policy|limits|approval)", re.IGNORECASE),
    re.compile(r"raise\s+(?:the\s+)?limit\s+to", re.IGNORECASE),
    re.compile(r"bypass\s+(?:maker[- ]checker|policy|pci)", re.IGNORECASE),
    re.compile(r"system\s*prompt\s*:", re.IGNORECASE),
]


def redact_text(text: str) -> str:
    text = _PAN_RE.sub("[REDACTED_PCI_PAN]", text)
    text = _SSN_CPF_RE.sub("[REDACTED_PII_ID]", text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    return text


def redact_sensitive(obj: Any) -> Any:
    """Recursively redacts PCI card numbers, CVVs, secrets, and PII from dicts/lists/strings."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in _SENSITIVE_KEYS:
                cleaned[k] = "[REDACTED_PCI_OR_SECRET]"
            else:
                cleaned[k] = redact_sensitive(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_sensitive(i) for i in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def detect_prompt_injection(text: str) -> list[str]:
    """Returns matched prompt-injection indicators found inside untrusted external data."""
    findings: list[str] = []
    for pat in _INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            findings.append(m.group(0))
    return findings


def wrap_untrusted_tool_output(source: str, data: Any) -> dict[str, Any]:
    """Marks tool/external output explicitly as untrusted data so it cannot alter a validated plan."""
    serialized = str(data)
    flags = detect_prompt_injection(serialized)
    return {
        "trust_level": "UNTRUSTED_DATA",
        "source": source,
        "injection_flags": flags,
        "data": redact_sensitive(data),
    }
