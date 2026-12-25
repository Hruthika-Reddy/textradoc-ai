"""Insight validation, text sampling and prompts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.db.models import InsightKind
from app.schemas.insights import MindMap, Quiz
from app.services.generation.insight_prompts import (
    STUDY_SYSTEMS,
    overview_messages,
    study_messages,
)
from app.services.insights import select_text


def test_select_text_keeps_short_documents_whole() -> None:
    assert select_text(["a b", "c d"], 100) == "a b\n\nc d"


def test_select_text_samples_long_documents() -> None:
    sections = [f"section{i} " + "word " * 50 for i in range(40)]
    text = select_text(sections, 400)
    assert "section0" in text and "[...]" in text
    assert len(text.split()) < 600


def test_select_text_truncates_one_huge_section() -> None:
    text = select_text(["word " * 5000], 100)
    assert 0 < len(text.split()) <= 200


def test_quiz_answer_must_be_an_option() -> None:
    with pytest.raises(ValidationError):
        Quiz.model_validate(
            {"questions": [{"question": "Q", "options": ["a", "b"], "answer_index": 2}]}
        )


def test_mind_map_depth_is_pruned() -> None:
    deep = {
        "title": "1",
        "children": [
            {
                "title": "2",
                "children": [
                    {"title": "3", "children": [{"title": "4", "children": [{"title": "5"}]}]}
                ],
            }
        ],
    }
    tree = MindMap.model_validate({"root": deep}).root
    assert tree.children[0].children[0].children[0].children == []


def test_insight_prompts_follow_the_document_language_and_keep_valid_json() -> None:
    for kind in InsightKind:
        if kind in STUDY_SYSTEMS:
            system = study_messages(kind, "Doc", "Text")[0].content
            assert "in the language of the document" in " ".join(system.split())
            assert "{{" not in system.split("Format:")[0] and '{"' in system
    assert '{"summary"' in overview_messages("Doc", "Text")[0].content
