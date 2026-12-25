"""Token and cost accounting across the several LLM calls of one question."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.services.llm_providers.base import Usage
from app.services.llm_providers.pricing import estimate_cost


@dataclass(slots=True)
class UsageMeter:
    """Sums tokens and estimated cost; remembers the model that wrote the answer."""

    tokens_in: int = 0
    tokens_out: int = 0
    cost: Decimal = field(default_factory=lambda: Decimal(0))
    provider: str | None = None
    model: str | None = None
    fallback_used: bool = False

    def add(self, usage: Usage | None, *, answer: bool = False) -> None:
        """Record one call. ``answer=True`` marks the call that generated the answer."""
        if usage is None:
            return
        self.tokens_in += usage.tokens_in
        self.tokens_out += usage.tokens_out
        self.cost += estimate_cost(usage.model, usage.tokens_in, usage.tokens_out)
        self.fallback_used = self.fallback_used or usage.fallback_used
        if answer or self.model is None:
            self.provider, self.model = usage.provider, usage.model
