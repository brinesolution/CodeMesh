"""Small deterministic lexical relevance scoring (BM25-style) used for memory and recall.

No embeddings or extra dependencies: documents are tokenized into lowercase words (identifiers
such as ``calculate_acceleration`` also contribute their parts), common words are ignored, and a
document scores by the rarity-weighted overlap with the query, so a match on an unusual term
("Java", "9.80665", "calculate_acceleration") outweighs a match on a common one.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence

_WORD = re.compile(r"[a-z0-9]+(?:[._'-][a-z0-9]+)*")
_LARGE_HISTORY = 8  # candidates needed before "appears in only one" is meaningful
_STOPWORDS = frozenset(
    """a an and are as at be but by can do does for from had has have how i if in into is it its
    me my no not of on or our so than that the their them then there these they this those to
    was we were what when where which who why will with would you your about above again all also
    any been before being between both could did doing down during each few further here him her
    his just more most now only other out over same she should some such too under until up very
    while please give make use using let know tell""".split()
)


def tokenize(text: str) -> list[str]:
    """Lowercase informative tokens; compound identifiers also yield their parts."""
    tokens: list[str] = []
    for word in _WORD.findall(text.lower()):
        parts = re.split(r"[._'-]", word)
        candidates = [word, *parts] if len(parts) > 1 else [word]
        for candidate in candidates:
            informative = len(candidate) > 1 or candidate.isdigit()
            if candidate and candidate not in _STOPWORDS and informative:
                tokens.append(candidate)
    return tokens


def score_documents(query: str, documents: Sequence[str]) -> list[float]:
    """BM25-style relevance of each document to ``query``; 0.0 means no informative overlap."""
    query_terms = set(tokenize(query))
    if not query_terms or not documents:
        return [0.0] * len(documents)
    tokenized = [tokenize(document) for document in documents]
    document_count = len(tokenized)
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(query_terms & set(tokens))
    average_length = max(1.0, sum(len(tokens) for tokens in tokenized) / document_count)
    k1, b = 1.4, 0.75
    scores: list[float] = []
    for tokens in tokenized:
        counts = Counter(tokens)
        length_norm = 1 - b + b * (len(tokens) / average_length)
        score = 0.0
        for term in query_terms:
            frequency = counts.get(term, 0)
            if not frequency:
                continue
            idf = math.log(
                1
                + (document_count - document_frequency[term] + 0.5)
                / (document_frequency[term] + 0.5)
            )
            score += idf * (frequency * (k1 + 1)) / (frequency + k1 * length_norm)
        scores.append(score)
    return scores


def overlap_count(query: str, text: str) -> int:
    """How many distinct informative query terms appear in ``text``."""
    return len(set(tokenize(query)) & set(tokenize(text)))


def best_matches(query: str, documents: Sequence[str], *, limit: int = 3) -> list[int]:
    """Indices of the documents genuinely relevant to ``query``, best first.

    A document qualifies when it shares at least two informative terms with the query, or one
    *distinctive* term that appears in exactly one candidate: an identifier- or number-like token
    (contains a digit or underscore), or - only in a larger history, where "appears once" actually
    means something - a long word. A lone shared common word such as "function" never qualifies.
    """
    query_terms = set(tokenize(query))
    if not query_terms or not documents:
        return []
    scores = score_documents(query, documents)
    tokenized = [set(tokenize(document)) for document in documents]
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(query_terms & tokens)
    large_history = len(documents) >= _LARGE_HISTORY

    def distinctive(term: str) -> bool:
        identifier_like = any(ch.isdigit() or ch == "_" for ch in term)
        specific = identifier_like or (large_history and len(term) >= 6)
        return specific and document_frequency[term] == 1

    qualified: list[tuple[float, int]] = []
    for index, tokens in enumerate(tokenized):
        shared = query_terms & tokens
        if len(shared) >= 2 or any(distinctive(term) for term in shared):
            qualified.append((scores[index], index))
    qualified.sort(key=lambda item: (-item[0], -item[1]))  # ties: prefer the newer message
    return [index for _, index in qualified[:limit]]


_PENDING_WORK = re.compile(
    r"\b(?:remaining|rest of|next steps?|what(?:'s| is| was) next|planned|we planned|to-?do|"
    r"left to do|still (?:need|to)|pending|unfinished|outstanding|not yet (?:done|implemented)|"
    r"from our decisions|we (?:discussed|decided))\b",
    re.IGNORECASE,
)


def references_pending_work(text: str) -> bool:
    """Does the request ask about remaining, planned, or still-to-do work?"""
    return bool(_PENDING_WORK.search(text))


_OVERVIEW = re.compile(
    r"\b(?:summari[sz]e|summary|recap|overview|specification|spec|everything|"
    r"all (?:of )?(?:our|the) (?:decisions|requirements|constraints)|so far|"
    r"what (?:have|did) we)\b",
    re.IGNORECASE,
)


def references_overview(text: str) -> bool:
    """Does the request need the whole picture (a summary, recap, or specification)?"""
    return bool(_OVERVIEW.search(text))
