"""Operator CLI: argument handling (the work itself is covered by the service tests)."""

from __future__ import annotations

import pytest

from app import cli
from app.services.seed import SeedOptions


def test_seed_options_from_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    received: list[SeedOptions] = []

    async def fake_seed(options: SeedOptions) -> list[str]:
        received.append(options)
        return ["Account: someone@example.com (created)"]

    monkeypatch.setattr(cli, "seed", fake_seed)
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "From-env-123")
    code = cli.main(
        ["seed", "--email", "someone@example.com", "--workspace", "Mine", "--wait", "-5"]
    )
    assert code == 0
    assert received == [
        SeedOptions(
            email="someone@example.com",
            password="From-env-123",
            full_name="Demo User",
            workspace_name="Mine",
            wait_seconds=0,
        )
    ]
    assert "someone@example.com" in capsys.readouterr().out


def test_seed_password_flag_wins_and_errors_exit_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def failing_seed(options: SeedOptions) -> list[str]:
        assert options.password == "Flag-pass-1"
        raise ValueError("The password needs 8+ characters with a letter and a digit.")

    monkeypatch.setattr(cli, "seed", failing_seed)
    monkeypatch.delenv("SEED_DEMO_PASSWORD", raising=False)
    assert cli.main(["seed", "--password", "Flag-pass-1"]) == 1
    assert "letter and a digit" in capsys.readouterr().err
