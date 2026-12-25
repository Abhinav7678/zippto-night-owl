"""A deterministic question menu, never an unrestricted SQL or LLM interface."""
import re
from pathlib import Path

from .sql_answers import execute_answers

QUESTIONS = {
    1: "How many delivered orders remain after cleaning?",
    2: "What is net GMV by city since launch?",
    3: "What share of orders are night orders?",
    4: "What is night versus day AOV?",
    5: "What is night versus day on-time percentage?",
    6: "What is night versus day contribution margin per order?",
    7: "Which city has the worst night margin?",
    8: "What is the night repeat rate?",
    9: "What is night versus day refund rate?",
    10: "How many duplicate rows were removed?",
    11: "How many raw rows have UTC timestamps?",
    12: "What is the free-delivery night frequency lift?",
}


class UnsupportedQuestion(ValueError):
    pass


def resolve_question(text: str) -> int:
    normalized = " ".join(text.strip().casefold().split())
    match = re.fullmatch(r"q\s*(1[0-2]|[1-9])", normalized)
    if match:
        return int(match.group(1))
    for number, question in QUESTIONS.items():
        if normalized.rstrip("?") == question.casefold().rstrip("?"):
            return number
    raise UnsupportedQuestion(
        "Unsupported question. Select a question below, type Q1-Q12, or copy its "
        "exact wording. Custom filters, SQL, instructions and follow-up questions "
        "are not supported; no query was run."
    )


def answer_question(text: str, data_dir: Path) -> dict:
    number = resolve_question(text)
    result = execute_answers(data_dir, question_number=number)[0]
    scope = (
        "All 16 weeks; cleaned, non-test delivered orders."
        if number == 1 else
        "Raw-event quality audit, before delivered-order filtering."
        if number in (10, 11) else
        "Since launch, 28 September-22 November 2026; all four cities and weeks. "
        "Night is 00:00 inclusive-04:00 exclusive IST. Outcomes use delivered orders."
    )
    caveat = ""
    if number in (6, 7):
        caveat = (
            "Uses the supplied cost-sheet formula and full store-night costs. "
            "Refund alternatives are in Unit economics. Contribution is not net profit."
        )
    elif number == 12:
        caveat = (
            "Denominator includes every assigned user, including non-purchasers. "
            "More orders do not imply more profit; see Experiment for CIs and margin."
        )
    return {**result, "question": QUESTIONS[number], "scope": scope, "caveat": caveat}
