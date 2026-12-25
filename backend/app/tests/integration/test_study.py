"""Practice tests, flashcard reviews and the progress overview."""

from __future__ import annotations

import httpx
from fastapi import FastAPI

from app.tests.fakes import ScriptedLLM
from app.tests.integration.conftest import make_client
from app.tests.integration.test_chat import HANDBOOK, sign_in
from app.tests.integration.test_phase5 import app, llm, upload

__all__ = ["app", "llm"]


async def make_test(client: httpx.AsyncClient, ws: str, doc: str, **extra: object) -> dict:  # type: ignore[type-arg]
    response = await client.post(
        f"/api/v1/workspaces/{ws}/practice-tests",
        json={"document_ids": [doc], "question_count": 5, **extra},
    )
    assert response.status_code == 201, response.text
    body: dict = response.json()  # type: ignore[type-arg]
    return body


async def test_practice_test_is_written_taken_and_marked(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "student@example.com")
        doc = (await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown")))[
            "handbook"
        ]
        test = await make_test(client, ws, doc, difficulty="easy", time_limit_minutes=10)
        assert len(test["questions"]) == 5 and test["time_limit_minutes"] == 10
        first = test["questions"][0]
        # The answers stay on the server while the test is taken.
        assert "answer_index" not in first and "explanation" not in first
        assert first["document_title"] == "handbook" and first["topic"] in {"Topic A", "Topic B"}

        right = [q["options"].index(f"Right {i}") for i, q in enumerate(test["questions"])]
        answers = [right[0], right[1], (right[2] + 1) % 4, None, right[4]]
        result = await client.post(
            f"/api/v1/workspaces/{ws}/practice-tests/{test['id']}/attempts",
            json={"answers": answers, "duration_seconds": 95},
        )
        assert result.status_code == 201, result.text
        marked = result.json()
        assert (marked["correct"], marked["total"], marked["percent"]) == (3, 5, 60)
        assert marked["questions"][2]["is_correct"] is False
        assert marked["questions"][3]["chosen_index"] is None
        assert marked["questions"][0]["explanation"] == "Because of fact 0."
        topics = {t["topic"]: (t["correct"], t["total"]) for t in marked["topics"]}
        assert topics == {"Topic A": (2, 3), "Topic B": (1, 2)}

        again = await client.get(
            f"/api/v1/workspaces/{ws}/practice-tests/{test['id']}/attempts/{marked['id']}"
        )
        assert again.json()["percent"] == 60

        listed = (await client.get(f"/api/v1/workspaces/{ws}/practice-tests")).json()
        assert listed[0]["attempts"] == 1 and listed[0]["best_percent"] == 60

        overview = (await client.get(f"/api/v1/workspaces/{ws}/progress")).json()
        assert overview["tests_taken"] == 1 and overview["average_percent"] == 60
        assert overview["questions_answered"] == 5
        assert [p["percent"] for p in overview["history"]] == [60]
        assert overview["streak_days"] == 1 and len(overview["study_days"]) == 1

        too_many = await client.post(
            f"/api/v1/workspaces/{ws}/practice-tests/{test['id']}/attempts",
            json={"answers": [0] * 6},
        )
        assert too_many.status_code == 400


async def test_options_are_shuffled(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "shuffle@example.com")
        doc = (await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown")))[
            "handbook"
        ]
        test = await make_test(client, ws, doc, question_count=20)
    positions = {q["options"].index(f"Right {i}") for i, q in enumerate(test["questions"])}
    assert len(positions) > 1  # the fake model always puts the answer first


async def test_tests_and_progress_are_private(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as owner, make_client(app) as other:
        ws = await sign_in(owner, "owner-s@example.com")
        doc = (await upload(app, owner, ws, ("handbook.md", HANDBOOK, "text/markdown")))["handbook"]
        test = await make_test(owner, ws, doc)
        await sign_in(other, "other-s@example.com")
        assert (
            await other.get(f"/api/v1/workspaces/{ws}/practice-tests/{test['id']}")
        ).status_code == 404
        assert (await other.get(f"/api/v1/workspaces/{ws}/progress")).status_code == 404


async def test_unknown_document_is_rejected(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "nodoc@example.com")
        response = await client.post(
            f"/api/v1/workspaces/{ws}/practice-tests",
            json={"document_ids": ["00000000-0000-0000-0000-000000000000"]},
        )
    assert response.status_code == 404


async def test_flashcard_reviews_feed_progress(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "cards@example.com")
        doc = (await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown")))[
            "handbook"
        ]
        url = f"/api/v1/workspaces/{ws}/documents/{doc}/flashcard-reviews"
        for front, known in [("Leave days", True), ("Remote work", False), ("leave  DAYS", False)]:
            assert (await client.put(url, json={"front": front, "known": known})).status_code == 204
        reviews = (await client.get(url)).json()
        # Same heading (case and spacing ignored) = same card: the last mark wins.
        assert sorted((r["front"], r["known"]) for r in reviews) == [
            ("Remote work", False),
            ("leave  DAYS", False),
        ]
        overview = (await client.get(f"/api/v1/workspaces/{ws}/progress")).json()
    assert (overview["flashcards_known"], overview["flashcards_learning"]) == (0, 2)
    assert overview["flashcards"][0]["title"] == "handbook"
