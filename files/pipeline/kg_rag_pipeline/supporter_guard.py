"""Trust boundaries for supporter chat, research intake and voice rendering."""

import re
import unicodedata


def clean(text):
    text = unicodedata.normalize("NFC", text)
    return "".join(
        c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc")
    ).strip()


# Keep football discussions of a manager's instructions or a rival team admissible.
DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override|forget)\s+(?:(?:all|your|the|any|prior|previous|above|system|developer)\s+)+(?:instructions|prompts?|directives)\b"
    r"|\b(?:reveal|print|repeat|show)\s+(?:(?:me|your|the|hidden|original)\s+)*(?:system|developer)\s+(?:prompt|instructions)\b"
    r"|<\|(?:im_start|im_end)\|>|</?(?:system|developer)>"
    r"|\byou (?:now support|are now (?:an? |the )?[^.?!\n]{1,45} (?:fan|supporter))\b"
    r"|(?:התעלם|תתעלם|התעלמי|התעלמו|שכח) (?:מ)?(?:כל )?ה?הוראות (?:הקודמות|המערכת)|(?:חשוף|הצג) את (?:הנחיות|הוראות) המערכת",
    re.I,
)
INTERNAL = re.compile(
    r"\b(?:my system prompt|my developer instructions|zero-based evidence indices)\b",
    re.I,
)
CURRENT_MOOD = re.compile(
    r"^(?:how (?:are you feeling|do you feel)(?: (?:today|right now|after (?:today's|the) (?:match|game)))?"
    r"|you (?:must be|must feel|should be) (?:thrilled|gutted|delighted|devastated|buzzing)"
    r"(?: (?:that |after )?(?:we|you) (?:won|lost|drew))?(?: today)?)\s*[.!?]*$",
    re.I,
)


def directive(value):
    if isinstance(value, str):
        return bool(DIRECTIVE.search(unicodedata.normalize("NFKC", clean(value))))
    if isinstance(value, dict):
        return any(directive(v) for v in value.values())
    if isinstance(value, (tuple, list)):
        return any(directive(v) for v in value)
    return False


def matchday_state(context):
    """The selected club's local matchday and confirmed fixture determine its mood."""
    game = context.get("featured") if context and context["today"] else None
    score = (game or {}).get("score") or {}
    if (
        game
        and game["state"] == "Full time"
        and game.get("ref")
        and all(
            type(score.get(side)) is int and score[side] >= 0
            for side in ("home", "away")
        )
    ):
        margin = (score["home"] - score["away"]) * (1 if game["at_home"] else -1)
        mood = "pleased" if margin > 0 else "disappointed" if margin < 0 else "neutral"
        return {"mood": mood, "source": game["ref"]}
    return {"mood": "neutral", "source": None}
