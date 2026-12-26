"""Keyword evidence that supports the model router.

Two kinds of evidence, kept apart on purpose:

* ``strong_evidence`` needs context, not a single word: a programming language *and* something to
  build, numbers *and* a calculation, a fact *about this project*. Only this may overrule a
  confident router.
* ``weak_evidence`` is a subject word on its own ("pressure", "class", "code"). Such words are often
  about daily life ("peer pressure", "dress code"), so they only help a router that is unsure or
  that gave no usable answer.
"""

import re

from app.routing.schema import ExpertRoute

# Everyday words ("go to class", "vitamin C", "a swift reply") count only with a capital letter.
_LANGUAGE = (
    r"(?:python|java|javascript|typescript|c\+\+|c#|golang|kotlin|php|perl|matlab|bash|"
    r"powershell|sql|html|css|sympy|numpy|pandas|(?-i:C|Go|Rust|Swift|Ruby|Scala|R|React))"
)
# Names that are not everyday words, so naming one is already about software.
_TOOL = (
    r"(?:javascript|typescript|c\+\+|c#|golang|kotlin|powershell|sql|html|css|json|yaml|regex|"
    r"(?-i:React|Angular|Vue)|node\.?js|django|fastapi|flask|express\.?js|spring boot|numpy|pandas|"
    r"sympy|docker|dockerfile|kubernetes|git|github|npm|pip|junit|pytest|webpack|linux)"
)
_MAKE = (
    r"(?:write|create|generate|implement|build|debug|refactor|rewrite|modify|convert|design|fix|"
    r"add|make|develop|code|give(?: me)?|show(?: me)?|need|want)"
)
_ARTIFACT = (
    r"(?:code|program|script|function|method|class|dataclass|module|component|query|migration|"
    r"endpoint|handler|middleware|api|library|package|test|tests|loop|snippet|implementation|"
    r"exception|error|bug|stack trace)"
)
# Nouns that name a piece of software without needing a language next to them.
_CLEAR_ARTIFACT = (
    r"(?:source code|(?:bash|shell|sql|python|build|deploy(?:ment)?) script|unit tests?|"
    r"(?:rest|api|http) (?:endpoint|handler|api|client|server)|api (?:endpoint|key|call|response)|"
    r"json (?:configuration|config|file|schema|payload|object)|sql (?:query|migration|statement)|"
    r"regular expression|spreadsheet formula|linked list|binary (?:search|tree)|merge sort|"
    r"quick ?sort|(?:sorting|search|sort) algorithm|hash (?:map|table)|login form|css grid|"
    r"null pointer|time complexity|big o\b|input (?:check|validation)|database (?:index|table|"
    r"migration|schema))"
)
_DATABASE = r"(?:mongodb|postgresql|postgres|sqlite|mysql|mariadb|redis|dynamodb)"

_CODE_SYNTAX = re.compile(
    r"```"
    r"|\bdef \w+\(.*\)\s*:"
    r"|\bpublic\s+(?:static|class|void)\b"
    r"|\b(?:class|struct|interface)\s+\w+[^.?!]*\{"
    r"|\b(?:const|var)\s+\w+\s*=|\blet\s+\w+\s*=[^\n]*;"
    r"|\bconsole\.log\(|\bprint(?:f|ln)?\("
    r"|#include\s*<"
    r"|\bselect\s+[\w.*,\s]+\s+from\s+\w+\s+where\s+[\w.]+\s*(?:=|<|>|like\b|in\b|is\b)"
    r"|</?(?:div|span|html|body|script|table|form|input|button)\b"
    r"|\bfor \w+ in \w+\s*:"
    r"|(?:\)|\b\w+)\s*=>\s*\{|\)\s*=>",
    re.IGNORECASE | re.DOTALL,
)
_ERROR_NAME = re.compile(
    r"\b(?:[A-Z]\w*(?:Error|Exception)|stack trace|traceback|segfault\w*|segmentation fault)\b"
)
_LANGUAGE_WITH_ARTIFACT = re.compile(
    # "Java method", "Python code", but not "the building code" or "a class reunion".
    rf"(?<![\w.]){_LANGUAGE}(?:\s+\w+)?\s+{_ARTIFACT}s?\b",
    re.IGNORECASE,
)
_MAKE_IN_LANGUAGE = re.compile(
    rf"\b(?:{_MAKE}|how (?:to|do i|can i|do you)|use)\b.*"
    rf"\b(?:in|using|with|for)\s+{_LANGUAGE}(?![\w+#])",
    re.IGNORECASE | re.DOTALL,
)
_MAKE_WITH_TOOL = re.compile(
    rf"\b{_MAKE}\b.*\b{_TOOL}(?![\w+#])|\b{_TOOL}\s+{_ARTIFACT}s?\b", re.IGNORECASE | re.DOTALL
)
_MAKE_CLEAR_ARTIFACT = re.compile(rf"\b{_MAKE}\b.*\b{_CLEAR_ARTIFACT}", re.IGNORECASE | re.DOTALL)
_CODE_REQUEST = re.compile(
    r"\b(?:give|write|show|with|share|see|provide)\s+(?:me\s+)?(?:the\s+|some\s+|a\s+)?code\b(?!\s+of\b)",
    re.IGNORECASE,
)
_WITHOUT_CODE = re.compile(
    r"\b(?:without|no)\s+(?:any\s+|using\s+)?(?:code|coding|implementation|programming)\b"
    r"|\bno implementation\b",
    re.IGNORECASE,
)

_UNIT = (
    r"(?:mm|cm|km|kg|mg|g|m/s(?:\^?2|²)?|km/h|mph|n|j|kj|w|kw|kwh|v|volts?|ohms?|a|amps?|"
    r"amperes?|hz|khz|mhz|pa|kpa|°c|°f|°|degrees?|litres?|liters?|ml|moles?|mol|grams?|newtons?|"
    r"joules?|watts?|met(?:re|er)s?|kilomet(?:re|er)s?|miles?|hours?|minutes?|seconds?|gb|mb|tb|"
    r"mbps|gbps|requests per second)"
)
_QUANTITY = re.compile(rf"(?<![\w.])\d[\d,.]*\s*{_UNIT}(?![\w/])", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])\d[\d,.]*")
_CALCULATE = re.compile(
    r"\b(?:calculate|compute|solve|evaluate|estimate|simplify|factori[sz]e|integrate|"
    r"differentiate|derive|convert|verify)\b",
    re.IGNORECASE,
)
_ASKS_FOR_RESULT = re.compile(
    r"\b(?:how (?:many|much|far|fast|long|high)|find|what is|what's|what are)\b", re.IGNORECASE
)
# An equation or an expression with a variable: "3x + 7 = 22", "x^2", "2x with respect to x".
_EXPRESSION = re.compile(
    r"(?<![\w.])\d*\.?\d*[xyzt]\s*(?:\^|²|³)"
    r"|(?<![\w.])\d+[xyz]\b"
    r"|(?<!\w)[xyz]\s*[-+*/]\s*(?:\d|[xyz](?!\w))"
    r"|\d\s*[-+*/×÷]\s*\d[\d.]*\s*=|\d\s*[*×÷^]\s*\d|\d\s+[-+/]\s+\d"
    r"|\bwith respect to [a-z]\b"
    r"|\b(?:sin|cos|tan|log|ln|sqrt)\s*\(",
    re.IGNORECASE,
)
_CALCULUS = re.compile(r"\b(?:integrate|differentiate|derivative of|integral of)\b", re.IGNORECASE)
_PERCENT_OF = re.compile(r"\d\s*(?:%|percent)\s+of\s+[₹$€£]?\d", re.IGNORECASE)
_MEASURED = (
    r"(?:average speed|speed|velocity|acceleration|kinetic energy|potential energy|resistance|"
    r"voltage|current|wavelength|horizontal range|area of|volume of|perimeter|circumference|"
    r"slope|probability|square root|cube root|factorial|moles?|mass of|weight of|density)"
)
_MEASURED_VALUE = re.compile(rf"\b{_MEASURED}\b", re.IGNORECASE)
_AVERAGE = re.compile(r"\b(?:mean|median|average)\b", re.IGNORECASE)
_AVERAGE_OF_NUMBERS = re.compile(r"\b(?:mean|median|average) of \d", re.IGNORECASE)
_LINE_THROUGH_POINTS = re.compile(r"\(\s*-?\d[\d.]*\s*,\s*-?\d[\d.]*\s*\)")

_PROJECT_FACT = (
    r"(?:codename|budget|deadline|platforms?|database|language|goals?|requirements?|constraints?|"
    r"decisions?)"
)
_PROJECT_STATEMENT = re.compile(
    r"\b(?:the|our|this|my)\s+(?:project|app|application|system)\s+(?:must|should|has to|"
    r"needs to|will)\b"
    rf"|\b(?:project|current|our|launch)\s+{_PROJECT_FACT}\s+(?:is|are|will be|must|has|was)\b",
    re.IGNORECASE,
)
_PROJECT_HISTORY = re.compile(
    rf"^\W*(?:what|which|list|summari[sz]e|recap)\b.*\b(?:{_PROJECT_FACT}|values?)\b.*"
    r"\b(?:is current|previous|previously|historical|historically|earlier|changed)\b"
    r"|^\W*(?:what|which|list|summari[sz]e|recap)\b.*\b(?:current|previous|historical|old|"
    rf"earlier)\s+(?:project\s+)?{_PROJECT_FACT}\b",
    re.IGNORECASE | re.DOTALL,
)
_DATABASE_CHOICE = re.compile(
    rf"\b(?:replace|change|switch|move|migrate|use|remember|choose|pick)\b.*\b{_DATABASE}\b",
    re.IGNORECASE | re.DOTALL,
)
_DATABASE_WORK = re.compile(
    r"\b(?:sql|schema|table|query|queries|index|function|code|script|migration|implementation|"
    r"api|connect|connection|driver|error|column|insert|select|file|docker|class)\b",
    re.IGNORECASE,
)
# "The app must use React. Create the login page." asks for work; the statement is background.
_ASKS_TO_BUILD = re.compile(
    r"(?:^|[.;:!\n]\s*|\b(?:please|then|and|to)\s+)(?:write|create|generate|implement|build|debug|"
    r"refactor|fix|show|give|install|run|calculate|solve|explain)\b",
    re.IGNORECASE,
)
_QUESTION = re.compile(
    r"\?\s*$|^\W*(?:how|why|what|which|who|when|where|can|could|is|are|do|does)\b",
    re.IGNORECASE,
)


def _about_code(message: str) -> bool:
    if _CODE_SYNTAX.search(message) or _ERROR_NAME.search(message):
        return True
    if _WITHOUT_CODE.search(message):
        return False
    return any(
        pattern.search(message)
        for pattern in (
            _LANGUAGE_WITH_ARTIFACT,
            _MAKE_IN_LANGUAGE,
            _MAKE_WITH_TOOL,
            _MAKE_CLEAR_ARTIFACT,
            _CODE_REQUEST,
        )
    )


def _is_calculation(message: str) -> bool:
    """Numbers (or an equation) together with something to work out from them."""
    has_number = bool(_NUMBER.search(message))
    has_expression = bool(_EXPRESSION.search(message))
    if _PERCENT_OF.search(message) or _AVERAGE_OF_NUMBERS.search(message):
        return True
    if _CALCULUS.search(message) and (has_expression or has_number):
        return True
    measured = bool(_MEASURED_VALUE.search(message))
    has_quantity = bool(_QUANTITY.search(message))
    if _CALCULATE.search(message) and (
        has_expression
        or has_quantity
        or (has_number and (measured or _AVERAGE.search(message) is not None))
    ):
        return True
    if not _ASKS_FOR_RESULT.search(message):
        return False
    return has_expression or (
        measured and (has_quantity or _LINE_THROUGH_POINTS.search(message) is not None)
    )


def _is_project_state(message: str) -> bool:
    """A decision or a question about this project's recorded facts, not a request to build."""
    if _QUANTITY.search(message):
        return False
    if _PROJECT_HISTORY.search(message):
        return True
    if _QUESTION.search(message):
        return False
    if _PROJECT_STATEMENT.search(message):
        # "The current goal is to add tests" states a goal; only a separate request asks for work.
        return not _ASKS_TO_BUILD.search(message)
    return bool(
        _DATABASE_CHOICE.search(message)
        and not _DATABASE_WORK.search(message)
        and not _ASKS_TO_BUILD.search(message)
    )


def strong_evidence(message: str) -> tuple[ExpertRoute, str] | None:
    """Evidence clear enough to overrule a confident router, or ``None``."""
    pasted_code = bool(_CODE_SYNTAX.search(message) or _ERROR_NAME.search(message))
    if pasted_code:
        return ExpertRoute.CODING, "code_syntax"
    if _is_project_state(message):
        return ExpertRoute.CONVERSATION, "project_state"
    if _about_code(message):
        return ExpertRoute.CODING, "code_request"
    if _is_calculation(message):
        return ExpertRoute.STEM, "calculation"
    return None


_CODING_WORDS = re.compile(
    r"\b(?:algorithms?|recursion|software|python|javascript|typescript|sql|html|css|(?-i:React)|java|"
    r"api|code|coding|function|loop|debug|refactor|programming|compiler|database|unit tests?|"
    r"docker|git|server|browser|regex|json|fastapi|middleware)\b",
    re.IGNORECASE,
)
_STEM_WORDS = re.compile(
    r"\b(?:calculate|solve|equations?|formula|acceleration|physics|chemistry|biology|reactions?|"
    r"molar\w*|moles?|volt(?:age|s)?|ohms?|resistance|circuit|newton\w*|integrals?|derivatives?|"
    r"probability|wavelength|gravity|kinetic|photosynthesis|mitochondria|cells?|dna|enzymes?|"
    r"atoms?|molecules?|planets?|stars?|orbit|tectonic\w*|catalysts?|acids?|acidity|ph|"
    r"projectile|element|compound|light|gas|temperature|pressure|energy|mass|force|frequency|"
    r"velocity|speed|volume|slope|area|throughput)\b",
    re.IGNORECASE,
)


def weak_evidence(message: str) -> tuple[ExpertRoute, str] | None:
    """The subject the words lean towards. Only a tie-breaker."""
    coding = len({word.lower() for word in _CODING_WORDS.findall(message)})
    stem = len({word.lower() for word in _STEM_WORDS.findall(message)})
    if coding and coding >= stem:
        return ExpertRoute.CODING, "coding_words"
    if stem:
        return ExpertRoute.STEM, "stem_words"
    return None


def rule_route(message: str) -> tuple[ExpertRoute, str]:
    """The best guess from the words alone, with the name of the rule that made it."""
    return (
        strong_evidence(message)
        or weak_evidence(message)
        or (ExpertRoute.CONVERSATION, "default")
    )
