"""Pure helpers behind practice tests and progress."""

from __future__ import annotations

import random
from datetime import date

from app.schemas.study import GeneratedQuestion
from app.services.study import card_key, parse_questions, shuffle_options, streak

GOOD = {"question": "What is 2+2?", "options": ["4", "3", "5", "6"], "answer_index": 0}


def test_parse_questions_drops_invalid_and_repeated() -> None:
    raw = {
        "questions": [
            GOOD,
            {**GOOD, "question": "what is  2+2?"},  # repeat
            {**GOOD, "question": "Bad?", "options": ["a", "b"]},  # too few options
            {**GOOD, "question": "Same options?", "options": ["a", "A", "b", "c"]},
            {**GOOD, "question": "Out of range?", "answer_index": 7},
            {**GOOD, "question": "Second?"},
        ]
    }
    assert [q.question for q in parse_questions(raw, 10)] == ["What is 2+2?", "Second?"]
    assert len(parse_questions(raw, 1)) == 1
    assert parse_questions({"questions": "nope"}, 5) == []


def test_shuffle_keeps_the_right_answer() -> None:
    question = GeneratedQuestion.model_validate(GOOD)
    rng = random.Random(3)  # noqa: S311 - test seed
    for _ in range(20):
        shuffled = shuffle_options(question, rng)
        assert shuffled.options[shuffled.answer_index] == "4"
        assert sorted(shuffled.options) == sorted(question.options)


def test_streak_counts_back_from_today_or_yesterday() -> None:
    today = date(2026, 12, 12)
    days = {date(2026, 12, 11), date(2026, 12, 10), date(2026, 12, 8)}
    assert streak(days, today) == 2
    assert streak(days | {today}, today) == 3
    assert streak({date(2026, 12, 1)}, today) == 0


def test_card_key_ignores_case_and_spacing() -> None:
    assert card_key("Cell  Wall") == card_key("cell wall")
    assert card_key("Cell wall") != card_key("Cell membrane")
