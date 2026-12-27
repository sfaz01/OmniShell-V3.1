import pytest

from omnishell.redact import clip, redact


@pytest.mark.parametrize(
    "text,secret",
    [
        ("export OPENAI_API_KEY=sk-abcdefghijklmnopqrstuv", "sk-abc"),
        ("key gsk_abcdefghijklmnopqrstuv", "gsk_abc"),
        ("password: hunter22", "hunter22"),
        ('{"client_secret": "abcdef123"}', "abcdef123"),
        ("mysql --password hunter22", "hunter22"),
        ("postgres://sam:hunter22@db/x", "hunter22"),
        ("-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----", "MIIabc"),
        ("AKIAIOSFODNN7EXAMPLE", "AKIA"),
    ],
)
def test_hidden(text, secret):
    assert secret not in redact(text)


@pytest.mark.parametrize(
    "text",
    ["the token expired yesterday", "Enter password for sam:", "ls -la /etc", "echo $API_KEY", "https://x.com/a@b"],
)
def test_untouched(text):
    assert redact(text) == text


def test_clip_keeps_both_ends():
    short = clip("a" * 100 + "b" * 100, 60)
    assert short.startswith("aaa") and short.endswith("bbb") and "140 characters left out" in short
