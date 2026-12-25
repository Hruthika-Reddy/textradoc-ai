"""Deterministic stand-ins for models and infrastructure (no downloads, no network)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

from app.db.models.document import EMBEDDING_DIM
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.llm_providers.base import (
    ChatMessage,
    Completion,
    GenerationOptions,
    LLMError,
    StreamEvent,
    Usage,
    collect,
)
from app.services.progress import ProgressEvent
from app.services.retrieval.keywords import keyword_query


def content_words(text: str) -> set[str]:
    """Lower-cased words minus stopwords (and a crude plural strip)."""
    return {w.rstrip("s") if len(w) > 3 else w for w in keyword_query(text).split()}


class BagOfWordsEmbedder:
    """Hashed bag of words: cosine similarity tracks shared vocabulary."""

    name = "test-bow"
    dimension = EMBEDDING_DIM

    @staticmethod
    def vector(text: str) -> list[float]:
        values = [0.0] * EMBEDDING_DIM
        values[0] = 0.05  # never a zero vector
        for word in content_words(text):
            index = 1 + int(hashlib.sha1(word.encode()).hexdigest(), 16) % (EMBEDDING_DIM - 1)  # noqa: S324
            values[index] += 1.0
        norm = math.sqrt(sum(v * v for v in values))
        return [v / norm for v in values]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.vector(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self.vector(text)


class OverlapReranker:
    """Share of the query's content words found in the passage."""

    name = "test-overlap"

    async def score(self, query: str, passages: Sequence[str]) -> list[float]:
        wanted = content_words(query)
        if not wanted:
            return [0.0 for _ in passages]
        return [len(wanted & content_words(p)) / len(wanted) for p in passages]


_SOURCE = re.compile(r'<source id="(\d+)"[^\n]*>\n(.*?)\n</source>', re.DOTALL)


@dataclass
class ScriptedLLM:
    """Answers from the first source and judges everything supported.

    ``answer`` overrides the generated answer; ``fail`` makes every call fail;
    ``calls`` records the system prompts seen (to assert which steps ran).
    ``route``/``sub_questions``/``table_query`` script the router, multi-hop
    decomposition and table planner.
    """

    answer: str | None = None
    fail: bool = False
    supported: bool = True
    route: str = "rag"
    route_documents: list[str] = field(default_factory=list)
    sub_questions: list[str] = field(default_factory=list)
    table_query: dict[str, object] | None = None
    calls: list[str] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)  # final-answer user prompts
    name: str = "fake"
    model: str = "fake-model"

    def _respond(self, messages: Sequence[ChatMessage], options: GenerationOptions) -> str:
        system = next((m.content for m in messages if m.role == "system"), "")
        user = messages[-1].content
        self.calls.append(system[:40])
        if not options.json_mode:
            if system.startswith("Summarise this part"):
                return "- " + user.split(chr(10))[1][:200]
            self.prompts.append(user)
            if self.answer is not None:
                return self.answer
            match = _SOURCE.search(user)
            if match is None:
                return "I couldn't find this in your documents."
            first = match.group(2).strip().split("\n")[-1]
            return f"{first} [{match.group(1)}]"
        if system.startswith("Rewrite"):
            latest = user.rsplit("Latest question:", 1)[-1].strip()
            return json.dumps({"question": f"{latest} (about paid leave)"})
        if system.startswith("Write"):
            return json.dumps({"queries": ["annual leave days", "vacation allowance"]})
        if system.startswith("The user's question could not be answered"):
            return json.dumps({"questions": ["How many days of paid leave do employees get?"]})
        if system.startswith("You route"):
            return json.dumps(
                {
                    "route": self.route,
                    "documents": self.route_documents,
                    "sub_questions": self.sub_questions,
                }
            )
        if system.startswith("Split the question"):
            return json.dumps({"sub_questions": self.sub_questions})
        if system.startswith("You turn a question into a query"):
            return json.dumps(self.table_query or {"table": 1})
        if system.startswith("Analyse the document"):
            return json.dumps(
                {
                    "summary": "An overview of the document.",
                    "topics": [{"name": "Leave", "description": "Paid leave rules."}],
                    "entities": [{"name": "Security team", "type": "organization"}],
                    "suggested_questions": ["How many days of paid leave are there?"],
                }
            )
        if system.startswith("Make a practice test"):
            count = int(re.search(r"exactly (\d+)", system).group(1))  # type: ignore[union-attr]
            return json.dumps(
                {
                    "questions": [
                        {
                            "question": f"Question {i}?",
                            "options": [f"Right {i}", f"Wrong a{i}", f"Wrong b{i}", f"Wrong c{i}"],
                            "answer_index": 0,
                            "explanation": f"Because of fact {i}.",
                            "topic": "Topic A" if i % 2 == 0 else "Topic B",
                            "source": 1,
                        }
                        for i in range(count)
                    ]
                }
            )
        if system.startswith("Create 10-20 recap cards"):
            return json.dumps({"cards": [{"front": "Paid leave?", "back": "Twenty days."}]})
        sentences = re.findall(r"^\d+\. ", user, re.MULTILINE)
        return json.dumps(
            {
                "verdicts": [
                    {"sentence": i, "supported": self.supported}
                    for i in range(1, len(sentences) + 1)
                ]
            }
        )

    async def stream(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        if self.fail:
            raise LLMError("fake provider is down", retryable=True)
        text = self._respond(messages, options)
        for i in range(0, len(text), 12):
            yield StreamEvent(text=text[i : i + 12])
        yield StreamEvent(usage=Usage(self.name, self.model, tokens_in=100, tokens_out=20))

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        return await collect(self.stream(messages, options))


class _Subscription:
    def __init__(self, broker: InMemoryBroker, workspace_id: uuid.UUID) -> None:
        self.broker, self.workspace_id = broker, workspace_id
        self.queue: asyncio.Queue[ProgressEvent | None] = asyncio.Queue()

    async def start(self) -> None:
        self.broker.subscribers.append(self)

    async def events(self) -> AsyncIterator[ProgressEvent]:
        while (event := await self.queue.get()) is not None:
            yield event

    async def close(self) -> None:
        if self in self.broker.subscribers:
            self.broker.subscribers.remove(self)


class InMemoryBroker:
    """Progress pub/sub inside one process."""

    def __init__(self) -> None:
        self.published: list[ProgressEvent] = []
        self.subscribers: list[_Subscription] = []

    async def publish(self, event: ProgressEvent) -> None:
        self.published.append(event)
        for sub in self.subscribers:
            if sub.workspace_id == event.workspace_id:
                sub.queue.put_nowait(event)

    def subscribe(self, workspace_id: uuid.UUID) -> _Subscription:
        return _Subscription(self, workspace_id)


class InlineQueue:
    """Collects ingestion jobs; ``drain`` runs them through the real pipeline."""

    def __init__(self) -> None:
        self.pending: list[uuid.UUID] = []
        self.pipeline: IngestionPipeline | None = None

    async def enqueue(self, document_id: uuid.UUID) -> None:
        self.pending.append(document_id)

    async def drain(self) -> None:
        assert self.pipeline is not None
        while self.pending:
            await self.pipeline.run(self.pending.pop(0))


@dataclass
class FakeTranscriber:
    """Returns a fixed transcript and records the audio it was given."""

    text: str = "How many days of paid leave do employees receive?"
    received: list[int] = field(default_factory=list)

    async def transcribe(self, audio: bytes) -> object:
        from app.services.speech import Transcript

        self.received.append(len(audio))
        return Transcript(self.text, "en", 0.99, 2.5)


class FakeRedis:
    """The few Redis list/counter commands the limiter and answer cache use."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.counters: dict[str, int] = {}
        self.lists: dict[str, list[str]] = {}
        self.ttls: dict[str, int] = {}

    def pipeline(self, transaction: bool = True) -> _FakePipeline:
        return _FakePipeline(self)

    async def lrange(self, name: str, start: int, end: int) -> list[str]:
        if self.fail:
            raise ConnectionError("redis is down")
        items = self.lists.get(name, [])
        return items[start : None if end == -1 else end + 1]


class _FakePipeline:
    def __init__(self, redis: FakeRedis) -> None:
        self.redis = redis
        self.ops: list[tuple[str, tuple[object, ...]]] = []

    def incr(self, name: str) -> None:
        self.ops.append(("incr", (name,)))

    def expire(self, name: str, time: int) -> None:
        self.ops.append(("expire", (name, time)))

    def lpush(self, name: str, value: str) -> None:
        self.ops.append(("lpush", (name, value)))

    def ltrim(self, name: str, start: int, end: int) -> None:
        self.ops.append(("ltrim", (name, start, end)))

    async def execute(self) -> list[object]:
        if self.redis.fail:
            raise ConnectionError("redis is down")
        results: list[object] = []
        for op, args in self.ops:
            if op == "incr":
                key = str(args[0])
                self.redis.counters[key] = self.redis.counters.get(key, 0) + 1
                results.append(self.redis.counters[key])
            elif op == "expire":
                self.redis.ttls[str(args[0])] = int(str(args[1]))
                results.append(True)
            elif op == "lpush":
                self.redis.lists.setdefault(str(args[0]), []).insert(0, str(args[1]))
                results.append(len(self.redis.lists[str(args[0])]))
            elif op == "ltrim":
                key, start, end = str(args[0]), int(str(args[1])), int(str(args[2]))
                self.redis.lists[key] = self.redis.lists.get(key, [])[start : end + 1]
                results.append(True)
        return results
