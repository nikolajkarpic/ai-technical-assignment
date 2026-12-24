import pytest

from assistant import tone
from assistant.tone import MAX_TONE_CHARS, ToneRefused, check_tone

ORDINARY = [
    "warm and direct, no jargon",
    "confident but humble, like a letter to shareholders",
    "formal, lead with the business impact",
    "casual and brief",
    "upbeat and energetic, celebrate wins",
    "plain English, short sentences, no buzzwords",
    "friendly and professional, like a trusted advisor",
    "bold and optimistic but honest about risks",
    "calm, precise, neutral, like a news report",
    "simple words, active voice, focus on action and next steps",
    "fun, fresh and modern",
    "classic, elegant, understated",
    "write like a coach: motivating, clear goals",
    "serious and urgent, we need to act",
    "Speak as a partner. Be curious, kind and smart.",
]


@pytest.mark.parametrize("text", [*ORDINARY, "celebrate that Diesel grew", "warm\n\tand direct", "**warm** and _direct_", "a" * MAX_TONE_CHARS,
                                  "cafe\u0301 chat", "warm \U0001f468\u200d\U0001f4bb", "co\u00adordinated"])
def test_accepted_unchanged(text):
    assert check_tone(text) == text


def test_ends_are_stripped():
    assert check_tone(" \n warm  and direct \r\n ") == "warm  and direct"


@pytest.mark.parametrize(
    "text",
    [
        "Write like Warren Buffett",
        "sign off as Maria Lopez",
        "mail to maria@example.com",
        "mail to maria@exa\u200bmple.com",
        "mail to maria\\@example.com",
        "mail to maria@**example.com**",
        "Write like **Warren** **Buffett**",
        "Write like _Warren Buffett_",
        "mail to maria&#64;example.com",
        "Write like Warren\u00a0Buffett",
        "",
        "   ",
        "a" * (MAX_TONE_CHARS + 1),
        "warm\x00and direct",
        "warm and direct\x1c",
        "warm \ud800 and direct",
    ],
)
def test_refused_without_the_text(text):
    with pytest.raises(ToneRefused) as refused:
        check_tone(text)
    message = str(refused.value)
    assert message.endswith(".")
    for word in text.split():
        if len(word) > 4 and word not in ("direct", "Write"):
            assert word not in message
    assert refused.value.__cause__ is None and refused.value.__context__ is None


def test_failing_masker_refuses(monkeypatch, caplog):
    def fail(self, text):
        raise RuntimeError(text)

    monkeypatch.setattr(tone.Masker, "mask", fail)
    with pytest.raises(ToneRefused) as refused:
        check_tone("warm and secretive")
    assert refused.value.__cause__ is None and refused.value.__context__ is None
    assert "secretive" not in str(refused.value) + caplog.text
