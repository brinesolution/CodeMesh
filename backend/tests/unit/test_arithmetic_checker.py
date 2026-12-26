"""A false alarm replaces a correct answer, so correct maths must never be flagged."""

import pytest

from app.validation.arithmetic import check_arithmetic

CORRECT = [
    "-3 + 5 = 2",
    "−3 + 5 = 2",
    "So -3 + 5 = 2.",
    "x = -3 + 5 = 2",
    "- 3 + 5 = 8",  # a bullet point
    "- -3 + 5 = 2",
    "* 3 + 5 = 8",
    "1. 3 + 5 = 8",
    "x + 2 + 3 = 10",
    "2x + 4 + 6 = 20",
    "y - 3 + 5 = 12",
    "(1 + 2) * 3 + 4 = 13",
    "2(3) + 4 = 10",
    "(2)(3) = 6",
    "√16 + 9 = 13",
    "sqrt(16) + 9 = 13",
    "sin(30) * 10 * 2 = 10",
    "5! + 3 = 123",
    "2/3 = 0.66",
    "2/3 = 0.67",
    "10 / 3 = 3 remainder 1",
    "7 / 2 = 3 1/2",
    "7 / 2 = 3 R 1",
    "5 - 8 = -3",
    "5 × -3 = -15",
    "5 - (-3) = 8",
    "20 / 5 = 4 m/s^2",
    "3 / 4 = 75%",
    "1,000 + 500 = 1,500",
    "1,00,000 + 5 = 1,00,005",
    "$5 + $3 = $8",
    "₹84,000 + ₹12,000 = ₹96,000",
    "3,5 + 1 = 4,5",
    "1/2 + 1/4 = 3/4",
    "1 1/2 + 3 = 4.5",
    "2 + 3 = 4 + 1",
    "2**3 = 8",
    "2^3 = 8",
    "5² + 3 = 28",
    "-3² = 9",
    "-3² = -9",
    "10^-2 = 0.01",
    "$12 \\times 4 = 48$",
    "$$\\frac{20}{5} = 4$$",
    "\\[ 6 \\cdot 7 = \\boxed{42} \\]",
    "$1{,}000 + 1 = 1{,}001$",
    "**12 x 4 = 48**",
    "| 3 + 4 = 7 |",
    "6.67 × 10^-11 × 6 × 10^24 = 4 × 10^14",
    "2 × 1.5e3 = 3000",
    "2:30 + 1 = 3:30",
    "Ratio 1:3 + 1 = 4",
    "1010 + 1010 = 10100 in binary",
    "9 + 5 = 2 (mod 12)",
    "7 + 1 = 10 in base 8",
    "Check: 2 + 3 = 6? No, so x is not 3.",
    "2 + 3 = 6 is false, so try again.",
    "50% × 200 = 100",
    "20% of 50 + 5 = 15",
    "6 / 2(1 + 2) = 9",
    "6 / 2(1 + 2) = 1",
    "299,792 × 1,000 = 300,000,000",
    "3 + 5 == 9",
    "if 2 + 2 >= 5",
    "Solve 2 + 3 = 8x",
    "3 + 4 = 7x",
    "2024-01-05 = 3",
    "```python\nx = 5 + 5 = 11\n```",
    "|3 - 5| + 1 = 3",
    "f(2) + 3 = 9",
    "a₁ + 3 + 4 = 9",
    "5 m + 3 + 2 = 10",
    "22 / 7 = 3.142857...",
]


@pytest.mark.parametrize("statement", CORRECT)
def test_correct_or_undecidable_statements_are_never_flagged(statement: str) -> None:
    assert check_arithmetic(statement).mismatches == ()


WRONG = [
    ("12 × 4 = 50", "48"),
    ("-3 + 5 = 8 is the sum", "2"),
    ("W = 6 x 7 = 40 J", "42"),
    ("Total: 1,000 + 500 = 1,600", "1500"),
    ("(1 + 2) * 3 = 7", "9"),
    ("5 - 8 = 3", "-3"),
    ("2(3) + 4 = 11", "10"),
    ("$12 \\times 4 = 50$", "48"),
    ("$\\frac{20}{5} = 5$", "4"),
    ("5² + 3 = 25", "28"),
    ("1. 3 + 5 = 9", "8"),
    ("- 3 + 5 = 9", "2"),
    ("**7 × 8 = 54**", "56"),
    ("2 / 3 = 0.76", "0.666667"),
    ("3 / 4 = 80%", "0.75"),
    ("(3 + 4 = 8)", "7"),
    ("₹84,000 + ₹12,000 = ₹97,000", "96000"),
    ("So 9.81 × 2 = 18.62 m/s", "19.62"),
]


@pytest.mark.parametrize(("statement", "computed"), WRONG)
def test_clear_mistakes_are_still_flagged(statement: str, computed: str) -> None:
    mismatches = check_arithmetic(statement).mismatches
    assert len(mismatches) == 1
    assert f"computed {computed}" in mismatches[0]


def test_long_input_is_checked_quickly() -> None:
    assert check_arithmetic("1 + 1 = 2, " * 5000).checked == 5000
    assert check_arithmetic("(" * 20000 + "1 + 1 = 3").mismatches != ()
    check_arithmetic("1 + " * 20000 + "1 = 3")
