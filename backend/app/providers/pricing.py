"""Cost from operator-configured prices per million tokens. No built-in price list."""

from __future__ import annotations

import json
import math
from typing import Mapping, Optional


def _price(value) -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("prices must be finite and non-negative")
    return number


class PriceTable:
    """Keys are ``"provider/model"`` or ``"model"``; values ``{"input": x, "output": y}``."""

    def __init__(self, prices: Optional[Mapping[str, Mapping[str, float]]] = None):
        self._prices = {}
        for key, entry in (prices or {}).items():
            try:
                self._prices[key] = (_price(entry["input"]), _price(entry["output"]))
            except (KeyError, TypeError) as error:
                raise ValueError(f"price for {key!r} needs 'input' and 'output'") from error

    @classmethod
    def from_env(cls, env: Mapping[str, str], model: str = "", overrides: Optional[Mapping] = None):
        """``SOCIMORROW_PRICES`` (JSON), then ``LLM_PRICE_{INPUT,OUTPUT}_PER_MTOK`` for ``model``."""

        prices: dict = {}
        if raw := env.get("SOCIMORROW_PRICES"):
            try:
                prices.update(json.loads(raw))
            except (json.JSONDecodeError, TypeError, ValueError) as error:
                raise ValueError("SOCIMORROW_PRICES is not a JSON object") from error
        price_in = env.get("LLM_PRICE_INPUT_PER_MTOK")
        price_out = env.get("LLM_PRICE_OUTPUT_PER_MTOK")
        if model and price_in and price_out:
            prices[model] = {"input": price_in, "output": price_out}
        prices.update(overrides or {})
        return cls(prices)

    def cost(self, provider: str, model: str, tokens_in: int, tokens_out: int) -> Optional[float]:
        entry = self._prices.get(f"{provider}/{model}") or self._prices.get(model)
        if entry is None:
            return None
        return (tokens_in * entry[0] + tokens_out * entry[1]) / 1_000_000
