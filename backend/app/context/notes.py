"""Which sentences of a user message are candidates for memory.

The model only sorts a sentence into a kind; the stored text is always the user's own sentence, so
nothing can be invented. These checks decide which sentences it is asked about at all: not
questions, not one-off requests, not passing problems, and only sentences about the user, their
project or a lasting rule.
"""

import re

from app.context.relevance import tokenize
from app.context.schemas import MemoryChange
from app.context.text import user_statements

MAX_SENTENCES = 6
MAX_SENTENCE_CHARS = 300

_REQUEST = re.compile(
    r"^\W*(?:please\s+|now\s+|also\s+|then\s+)*(?:write|create|generate|explain|solve|tell|give|"
    r"show|fix|help|debug|calculate|compute|summari[sz]e|translate|suggest|recommend|describe|"
    r"compare|convert|draft|rewrite|proofread|implement|refactor|build|review|define|"
    r"can\s+(?:you|i)|could\s+(?:you|i)|would\s+you)\b",
    re.IGNORECASE,
)
# "Give answers in bullet points from now on" reads like a request but is a lasting rule.
_LASTING = re.compile(
    r"\b(?:always|every\s+(?:answer|reply|response|time)|each\s+time|from\s+now\s+on|in\s+future|"
    r"all\s+(?:the\s+|your\s+)?(?:answers?|replies|responses?|results?|outputs?|code)|"
    r"must|should|has\s+to|have\s+to|needs?\s+to)\b"
    r"|^\W*(?:please\s+)?(?:never|keep|use|avoid|do\s+not|don['’]t|remember|note\s+that)\b",
    re.IGNORECASE,
)
_ABOUT_THE_USER = re.compile(
    r"\b(?:i|i['’](?:m|ve|d|ll)|we|we['’](?:re|ve|d|ll)|my|our|mine|ours|me|us)\b"
    r"|\b(?:the|this)\s+(?:project|app|application|website|site|product|program|tool|game|report|"
    r"thesis|company|team|client|customers?|users?|deadline|budget|database|goal)\b",
    re.IGNORECASE,
)
_PASSING_PROBLEM = re.compile(
    r"\b(?:(?:not|n['’]t)\s+(?:work|connect|load|respond|run|start|open|compil)\w*|won['’]t\b|"
    r"crash(?:es|ed|ing)?|fail(?:s|ed|ing)?|broken|stuck|"
    r"(?:an?|the|this|syntax|same)\s+(?:error|exception))\b"
    r"|\b(?:thanks|thank\s+you)\b",
    re.IGNORECASE,
)
_LEAD_IN = re.compile(
    r"^\W*(?:please\s+)?(?:remember|note|keep\s+in\s+mind)(?:\s+that)?[\s:,]+", re.IGNORECASE
)
_REVISION = re.compile(
    r"\b(?:chang(?:e|ed|ing)|instead|now|no\s+longer|not\s+any\s*more|actually|moved|updated?|"
    r"rather\s+than|replaced?|switch(?:ed)?|correction)\b",
    re.IGNORECASE,
)


def candidate_sentences(message: str) -> list[str]:
    """Sentences worth sorting into memory, in the user's words; often none at all."""
    found: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", user_statements(message)):
        lasting = bool(_LASTING.search(sentence))
        text = _LEAD_IN.sub("", sentence).strip()
        if (
            len(text.split()) < 3
            or len(text) > MAX_SENTENCE_CHARS
            or not (lasting or _ABOUT_THE_USER.search(sentence))
            or (_REQUEST.match(sentence) and not lasting)
            or _PASSING_PROBLEM.search(sentence)
        ):
            continue
        found.append(text[:1].upper() + text[1:])
    return found[:MAX_SENTENCES]


def covered_by(change: MemoryChange, known: list[MemoryChange]) -> bool:
    """True when a fixed rule already recorded the same thing ("Database = Redis.")."""
    words = set(tokenize(change.text))
    for rule in known:
        rule_words = set(tokenize(rule.text))
        _, _, value = rule.text.rstrip(".").partition(" = ")
        if value:
            if value.lower() in change.text.lower() and len(words - rule_words) <= 3:
                return True
        elif words and rule_words:
            if len(words & rule_words) / min(len(words), len(rule_words)) >= 0.6:
                return True
    return False


def revises(message: str | None) -> bool:
    """Does the user say that something is different from before?"""
    return bool(_REVISION.search(message or ""))


def similarity(first: str, second: str) -> float:
    a, b = set(tokenize(first)), set(tokenize(second))
    return len(a & b) / len(a | b) if len(a) >= 3 and len(b) >= 3 else 0.0
