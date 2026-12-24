"""The two wake phrases, and the ways speech recognition spells them."""
import re

PHRASES = {"hey_betaal": "Hey Betaal", "hey_jarvis": "Hey Jarvis"}

# Whisper has never seen the word "Betaal", so it writes what it sounds like. None of these are English words, so they
# are the name wherever they stand.
_EXACT = r"jarvis|bet+a+h?l+|beta+hl|b[ae]+i?t+a+h?l+|vetaa?l|beytaa?l"
# Other made-up spellings count only after "hey" or joined to it: "Hey, Bital", "Hebital". Real words are left out.
_AFTER = (r"(?!(?:bethel|betel|boatel|botel)s?\b)b[aeiouy]{1,3}t+h?[aeiou]{1,2}h?l+|"
          r"(?!vital\b)v[aeiy]{1,3}t+a+h?l+")  # "Hey, Vaytal" / "Hey Vetaal": the Hindi "Vetaal"
_JOINED = r"(?!habitual)h[aeiy]{1,3}b[aeiouy]{1,3}t+h?[aeiou]{1,2}h?l+"
_HEY = rf"(?:{_JOINED}|(?:hey|hi|okay|ok)[\s,.!]+(?:{_EXACT}|{_AFTER}))"
NAME = rf"(?:{_HEY}|(?:{_EXACT}))\b"
# Called by name: this skips the "Did you say ...?" question that guards against a TV, so real words never count.
CALLED = re.compile(rf"^\W*{_HEY}\b", re.IGNORECASE)
# Real words that sound like the name ("Hey, Beetle.", "Hey Bait, all.") are only cleaned off the text, and only when
# a pause follows. They never count as being called.
_ALIKE = (r"hey[\s,.!]+(?:beetle|battle|bethel|betel|be tall|beta all)|"
          r"h[aeiy]{1,3}[\s,.\-]*b[aeiouy]{1,3}[\s,.\-]+[th]?[aeiou]{1,2}h?l+|"
          r"h[aeiy]{1,3}[\s,.\-]*b[aeiouy]{1,3}[\s,.\-]*t+[\s,.\-]+[th]?[aeiou]{1,2}h?l+")
PREFIX = re.compile(rf"^\W*(?:{NAME}|(?:{_ALIKE})(?=\s*(?:[,.!?]|$)))[\s,.!?]*", re.IGNORECASE)
LAST = rf"(?:{_EXACT})"


def phrase(model: str) -> str:
    """What to tell people to say, for a wake word model name."""
    return PHRASES.get(model, "Hey Betaal")


def mentioned(text: str) -> bool:
    """True when the text contains either name (so hearing it may only be Betaal's own voice)."""
    return bool(re.search(rf"\b(?:{_EXACT})\b", text, re.IGNORECASE))
