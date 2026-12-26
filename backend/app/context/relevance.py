import math
import re
from collections import Counter
from collections.abc import Sequence

_WORD = re.compile(r"[a-z0-9]+(?:[._'-][a-z0-9]+)*")
_LARGE_HISTORY = 8
_STOPWORDS = frozenset(
    """a an and are as at be but by can do does for from had has have how i if in into is it its
    me my no not of on or our so than that the their them then there these they this those to
    was we were what when where which who why will with would you your about above again all also
    any been before being between both could did doing down during each few further here him her
    his just more most now only other out over same she should some such too under until up very
    while please give make use using let know tell""".split()
)


def tokenize(text: str) -> list[str]:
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
    return len(set(tokenize(query)) & set(tokenize(text)))


def best_matches(query: str, documents: Sequence[str], *, limit: int = 3) -> list[int]:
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
    qualified.sort(key=lambda item: (-item[0], -item[1]))
    return [index for _, index in qualified[:limit]]


_PENDING_WORK = re.compile(
    r"\b(?:remaining|rest of|next steps?|what(?:'s| is| was) next|planned|we planned|to-?do|"
    r"left to do|still (?:need|to)|pending|unfinished|outstanding|not yet (?:done|implemented)|"
    r"from our decisions|we (?:discussed|decided))\b",
    re.IGNORECASE,
)


def references_pending_work(text: str) -> bool:
    return bool(_PENDING_WORK.search(text))


_OVERVIEW = re.compile(
    r"\b(?:summari[sz]e|summary|recap|overview|specification|spec|everything|"
    r"all (?:of )?(?:our|the) (?:decisions|requirements|constraints)|so far|"
    r"what (?:have|did) we)\b",
    re.IGNORECASE,
)


def references_overview(text: str) -> bool:
    return bool(_OVERVIEW.search(text))
