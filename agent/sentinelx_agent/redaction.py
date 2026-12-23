from __future__ import annotations

import re


REDACTED = "[REDACTED]"
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_FIELD = re.compile(
    r"(?i)(\b(?:password|passwd|authorization|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|token|secret|client[_-]?secret)\b[\"']?\s*[:=]\s*)"
    r'(\[REDACTED\]|"[^"\r\n]*"|\'[^\'\r\n]*\'|[^\s,;&}\]]+)'
)
_TOKEN = re.compile(r"\b(?:sb_secret_|sx_|sk-)[A-Za-z0-9_-]+")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_URL_PASSWORD = re.compile(r"(://[^:/\s]+:)[^@/\s]+(@)")


def redact(value: str) -> str:
    value = _BEARER.sub(f"Bearer {REDACTED}", value)
    value = _FIELD.sub(_mask_field, value)
    value = _TOKEN.sub(REDACTED, value)
    value = _JWT.sub(REDACTED, value)
    return _URL_PASSWORD.sub(lambda match: f"{match.group(1)}{REDACTED}{match.group(2)}", value)


def _mask_field(match: re.Match[str]) -> str:
    value = match.group(2)
    if value.startswith(('"', "'")):
        return f"{match.group(1)}{value[0]}{REDACTED}{value[0]}"
    return f"{match.group(1)}{REDACTED}"

