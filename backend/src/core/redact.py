"""Take secrets and personal data out of text that is logged, audited, shown in "copy
details" or sent to a side model (memory, skills).

    redact(text)        the text with keys, tokens, emails and long numbers replaced
    redact_args(args)   tool arguments for the audit: typed text kept only as its length
"""

import re

SECRETS: list[tuple[re.Pattern[str], str]] = [
    # a private key, whole (or cut off): first, before its lines look like anything else
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
            re.DOTALL,
        ),
        "[chave privada]",
    ),
    # a password inside an address: postgres://u:pass@h, redis://:pass@h, https://u:pass@h
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s:/@]*:)[^\s@/]+@"), r"\1[...]@"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[chave]"),  # AWS access key ids
    (re.compile(r"\b(?:github_pat_|glpat-)[\w-]{16,}"), "[chave]"),  # GitHub, GitLab tokens
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}"), "[jwt]"),
    (re.compile(r"(?i)\bbearer\s+[\w.~+/=-]{8,}"), "Bearer [token]"),
    (re.compile(r"\b(?:sk|pk|rk|AIza|ghp|gho|xox[abpr])[-_]?[\w-]{16,}"), "[chave]"),
    (re.compile(r"(?i)([?&](?:token|key|api_key|access_token|signature|sig)=)[^&\s]+"), r"\1[...]"),
    (
        re.compile(
            r'(?i)("?[\w-]*(?:password|passwd|secret|api_key|apikey|token|authorization|private_key|access_key)[\w-]*"?\s*[:=]\s*)"?[^",\s}&]+"?'
        ),
        r"\1[...]",
    ),
]
PERSONAL: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    # 8+ digits, maybe split by spaces, dots or dashes: accounts, cards, IBAN, NIF, phones
    (re.compile(r"\b(?:AO\d{2}[\s.-]?)?\d(?:[\s.-]?\d){7,}\b"), "[número]"),
]
_PATTERNS = SECRETS + PERSONAL  # secrets first: a key may hold what looks like a number

# tool arguments whose value is typed or file text: the audit keeps only how long it was
TEXT_ARGS = {"text", "content", "body", "steps", "fact", "message", "password", "value"}


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_args(args: dict) -> dict:
    out: dict = {}
    for key, value in args.items():
        if isinstance(value, str) and key.lower() in TEXT_ARGS:
            out[key] = f"[{len(value)} caracteres]"
        elif isinstance(value, str):
            out[key] = redact(value)
        elif isinstance(value, dict):
            out[key] = redact_args(value)
        else:
            out[key] = value
    return out
