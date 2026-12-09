"""Gedeelde basis voor alle bots: een bot kiest per speltoestand één actie."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from balatro_bot.client import GameState


@dataclass
class Action:
    method: str
    params: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"method": self.method, "params": self.params}


class Bot:
    """Basisklasse. Subklassen implementeren `choose`.

    `fallback` geeft een actie die in die toestand altijd geldig zou moeten zijn,
    voor als de gekozen actie door het spel wordt geweigerd.
    """

    name = "base"

    def choose(self, gs: GameState) -> Action:  # pragma: no cover - abstract
        raise NotImplementedError

    def fallback(self, gs: GameState) -> Action | None:
        state = gs.get("state")
        if state == "BLIND_SELECT":
            return Action("select")
        if state == "SELECTING_HAND":
            return Action("play", {"cards": [0]})
        if state == "ROUND_EVAL":
            return Action("cash_out")
        if state == "SHOP":
            return Action("next_round")
        if state == "SMODS_BOOSTER_OPENED":
            return Action("pack", {"skip": True})
        return None


def area_cards(gs: GameState, area: str) -> list[dict[str, Any]]:
    return ((gs.get(area) or {}).get("cards")) or []
