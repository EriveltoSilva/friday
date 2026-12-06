"""What the user reads when something fails, and what never leaves the server."""

import httpx
import pytest

from src.agents import errors
from src.core.redact import redact, redact_args


class Provider(Exception):
    def __init__(self, code=None, message=""):
        super().__init__(message)
        self.code = code
        self.message = message


@pytest.mark.parametrize(
    ("exc", "code", "kind"),
    [
        (Provider(402), "E12", "credit"),
        (Provider(400, "Insufficient Balance"), "E12", "credit"),
        (Provider(429), "E11", "limit"),
        (Provider(None, "RESOURCE_EXHAUSTED: quota"), "E11", "limit"),
        (Provider(401), "E10", "auth"),
        (Provider(400, "API key not valid"), "E10", "auth"),
        (Provider(400, "This model's maximum context length is 65536"), "E16", None),
        (Provider(400, "Response blocked by safety"), "E17", None),
        (Provider(404), "E15", "missing"),
        (Provider(503, "The model is overloaded"), "E13", "busy"),
        (Provider(502), "E14", "down"),
        (httpx.ConnectError("connection refused"), "E18", "down"),
        (TimeoutError("stalled: 120 s without events"), "E19", None),
        (ValueError("linha 1\nlinha 2"), "E20", None),
    ],
)
def test_explain(exc, code, kind):
    got = errors.explain(exc)
    assert (got.code, got.kind) == (code, kind)


def test_causes_count_and_http_status():
    request = httpx.Request("POST", "https://api.deepseek.com")
    response = httpx.Response(429, request=request)
    status = httpx.HTTPStatusError("x", request=request, response=response)
    assert errors.explain(status).code == "E11"
    try:
        try:
            raise Provider(503)
        except Provider as inner:
            raise RuntimeError("wrapper") from inner
    except RuntimeError as outer:
        assert errors.explain(outer).code == "E13"
    assert errors.explain(ValueError(), area="voice").code == "E99"


def test_every_line_is_short():
    lines = [line for *_, line in errors.RULES]
    lines += [e.line for e in errors.FALLBACK.values()]
    lines += [errors.STEPS.line, errors.TOKENS.line, errors.TIME.line, errors.CANCELLED.line]
    assert all(len(line) <= errors.LINE_MAX for line in lines), [
        line for line in lines if len(line) > errors.LINE_MAX
    ]
    assert errors.event(errors.STEPS) == {
        "type": "error",
        "detail": errors.STEPS.line,
        "code": "E30",
    }


def test_redact():
    text = (
        "Bearer abcdefghijklmnop key=AIzaSyA1234567890abcdefghijk "
        "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop "
        "https://x.ao/cb?token=segredo&page=2 email ana.silva@bancobai.ao "
        'conta 0040 1234 5678 9 IBAN AO06 0040 0000 1234 5678 1012 3 {"password": "abc123"}'
    )
    clean = redact(text)
    for leaked in ["abcdefghijklmnop", "AIzaSy", "segredo", "ana.silva", "5678", "abc123"]:
        assert leaked not in clean, leaked
    assert "page=2" in clean and "Bearer [token]" in clean
    assert redact("Reunião às 10h30 de 2026") == "Reunião às 10h30 de 2026"


def test_redact_args():
    args = {"text": "olá mundo", "query": "conta 004012345678", "n": 3, "inner": {"fact": "x"}}
    assert redact_args(args) == {
        "text": "[9 caracteres]",
        "query": "conta [número]",
        "n": 3,
        "inner": {"fact": "[1 caracteres]"},
    }
