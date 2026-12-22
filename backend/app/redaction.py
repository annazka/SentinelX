import re


REDACTED = "[REDACTED]"
BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
CREDENTIAL_FIELD = re.compile(
    r"(?i)(\b(?:password|passwd|authorization|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|token|secret|client[_-]?secret)\b[\"']?\s*[:=]\s*)"
    r"(\[REDACTED\]|\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;&}\]]+)"
)
KNOWN_TOKEN = re.compile(r"\b(?:sb_secret_|sx_|sk-)[A-Za-z0-9_-]+")
JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
URL_PASSWORD = re.compile(r"(://[^:/\s]+:)[^@/\s]+(@)")


def redact_log_text(value: str) -> str:
    """Mask common credential patterns as a second layer of log redaction."""
    value = BEARER_TOKEN.sub(f"Bearer {REDACTED}", value)
    value = CREDENTIAL_FIELD.sub(_mask_credential, value)
    value = KNOWN_TOKEN.sub(REDACTED, value)
    value = JWT.sub(REDACTED, value)
    return URL_PASSWORD.sub(lambda match: f"{match.group(1)}{REDACTED}{match.group(2)}", value)


def _mask_credential(match: re.Match[str]) -> str:
    value = match.group(2)
    if value[0] in ('"', "'"):
        return f"{match.group(1)}{value[0]}{REDACTED}{value[0]}"
    return f"{match.group(1)}{REDACTED}"
