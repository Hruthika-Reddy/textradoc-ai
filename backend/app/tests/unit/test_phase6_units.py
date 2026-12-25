"""Rate limiting, the semantic answer cache and chat export (no external services)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest

from app.core.errors import RateLimitedError
from app.core.rates import Rate, parse_rate
from app.db.models import Message, MessageRole
from app.services.answer_cache import (
    AnswerCache,
    CachedAnswer,
    cosine,
    namespace,
    replay_chunks,
)
from app.services.chat_export import export_filename, thread_markdown
from app.services.rate_limit import RateLimiter
from app.services.retrieval.scope import SearchScope
from app.tests.fakes import FakeRedis

# -- rates -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [("20/minute", Rate(20, 60)), (" 5 / hour ", Rate(5, 3600)), ("1/second", Rate(1, 1))],
)
def test_parse_rate(text: str, expected: Rate) -> None:
    assert parse_rate(text) == expected


@pytest.mark.parametrize("text", ["20", "20/minutes", "x/minute", "0/minute", "-1/day"])
def test_parse_rate_rejects_bad_values(text: str) -> None:
    with pytest.raises(ValueError):
        parse_rate(text)


# -- rate limiter --------------------------------------------------------------------------


async def test_limiter_allows_up_to_the_limit_then_reports_retry_after() -> None:
    limiter = RateLimiter(FakeRedis())
    rate = Rate(3, 60)
    now = 1_000_010.0  # the 60 s window runs from 999_960 to 1_000_020: 10 s left
    assert [await limiter.hit("ask", "u1", rate, now=now) for _ in range(3)] == [2, 1, 0]
    with pytest.raises(RateLimitedError) as caught:
        await limiter.hit("ask", "u1", rate, now=now)
    assert caught.value.retry_after == 10
    assert caught.value.headers == {"Retry-After": "10"}
    # Other users and buckets have their own counters; the next window starts afresh.
    assert await limiter.hit("ask", "u2", rate, now=now) == 2
    assert await limiter.hit("upload", "u1", rate, now=now) == 2
    assert await limiter.hit("ask", "u1", rate, now=now + 60) == 2


async def test_limiter_fails_open_and_can_be_disabled() -> None:
    rate = Rate(1, 60)
    broken = RateLimiter(FakeRedis(fail=True))
    for _ in range(5):
        await broken.hit("ask", "u", rate)
    disabled = RateLimiter(FakeRedis(), enabled=False)
    for _ in range(5):
        await disabled.hit("ask", "u", rate)
    assert await RateLimiter(None).hit("ask", "u", rate) == 1


# -- answer cache ------------------------------------------------------------------------------


def _scope(**overrides: object) -> SearchScope:
    values: dict[str, object] = {"workspace_id": uuid.UUID(int=1), "user_id": uuid.UUID(int=2)}
    values.update(overrides)
    return SearchScope(**values)  # type: ignore[arg-type]


def _answer(text: str = "Twenty days [1].") -> CachedAnswer:
    return CachedAnswer(
        question="How many days of leave?",
        content=text,
        citations=[{"index": 1, "chunk_id": str(uuid.UUID(int=9))}],
        route="rag",
        language="en",
        groundedness_score=1.0,
        source_message_id=str(uuid.UUID(int=7)),
    )


def test_cosine() -> None:
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([], []) == 0.0
    assert cosine([1, 0], [1, 0, 0]) == 0.0


def test_namespace_changes_with_everything_that_changes_the_answer() -> None:
    base = namespace(_scope(), "3:2026-12-10", "en")
    assert base == namespace(_scope(user_id=uuid.UUID(int=99)), "3:2026-12-10", "en")
    others = {
        namespace(_scope(), "4:2026-12-10", "en"),  # a document was added
        namespace(_scope(), "3:2026-12-10", "te"),  # another reply language
        namespace(_scope(document_ids=(uuid.UUID(int=5),)), "3:2026-12-10", "en"),
        namespace(_scope(workspace_id=uuid.UUID(int=3)), "3:2026-12-10", "en"),
    }
    assert base not in others and len(others) == 4


async def test_cache_returns_the_closest_answer_above_the_threshold() -> None:
    redis = FakeRedis()
    cache = AnswerCache(redis, similarity=0.9, max_entries=2)
    await cache.store("k", [1.0, 0.0], _answer("first"))
    await cache.store("k", [0.96, 0.28], _answer("second"))
    hit = await cache.lookup("k", [1.0, 0.01])
    assert hit is not None and hit.answer.content == "first"
    assert hit.similarity == pytest.approx(1.0, abs=1e-3)
    assert await cache.lookup("k", [0.0, 1.0]) is None  # too different
    assert await cache.lookup("other", [1.0, 0.0]) is None  # other namespace
    # Capped at max_entries, newest first.
    await cache.store("k", [0.0, 1.0], _answer("third"))
    assert len(redis.lists["k"]) == 2
    assert json.loads(redis.lists["k"][0])["a"]["content"] == "third"


async def test_cache_ignores_corrupt_entries_and_redis_outages() -> None:
    redis = FakeRedis()
    redis.lists["k"] = ["not json", json.dumps({"v": [1.0, 0.0], "a": {"unexpected": 1}})]
    cache = AnswerCache(redis)
    assert await cache.lookup("k", [1.0, 0.0]) is None
    redis.fail = True
    assert await cache.lookup("k", [1.0, 0.0]) is None
    await cache.store("k", [1.0, 0.0], _answer())  # must not raise
    assert AnswerCache(None).enabled is False


def test_replay_chunks_rebuild_the_text() -> None:
    text = "x" * 130
    assert "".join(replay_chunks(text)) == text
    assert replay_chunks("") == [""]


# -- chat export -------------------------------------------------------------------------------


def _message(role: MessageRole, content: str, **kwargs: object) -> Message:
    return Message(thread_id=uuid.UUID(int=1), role=role, content=content, **kwargs)


def test_thread_markdown_lists_questions_answers_and_sources() -> None:
    messages = [
        _message(MessageRole.USER, "How many days of leave?"),
        _message(
            MessageRole.ASSISTANT,
            "Twenty days [1].",
            groundedness_score=1.0,
            meta={},
            citations=[
                {
                    "index": 1,
                    "document_title": "Handbook",
                    "page": 3,
                    "page_end": 4,
                    "heading_path": ["Leave"],
                }
            ],
        ),
        _message(MessageRole.USER, "And sick leave?"),
        _message(MessageRole.ASSISTANT, "I couldn't find this.", meta={"not_found": True}),
    ]
    text = thread_markdown("Leave", messages, exported_at=datetime(2026, 12, 10, 9, 30, tzinfo=UTC))
    assert text.startswith("# Leave\n")
    assert "2026-12-10 09:30" in text
    assert "## Question\n\nHow many days of leave?" in text
    assert "- [1] Handbook, pp. 3-4 — Leave" in text
    assert "_Groundedness: 100%_" in text
    assert text.count("**Sources**") == 1


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Leave policy: days?", "Leave-policy-days.md"),
        ("సెలవు విధానం", "సెలవు-విధానం.md"),
        ("***", "chat.md"),
    ],
)
def test_export_filename(title: str, expected: str) -> None:
    assert export_filename(title) == expected


def test_text_log_lines_include_extra_fields() -> None:
    import logging

    from app.core.logging import TextFormatter

    record = logging.LogRecord("app.x", logging.INFO, __file__, 1, "invitation sent", None, None)
    record.request_id = "abc"
    record.invite_url = "http://localhost:5173/invite?token=t"
    line = TextFormatter().format(record)
    assert "[abc] app.x: invitation sent" in line
    assert "invite_url=http://localhost:5173/invite?token=t" in line
