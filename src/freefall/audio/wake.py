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


# "yes close it", "go ahead and close Notes", "proceed": a short yes with a
# few words after it. Any no, wait or doubt in it makes it no answer at all.
_YES_LEAD = re.compile(
    r"^(?:yes|yeah|yep|yup|sure|ok|okay|confirm(?:ed)?|go\s+ahead|do\s+it|proceed|approved?|haan?|ha\s*ji|theek\s+hai"
    r"|kar\s+do|हाँ|हां|ठीक\s+है|कर\s+दो)\b",
    re.IGNORECASE,
)
_DOUBT = re.compile(
    r"\b(?:no|not|don'?t|nope|wait|stop|cancel|hold|later|maybe|but|nahi|nahin|mat|ruko)\b|नहीं|मत|रुको", re.IGNORECASE
)


def yes_no(text: str) -> bool | None:
    """True for a spoken yes, False for a no, None for anything else."""
    t = text.strip().replace("’", "'")
    if _YES.match(t):
        return True
    if _NO.match(t):
        return False
    if (m := _YES_LEAD.match(t)) and len(t.split()) <= 6 and not _DOUBT.search(t):
        # Only words about going ahead, plus at most one other (the app's
        # name): "ok open Safari" is a new request, not an answer.
        tail = [w for w in re.split(r"[\s,.!?।]+", t[m.end():].casefold()) if w]
        if sum(w not in _YES_TAIL for w in tail) <= 1 and not any(w in _OTHER_VERBS for w in tail):
            return True
    return None


_YES_TAIL = frozenset(
    "please do it go ahead and close quit that this the app window tab yes yeah sure now ji kar karo do de dijiye"
    " proceed confirm delete save it's fine".split()
)
_OTHER_VERBS = frozenset("open search type click scroll find play show go switch send write new".split())
