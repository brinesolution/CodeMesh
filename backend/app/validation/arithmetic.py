"""Deterministic consistency check for plain-number arithmetic statements in a model answer.

Finds statements such as ``12 x 4 = 48`` or ``20 / 5 = 4`` and recomputes them with a tiny
whitelisted evaluator (no ``eval``). Only literal numbers and ``+ - * / ^`` are understood, so
algebra, units and prose are never second-guessed.
"""

import ast
import operator
import re
from dataclasses import dataclass

_NUMBER = r"\d+(?:\.\d+)?"
# An operator between two literal numbers; a bare "x" only counts when spaced ("12 x 4"), so hex
# literals such as 0x10 are never read as multiplication.
_SEPARATOR = r"(?:\s*[-+*/×÷^]\s*|\s+x\s+)"
_STATEMENT = re.compile(
    rf"(?<![\w.^])(?P<expr>{_NUMBER}(?:{_SEPARATOR}{_NUMBER})+)\s*=\s*"
    rf"(?P<result>-?{_NUMBER})"
    # not a longer number, not the start of a longer expression ("3 + 4 = 2 + 5"), not an exponent
    rf"(?!\d|\.\d|{_SEPARATOR}\d|\s*[a-zA-Z]+\s*\^)"
)
_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_MAX_EXPONENT = 12


@dataclass(frozen=True)
class ArithmeticReport:
    checked: int
    mismatches: tuple[str, ...]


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
        return _OPS[type(node.op)](left, right)
    raise ValueError("unsupported expression")


def _normalize(expression: str) -> str:
    expression = expression.replace("×", "*").replace("÷", "/").replace("^", "**")
    return re.sub(r"\s+x\s+", "*", expression)


def _decimals(text: str) -> int:
    return len(text.split(".", 1)[1]) if "." in text else 0


def check_arithmetic(text: str) -> ArithmeticReport:
    checked = 0
    mismatches: list[str] = []
    for match in _STATEMENT.finditer(text):
        expression, stated = match.group("expr"), match.group("result")
        try:
            expected = _evaluate(ast.parse(_normalize(expression), mode="eval"))
        except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError):
            continue
        checked += 1
        # A stated value is correct if it matches when rounded to the precision it was written in.
        tolerance = 0.5 * 10 ** -_decimals(stated) + 1e-9
        if abs(expected - float(stated)) > tolerance:
            shown = f"{expected:.6g}"
            mismatches.append(f"{expression.strip()} = {stated} (computed {shown})")
    return ArithmeticReport(checked, tuple(mismatches[:3]))
