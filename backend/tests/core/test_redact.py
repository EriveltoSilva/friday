"""One case per pattern of core/redact.py: what must go, and what must stay."""

import pytest

from src.core.redact import redact, redact_args

PEM = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"


@pytest.mark.parametrize(
    ("text", "gone", "left"),
    [
        (f"a chave: {PEM} fim", "MIIEow", "[chave privada]"),
        ("cortada: -----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaA", "b3Blbn", "[chave privada]"),
        ("postgresql://jarvis:s3gr3do@db:5432/jarvis", "s3gr3do", "postgresql://jarvis:[...]@db"),
        ("redis://:p4ss@cache:6379/0", "p4ss", "redis://:[...]@cache"),
        ("https://ana:XyZ123@intranet.bai.ao/x", "XyZ123", "https://ana:[...]@intranet"),
        ("AWS AKIAIOSFODNN7EXAMPLE na config", "AKIAIOSFODNN7EXAMPLE", "[chave]"),
        (
            "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG",
            "wJalrXUtnFEMI",
            "aws_secret_access_key = [...]",
        ),
        ("github_pat_11ABCDEFG0123456789abcdef", "11ABCDEFG", "[chave]"),
        ("glpat-abcdefghij0123456789", "abcdefghij", "[chave]"),
        ("sk-ant-api03-abcdefghijklmnopqrstuv", "abcdefghijkl", "[chave]"),
        ("ghp_abcdefghijklmnopqrstuvwxyz0123", "abcdefghijkl", "[chave]"),
        ("xoxb-1234567890-abcdefghijklmnop", "abcdefghijkl", "[chave]"),
        ("AIzaSyA-abcdefghijklmnopqrstuvwxyz", "SyA-abcdef", "[chave]"),
        ("Authorization: Bearer abc.def.ghi123", "abc.def", "[token]"),
        ('{"password": "hunter22"}', "hunter22", '"password": [...]'),
        ("DB_PRIVATE_KEY=abcdef123", "abcdef123", "DB_PRIVATE_KEY=[...]"),
        ("https://x.ao/cb?code=1&token=abc123", "abc123", "token=[...]"),
        ("eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4", "SflKxw", "[jwt]"),
        ("escreve a ana.silva@bancobai.ao", "ana.silva", "[email]"),
        ("IBAN AO06 0040 0000 1234 5678 1012 3", "1234", "[número]"),
    ],
)
def test_secrets_go(text, gone, left):
    out = redact(text)
    assert gone not in out and left in out, out


def test_ordinary_text_stays():
    for text in [
        "a reunião é às 10:30 em https://teams.microsoft.com/l/x",
        "o pedido 12345 está pronto",
        "ver http://exemplo.ao/a:b",
        "skills e tokens são palavras normais",
    ]:
        assert redact(text) == text


def test_args_keep_only_the_length_of_typed_text():
    out = redact_args(
        {"content": "texto longo", "url": "postgres://u:pw@h/d", "n": 3, "x": {"text": "ab"}}
    )
    assert out == {
        "content": "[11 caracteres]",
        "url": "postgres://u:[...]@h/d",
        "n": 3,
        "x": {"text": "[2 caracteres]"},
    }
