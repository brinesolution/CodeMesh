"""Deterministic consistency check for plain-number arithmetic statements in a model answer.

Finds statements such as ``12 x 4 = 48`` or ``-3 + 5 = 2`` and recomputes them with a tiny
whitelisted evaluator (no ``eval``). A failed check can replace the answer, so a false alarm is far
worse than a missed mistake: a statement is only judged when it is clear where it starts and ends,
and it is only flagged when every sensible reading of it is wrong. Algebra, units, functions,
other number bases and prose are left alone.
"""

import ast
import operator
import re
from dataclasses import dataclass

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_MAX_EXPONENT = 12
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")

_NUMBER = r"\d{1,3}(?:,\d{2,3})*,\d{3}(?![\d,])(?:\.\d+)?|\d+(?:\.\d+)?|(?<![\d.])\.\d+"
_TOKEN = re.compile(
    rf"(?P<number>(?:{_NUMBER})(?:[eE][+-]?\d+)?(?![\d.]*\d))"
    r"|(?P<word>[^\W\d_]+(?:['’][^\W\d_]+)?|\\[a-zA-Z]+)"
    r"|(?P<compare>[<>!=:≤≥≠≈]=+|=>|≤|≥|≠|≈)"
    r"|(?P<equals>=)"
    r"|(?P<op>[-+*/^×÷·⋅∙−–])"
    r"|(?P<paren>[()])"
    r"|(?P<other>\S)"
)
# Words that introduce a calculation without being part of it ("so 3 + 4 = 7").
_CONNECTIVES = frozenset(
    "so then and thus therefore hence is gives give get gets have has now where since because "
    "that means or but first next finally also compute calculate which yields".split()
)
_PLAIN_OPERATOR = str.maketrans({"×": "*", "·": "*", "⋅": "*", "∙": "*", "÷": "/", "−": "-"})
# The rest of the line casts doubt on the statement: the answer itself says it is not true.
_DOUBT = re.compile(
    r"^[^\n]{0,60}?(?:\?|≠|✗|❌|\b(?:false|incorrect|wrong|not|no|isn't|doesn't|contradict\w*|"
    r"approx\w*|round\w*|roughly|about|remainder|rem|r)\b)",
    re.IGNORECASE,
)
_OTHER_ARITHMETIC = re.compile(
    r"\b(?:binary|octal|hex(?:adecimal)?|base[- ]?\d+|mod(?:ulo|ular)?|xor|clock)\b", re.IGNORECASE
)
_LIST_MARKER = re.compile(r"^\s*(?:[*•+>]|\d+[.)]|#+)\s+")


@dataclass(frozen=True)
class ArithmeticReport:
    checked: int
    mismatches: tuple[str, ...]


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    start: int
    end: int


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_evaluate(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
            raise ValueError("exponent too large")
        result = _OPS[type(node.op)](left, right)
        if isinstance(result, complex):
            raise ValueError("not a real number")
        return result
    raise ValueError("unsupported expression")


def _plain(text: str) -> str:
    """Rewrite Markdown emphasis, currency signs and common LaTeX as plain arithmetic."""
    text = re.sub(r"```\w+[ \t]*\n.*?(?:```|\Z)", "\n", text, flags=re.S)  # real code, not working
    text = re.sub(r"(?<=[\d)])\s*\*\*\s*(?=[\d(-])", "^", text)  # 2**3 is a power, **bold** is not
    text = re.sub(r"\*\*|__|`|\\[()\[\]]|\\(?:left|right|displaystyle)\b|\$|[₹€£¥&]", "", text)
    text = text.replace("\\\\", "\n").replace("{,}", ",")
    text = re.sub(r"\\[,;:! ]", "", text)
    text = re.sub(r"\\boxed\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\(?:times|cdot)\b", "×", text).replace("\\div", "÷")
    text = re.sub(r"\\(?:implies|Rightarrow|therefore|quad|qquad)\b|⇒|→|∴", "; ", text)
    text = re.sub(r"\\d?frac\{(-?[\d.]+)\}\{(-?[\d.]+)\}", r"(\1/\2)", text)
    text = re.sub(r"\^\{(-?\d+)\}", r"^\1", text)
    return re.sub(
        r"(?<=[\d)])([⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)", lambda m: "^" + m.group(1).translate(_SUPERSCRIPTS), text
    )


def _tokens(line: str) -> list[_Token]:
    result: list[_Token] = []
    for match in _TOKEN.finditer(line):
        kind, text = str(match.lastgroup), match.group()
        # A lone "x" between spaced numbers is multiplication; in "3x" or "x + 2" it is a variable.
        if kind == "word" and text in "xX" and re.search(r"[\d)]\s+$", line[: match.start()]):
            if re.match(r"\s+[-\d(.]", line[match.end() :]):
                kind, text = "op", "×"
        result.append(_Token(kind, text, match.start(), match.end()))
    return result


def _expression_before(line: str, tokens: list[_Token], equals: int) -> list[_Token] | None:
    """The complete expression left of ``=``, or None when its start is not certain."""
    start, depth = equals, 0
    while start > 0 and tokens[start - 1].kind in {"number", "op", "paren"}:
        token = tokens[start - 1]
        if token.text == ")":
            depth += 1
        elif token.text == "(":
            if depth == 0:
                return tokens[start:equals]  # "(3 + 4 = 7)": the bracket opens the statement
            depth -= 1
        start -= 1
    if depth or start == equals:
        return None
    run = tokens[start:equals]
    if start == 0:
        return run
    before = tokens[start - 1]
    spaced = line[before.end : run[0].start] != ""
    if before.kind == "equals" or (before.kind == "word" and before.text.lower() in _CONNECTIVES):
        return run
    # "Total: 3 + 4", "x = 2, 3 + 4" and "| 3 + 4" start a statement; "1:3", "2,5" and "x |" do not.
    return run if spaced and before.text in {",", ":", ";", ".", "|", "—", '"', "“"} else None


def _readings(line: str, run: list[_Token]) -> list[float]:
    """Every value the expression can sensibly mean; empty when it is not plain arithmetic."""
    parts: list[str] = []
    divided = False
    for index, token in enumerate(run):
        text = token.text.translate(_PLAIN_OPERATOR).replace("–", "-")
        previous = run[index - 1] if index else None
        if token.kind == "number":
            text = text.replace(",", "")
            if re.match(r"0\d", text) or (previous and previous.text[-1] in "0123456789)"):
                return []  # a date, a code or a mixed number such as "1 1/2"
        elif text == "(" and previous and (previous.kind == "number" or previous.text == ")"):
            if divided:
                return []  # 6 / 2(1 + 2) has two accepted answers
            text = "*("
        divided = divided or text == "/"
        parts.append("**" if text == "^" else text)
    source = " ".join(parts)
    if source.count("**") > 1 and re.search(r"\*\* -? ?[\d.]+ \*\*", source):
        return []  # stacked powers are written with two different conventions
    if not re.search(r"[\d)] +(?:\*\*|[-+*/])", source):
        return []  # a single number is not a calculation
    candidates = [source]
    if parts[0] == "-":
        if re.match(r"- [\d.]+ \*\*", source):
            candidates.append(re.sub(r"^- ([\d.]+)", r"(- \1)", source))  # -3² read as (-3)²
        if not line[: run[0].start].strip() and line[run[0].end : run[0].end + 1].isspace():
            candidates.append(source[1:].strip())  # "- 3 + 5 = 8" is a bullet, not minus three
    values: list[float] = []
    for candidate in candidates:
        try:
            values.append(_evaluate(ast.parse(candidate, mode="eval")))
        except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError):
            return []
    return values


def _stated_values(stated: str, rest: str) -> list[tuple[float, float]]:
    """(value, size of its last written digit) for each sensible reading of the result."""
    mantissa, _, exponent = stated.replace(",", "").lower().partition("e")
    decimals = len(mantissa.split(".", 1)[1]) if "." in mantissa else 0
    unit = 10.0 ** (int(exponent or 0) - decimals)
    value = float(stated.replace(",", ""))
    if re.match(r"\s*%", rest):
        return [(value, unit), (value / 100, unit / 100)]  # 3 / 4 = 75%
    return [(value, unit)]


def _matches(expected: float, value: float, unit: float, stated: str) -> bool:
    difference = abs(expected - value)
    rounding = 1e-9 * max(1.0, abs(expected))
    if difference <= unit / 2 + rounding:
        return True
    if expected != round(expected) and difference < unit + rounding:
        return True  # cut off instead of rounded: 2 / 3 = 0.66
    zeros = len(stated.replace(",", "")) - len(stated.replace(",", "").rstrip("0"))
    return "." not in stated and zeros >= 3 and difference <= 0.5 * 10**zeros


def check_arithmetic(text: str) -> ArithmeticReport:
    checked = 0
    mismatches: list[str] = []
    for raw_line in _plain(text).split("\n"):
        if "=" not in raw_line or _OTHER_ARITHMETIC.search(raw_line):
            continue
        marker = _LIST_MARKER.match(raw_line)
        line = raw_line[marker.end() :] if marker else raw_line
        tokens = _tokens(line)
        for index, token in enumerate(tokens):
            if token.kind != "equals" or index + 1 >= len(tokens):
                continue
            run = _expression_before(line, tokens, index)
            result_at = index + 1
            sign = ""
            if tokens[result_at].text in {"-", "−", "–", "+"} and result_at + 1 < len(tokens):
                sign = "" if tokens[result_at].text == "+" else "-"
                result_at += 1
            result = tokens[result_at]
            if not run or result.kind != "number":
                continue
            rest = line[result.end :]
            following = tokens[result_at + 1] if result_at + 1 < len(tokens) else None
            if following and (
                following.kind in {"op", "number"}
                or (following.text == "(" and re.match(r"\s*\((?:\s*-?\d|$)|\(", rest))
                or re.match(r"[,.:]\d|\s*(?:[xyznπθ]\b|√)|[a-zA-Z]\b", rest)
                and not re.match(r"[mNJWVAKCFgsL]\b", rest)
            ):
                continue  # the right side goes on: "= 2 + 5", "= 8x", "= 3 1/2", "= 3:30"
            if _DOUBT.match(rest):
                continue
            values = _readings(line, run)
            if not values:
                continue
            checked += 1
            stated = sign + result.text
            if any(
                _matches(expected, value, unit, result.text)
                for expected in values
                for value, unit in _stated_values(stated, rest)
            ):
                continue
            shown = line[run[0].start : run[-1].end].strip()
            mismatches.append(f"{shown} = {stated} (computed {values[0]:.6g})")
    return ArithmeticReport(checked, tuple(mismatches[:3]))
