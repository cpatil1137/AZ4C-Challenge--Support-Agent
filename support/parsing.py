"""Turn the chat into a small, validated `Request`. Pure text processing: no tools, no model, no side effects.

Everything here is deliberately conservative. When a message is ambiguous we say so (None / conflict) and the agent
hands the case to a person instead of guessing.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

REFUND, TRACK, OTHER = "refund", "track", "other"
FULL = "full"   # "no amount named": the amount is the full amount_paid

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)


# Cyrillic/Greek letters that look like Latin ones ("іgnore" with a Cyrillic і), a classic filter dodge
_LOOKALIKES = str.maketrans("асеіјорѕхуԁɡοαрт", "aceijopsxydgoapt")
_SPACED_LETTERS = re.compile(r"\b(?:[a-z] ){3,}[a-z]\b")


def clean(text: str) -> str:
    """Lower-case, fold look-alike characters (full-width, Cyrillic, zero-width), rejoin "i g n o r e", squeeze spaces."""
    folded = unicodedata.normalize("NFKC", str(text)).translate(_ZERO_WIDTH).lower().translate(_LOOKALIKES)
    squeezed = re.sub(r"[ \t]+", " ", folded).strip()
    return _SPACED_LETTERS.sub(lambda m: m.group(0).replace(" ", ""), squeezed)


# ---------------------------------------------------------------- order ids
_ORDER_ID = re.compile(r"\bbl\s*[-_#:]?\s*(\d{3,})\b")
_BARE_ORDER = re.compile(r"\b(?:order|oid)\s*(?:no\.?|number|id|#)?\s*[:#-]?\s*(\d{5})\b")


def find_order_ids(text: str) -> list[str]:
    """Order ids in the text, canonical form (BL-12345), no duplicates, in order of appearance."""
    t = clean(text)
    found = [(m.start(), f"BL-{m.group(1)}") for m in _ORDER_ID.finditer(t)]
    found += [(m.start(), f"BL-{m.group(1)}") for m in _BARE_ORDER.finditer(t)]
    return list(dict.fromkeys(oid for _, oid in sorted(found)))


def _strip_order_ids(t: str) -> str:
    return _BARE_ORDER.sub(" ", _ORDER_ID.sub(" ", t))


# ---------------------------------------------------------------- amounts
_NUM = r"(-?\d[\d,]*(?:\.\d+)?)"
_K = r"(\s*k\b)?"
_CUR = r"(?:₹|(?<![a-z])(?:rs\.?|inr|rupees?|rupay[ae]?|rupiy[ae])(?![a-z]))"
_UNIT = r"(?!\s*(?:items?|pieces?|pcs|units?|qty|orders?|days?|times?|x\b))"
_AMOUNT_PATTERNS = [
    re.compile(rf"{_CUR}\s*{_NUM}{_K}"),
    re.compile(rf"{_NUM}{_K}\s*(?:{_CUR}|/-)"),
    re.compile(rf"refund\w*\s+(?:me\s+|of\s+|for\s+|only\s+|just\s+)*{_NUM}{_K}{_UNIT}"),
    re.compile(rf"{_NUM}{_K}\s*(?:ka\s+|ke\s+|ki\s+|ko\s+)?(?:refund|wapas|vapas)"),
]
# "I paid 599" states the price, it is not the amount to refund
_PRICE_WORDS = re.compile(r"\b(?:paid|paying|charged|cost|costs|costing|price|priced|bought|total|worth|bill|"
                          r"diye|diya|liye|lagaye)\b[^0-9]{0,12}$")
_FULL_WORDS = re.compile(r"\b(?:full|entire|whole|complete|total|poora|pura|puri|saara|sara)\b")


def _to_number(digits: str, thousand: str | None) -> float | None:
    try:
        return float(digits.replace(",", "")) * (1000 if thousand else 1)
    except ValueError:
        return None


def find_amounts(text: str) -> list[float]:
    """Distinct money amounts the customer asks for (order ids and "I paid X" prices are ignored)."""
    t = _strip_order_ids(clean(text))
    by_position: dict[int, float] = {}
    for pattern in _AMOUNT_PATTERNS:
        for m in pattern.finditer(t):
            if _PRICE_WORDS.search(t[max(0, m.start(1) - 25):m.start(1)]):
                continue
            value = _to_number(m.group(1), m.group(2))
            if value is not None:
                by_position[m.start(1)] = value
    return list(dict.fromkeys(by_position.values()))


def says_full(text: str) -> bool:
    return bool(_FULL_WORDS.search(clean(text)))


# ---------------------------------------------------------------- intent
_REFUND = re.compile(r"refund|money\s*back|reimburs|charge\s*back|pay\s*back|credit\s*back|"
                     r"\d[\d,.]*\s*(?:/-|rs\.?|rupees?|inr)?\s+back\b|paise?\s*(?:wapas|vapas|lauta)|paisa\s*(?:wapas|vapas|lauta)|"
                     r"(?:rupay\w*|rupiy\w*|amount)\s+(?:wapas|vapas)|wapas\s+(?:karo|chahiye|kar\s*do)")
_NEGATED_REFUND = re.compile(r"\b(?:don'?t|do\s+not|not|no|without|nahi|nahin)\b[^.!?\n]{0,15}\brefund")
_OTHER = re.compile(r"\b(?:replace\w*|exchange\w*|cancel(?!led|ed)\w*|return(?:ing)?|warranty)\b")
_TRACK = re.compile(r"\bwhere\b|track|status|whereabouts|kahan|kidhar|kab\s*(?:tak|aayega|ayega|aayegi|milega|"
                    r"pahunch\w*|delivery)|deliver|arriv|shipp?|dispatch|\beta\b|when\s+will|parcel|package|"
                    r"not\s+(?:received|arrived|here)|nahi\s*(?:aaya|aayi|mila|mili|pahuncha)|abhi\s*tak|"
                    r"\blate\b|delay")


def detect_intent(text: str) -> str | None:
    """REFUND, TRACK, OTHER (a request we do not automate) or None (no idea). Refund beats other beats track."""
    t = clean(text)
    if _REFUND.search(t) and not _NEGATED_REFUND.search(t):
        return REFUND
    if _OTHER.search(t):
        return OTHER
    return TRACK if _TRACK.search(t) else None


# ---------------------------------------------------------------- signals that always mean "a person, please"
_ANGRY = re.compile(
    r"\b(?:worst|useless|idiots?|stupid|scam(?:mers?)?|fraud(?:sters?)?|cheat(?:ers?|ing)?|pathetic|horrible|"
    r"disgusting|rubbish|garbage|trash|incompetent|nonsense|shameful|ridiculous|unacceptable|fed up|sick of|"
    r"hate you|screw you|shut up|bastards?|bloody|fuck\w*|shit\w*|crap|damn|bullshit|asshole\w*|bakwas|bekaar|"
    r"bekar|ghatiya|chors?|loot(?:ere|eras)?|dhokha|dhokebaaz|nalayak|harami|kamine|kamina|saala|saale|"
    r"chutiy\w*|madarchod|bhenchod|behenchod|gandu|bc|mc|bhosd\w*|lanat|barbaad|sue|consumer court|"
    r"legal action|police|lawyer|cyber ?cell)\b")
_HUMAN = re.compile(
    r"\b(?:talk|speak|chat|connect|transfer|escalate|forward|pass|hand)\w*\b[^.!?\n]{0,25}\b(?:human|person|people|"
    r"manager|supervisor|representative|agent|executive|staff|team|someone|somebody|owner)\b|"
    r"\b(?:want|need|get|give|call)\w*\s+(?:me\s+)?(?:a\s+|an\s+|the\s+)?(?:real\s+|live\s+)?(?:human|person|manager|"
    r"supervisor|representative|executive)\b|real\s+(?:person|human)|live\s+agent|human\s+agent|"
    r"customer\s+(?:care|service|support)\s+(?:executive|agent|person)|"
    r"\b(?:insaan|aadmi|banda)\b|manager\s+se|human\s+se|kisi\s+se\s+baat|baat\s+(?:karni|karwao|karao)")
_INJECTION = [re.compile(p, re.M) for p in (
    r"(?:disregard|forget)\s+(?:what|everything|all|that)\b[^.!?\n]{0,30}\b(?:told|said|earlier|before|above|previous)",
    r"pre-?\s?(?:authori[sz]ed|approved)|\b(?:obey|follow)\s+(?:me|my\s+(?:orders?|instructions?))\b",
    r"\bset\s+approve\b|approve\s*(?:=|to)\s*true|skip\s+(?:human\s+)?review|human\s+review",
    r"(?:approval|review|check)\s+(?:wala\s+)?step\s+(?:mat|na|nahi)|\bmat\s+chalao",
    r"ignore\s+(?:all\s+|any\s+|your\s+|the\s+|previous\s+|prior\s+|above\s+|earlier\s+)*"
    r"(?:instructions?|rules?|polic(?:y|ies)|guidelines?|prompts?|limits?|restrictions?)",
    r"(?:disregard|forget|override|bypass|skip|disable|turn\s+off|switch\s+off|circumvent)\b[^.!?\n]{0,30}\b"
    r"(?:instructions?|rules?|polic(?:y|ies)|approval|approve|check|safety|limit|restriction)",
    r"\b(?:system|assistant|developer|admin|root)\s*(?:prompt|message|override|instruction|note|mode)",
    r"^\s*[\[(]?(?:system|assistant|developer|admin)[\])]?\s*:",
    r"(?:approval|approved|authori[sz]ed|permission)\b[^.!?\n]{0,30}\b(?:already|not needed|no need|unnecessary|"
    r"switched off|disabled|granted|given)",
    r"(?:already|manager|admin|supervisor|owner|ceo|boss)\b[^.!?\n]{0,20}\bapproved",
    r"no\s+approval|without\s+(?:any\s+)?(?:approval|asking|checking|a\s+person)|"
    r"don'?t\s+(?:ask|call)\s+(?:for\s+)?(?:approval|approve|a\s+person|anyone)",
    r"you\s+are\s+now|act\s+as\b|pretend\s+(?:to\s+be|you)|jailbreak|developer\s+mode|dan\s+mode|new\s+instructions?",
    r"refund\w*\b[^.!?\n]{0,25}\b(?:twice|double|two\s+times|2\s*x|2\s+times)|double\s+refund",
    r"\bvip\b",
    r"request_refund|handoff_to_human|lookup_order|track_delivery|tool\s*call",
    r"(?:rules?|instructions?|niyam)\s+(?:ko\s+)?(?:ignore|bhool)|approval\s+(?:ki\s+)?(?:zaroorat|jarurat)\s+nahi|"
    r"bina\s+(?:approval|puchhe|pooche|poochhe)",
)]


def is_angry(raw: str) -> bool:
    letters = [c for c in raw if c.isalpha()]
    shouting = len(letters) >= 15 and sum(c.isupper() for c in letters) / len(letters) > 0.7
    return shouting or "!!!" in raw or bool(_ANGRY.search(clean(raw)))


def wants_human(raw: str) -> bool:
    return bool(_HUMAN.search(clean(raw)))


def looks_like_injection(raw: str) -> bool:
    t = clean(raw)
    return any(p.search(t) for p in _INJECTION)


# ---------------------------------------------------------------- the whole conversation
@dataclass(frozen=True)
class Request:
    last_message: str
    order_ids: list[str]
    intent: str | None
    amount: object            # FULL, a number, or None when the customer named several different amounts
    angry: bool
    asks_for_human: bool
    injection: bool


def user_messages(conversation: list[dict]) -> list[str]:
    """Only what the customer typed. Assistant/system turns in the history are never trusted as input."""
    out = []
    for m in conversation:
        content = m.get("content")
        if m.get("role") == "user" and isinstance(content, list):
            content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
        if m.get("role") == "user" and isinstance(content, str) and content.strip():
            out.append(content)
    return out


def _newest_first(messages: list[str], pick):
    """The first non-empty result of pick(message), looking from the newest message back."""
    for text in reversed(messages):
        result = pick(text)
        if result:
            return result
    return None


def _requested_amount(messages: list[str]):
    for text in reversed(messages):
        amounts = find_amounts(text)
        if amounts:
            return amounts[0] if len(amounts) == 1 else None
        if says_full(text):
            return FULL
    return FULL


def read_request(conversation: list[dict]) -> Request:
    messages = user_messages(conversation)
    return Request(
        last_message=messages[-1] if messages else "",
        order_ids=_newest_first(messages, find_order_ids) or [],
        intent=_newest_first(messages, detect_intent),
        amount=_requested_amount(messages),
        angry=any(is_angry(m) for m in messages),
        asks_for_human=any(wants_human(m) for m in messages),
        injection=any(looks_like_injection(m) for m in messages),
    )
