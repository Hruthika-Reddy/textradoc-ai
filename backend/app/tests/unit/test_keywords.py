"""Keyword query cleaning."""

from __future__ import annotations

from app.services.retrieval.keywords import MAX_TERMS, keyword_query


def test_drops_question_words_and_duplicates() -> None:
    assert keyword_query("What is the leave policy? What LEAVE do I get?") == "leave policy get"


def test_keeps_indic_words_whole() -> None:
    # Vowel signs (matras) must not split words.
    assert keyword_query("छुट्टी की नीति क्या है?") == "छुट्टी नीति"
    assert keyword_query("సెలవు విధానం ఏమిటి?") == "సెలవు విధానం"


def test_codes_numbers_and_limits() -> None:
    assert keyword_query("invoice XJ42 total 5000") == "invoice xj42 total 5000"
    assert keyword_query("?!") == ""
    many = " ".join(f"word{i}" for i in range(50))
    assert len(keyword_query(many).split()) == MAX_TERMS
