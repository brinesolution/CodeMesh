import ast
import re

from app.validation.base import ValidationResult

PYTHON_BLOCK = re.compile(r"```(?:python3?|py)\s*(.*?)```", re.IGNORECASE | re.DOTALL)


def validate_python_response(text: str) -> ValidationResult:
    blocks = PYTHON_BLOCK.findall(text)
    if not blocks:
        return ValidationResult("python_syntax", "not_applicable", "No fenced Python block found.")
    for block in blocks:
        try:
            ast.parse(block)
        except SyntaxError as exc:
            where = f" on line {exc.lineno}" if exc.lineno else ""
            reason = f": {exc.msg}" if exc.msg else ""
            return ValidationResult(
                "python_syntax", "invalid", f"Python syntax error{where}{reason}."
            )
        except (ValueError, RecursionError):
            return ValidationResult(
                "python_syntax", "invalid", "Python block could not be parsed."
            )
    return ValidationResult("python_syntax", "valid", "Python syntax is valid.")
