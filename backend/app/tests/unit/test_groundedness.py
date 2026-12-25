"""The faithfulness judge."""

from __future__ import annotations

from app.services.generation.groundedness import GroundednessChecker
from app.services.generation.usage import UsageMeter
from app.tests.fakes import ScriptedLLM
from app.tests.unit.test_citations import make_source

ANSWER = "Employees receive twenty days of leave [1]. Unused leave carries over to next year [1]."


async def test_all_supported() -> None:
    meter = UsageMeter()
    report = await GroundednessChecker(ScriptedLLM(), meter).check(ANSWER, [make_source(1)])
    assert report.score == 1.0
    assert report.checked == 2
    assert report.unsupported == []
    assert meter.tokens_in == 100


async def test_unsupported_claims_are_listed() -> None:
    report = await GroundednessChecker(ScriptedLLM(supported=False), UsageMeter()).check(
        ANSWER, [make_source(1)]
    )
    assert report.score == 0.0
    assert report.unsupported[0].startswith("Employees receive")


async def test_judge_failure_is_not_fatal() -> None:
    report = await GroundednessChecker(ScriptedLLM(fail=True), UsageMeter()).check(
        ANSWER, [make_source(1)]
    )
    assert report.score is None


async def test_nothing_to_check() -> None:
    report = await GroundednessChecker(ScriptedLLM(), UsageMeter()).check("Ok.", [make_source(1)])
    assert report.score is None


async def test_not_found_sentences_are_not_judged() -> None:
    answer = (
        "Business class is allowed only for flights longer than 8 hours [1]. "
        "I couldn't find this in your documents."
    )
    report = await GroundednessChecker(ScriptedLLM(), UsageMeter()).check(answer, [make_source(1)])
    assert report.checked == 1
    assert report.score == 1.0


def test_is_claim() -> None:
    from app.services.generation.groundedness import is_claim

    assert is_claim("Employees receive 24 days of leave [1].")
    assert not is_claim("I couldn't find this in your documents.")
    assert not is_claim("I could not find the London hotel limit in your documents.")
