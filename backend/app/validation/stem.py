import re

from app.validation.arithmetic import check_arithmetic
from app.validation.base import ValidationResult


def validate_stem_response(prompt: str, response: str) -> ValidationResult:
    """Deterministic checks only: recompute stated arithmetic and the simple force/mass case."""
    arithmetic = check_arithmetic(response)
    if arithmetic.mismatches:
        return ValidationResult(
            "stem_check",
            "invalid",
            "Arithmetic does not add up: " + "; ".join(arithmetic.mismatches) + ".",
        )

    match = re.search(r"(\d+(?:\.\d+)?)\s*\s*kg.*?(\d+(?:\.\d+)?)\s*\s*N", prompt, re.I | re.S)
    if match:
        mass, force = map(float, match.groups())
        expected = force / mass if mass else None
        if expected is not None:
            answer_matches = re.findall(
                r"(?:=|is|equals)\s*(\d+(?:\.\d+)?)\s*(?:m/s\^?2|m/s²)?", response, re.I
            )
            if answer_matches and abs(float(answer_matches[-1]) - expected) < 1e-6:
                return ValidationResult("stem_check", "valid", "Simple force/mass result matches.")

    if arithmetic.checked:
        count = arithmetic.checked
        return ValidationResult(
            "stem_check",
            "valid",
            f"{count} stated calculation{'s' if count != 1 else ''} recomputed and consistent.",
        )
    return ValidationResult(
        "stem_check", "not_applicable", "No checkable arithmetic statement found."
    )
