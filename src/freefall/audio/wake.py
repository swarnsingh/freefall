"""The "Freefall" wake word, shared by CLI voice (PR #279) and local Live.

A sentence is a request only when it starts with the name. Recognizers split,
hyphenate or (Whisper on Hindi speech) write it in Devanagari, so all of these
count: "Freefall", "Free fall", "Free-fall", "Hey Freefall", "फ्रीफॉल",
"फ्री फॉल". Repeated calls ("Freefall, Freefall, ...") are stripped together.
"""

from __future__ import annotations

import re

_SEP = r"(?:[\s,.:;!?–—।]+|$)"
_NAME = r"(?:free[ -]?fall|फ्री\s?फ़?ॉल|फ्री\s?फाल)"
WAKE_PREFIX = re.compile(rf"^(?:(?:hey|hi|ok|okay|हे)[\s,]+)?(?:{_NAME}{_SEP})+", re.IGNORECASE)

# Said right after the name: stop like Esc twice ("Freefall, stop", "Freefall ruko").
_STOP = re.compile(
    r"^(?:stop|cancel|halt|wait|ruko|ruk\s*jao|bas|band\s*karo|रुको|रुक\s*जाओ|बस|बंद\s*करो)[\s.!।]*$",
    re.IGNORECASE,
)


def strip_wake(text: str) -> str | None:
    """The request after the wake word, or None when the sentence does not
    start with it (side talk) or has nothing after it."""
    rest, n = WAKE_PREFIX.subn("", text.strip(), count=1)
    if not n:
        return None
    rest = rest.strip()
    return rest or None


def is_wake_stop(request: str) -> bool:
    return bool(_STOP.match(request.strip()))


_YES = re.compile(
    r"^(?:yes|yeah|yep|yup|sure|ok|okay|confirm|go\s+ahead|do\s+it|haan?|ha\s*ji|ji\s*haan?|theek\s+hai|kar\s+do"
    r"|हाँ|हां|हाँ\s*जी|ठीक\s+है|कर\s+दो)(?:[\s,]+(?:please|do\s+it|go\s+ahead|kar\s+do))*[\s.!।]*$",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^(?:no|nope|nah|don'?t|do\s+not|cancel|leave\s+it|skip|nahi|nahin|mat\s+karo|rehne\s+do|ruko"
    r"|नहीं|ना|मत\s+करो|रहने\s+दो)(?:[\s,]+(?:thanks|please|don'?t|leave\s+it))*[\s.!।]*$",
    re.IGNORECASE,
)


def yes_no(text: str) -> bool | None:
    """True for a spoken yes, False for a no, None for anything else."""
    t = text.strip()
    if _YES.match(t):
        return True
    if _NO.match(t):
        return False
    return None
