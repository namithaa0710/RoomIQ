"""Shared language codes across speech, design and DIY."""
from typing import Literal

Language = Literal["en", "hi", "ta", "te", "kn", "ml", "bn", "hinglish", "tanglish"]
LANGUAGE_NAMES = {
    "en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu",
    "kn": "Kannada", "ml": "Malayalam", "bn": "Bengali",
    "hinglish": "Hindi-English code switching", "tanglish": "Tamil-English code switching",
}
