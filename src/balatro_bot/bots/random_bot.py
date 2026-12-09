"""Fase 1: een bot die willekeurige geldige zetten doet.

Doel is niet winnen, maar aantonen dat de hele keten werkt: starten, spelen,
winkel, packs, game over, en dat alles netjes gelogd wordt.
"""

from __future__ import annotations

import random

from balatro_bot.bots.base import Action, Bot, area_cards
from balatro_bot.client import GameState


class RandomBot(Bot):
    name = "random"

    def __init__(self, rng: random.Random | None = None, max_shop_actions: int = 3):
        self.rng = rng or random.Random()
        self.max_shop_actions = max_shop_actions
        self._shop_actions = 0

    def choose(self, gs: GameState) -> Action:
        state = gs.get("state")
        if state != "SHOP":
            self._shop_actions = 0

        if state == "BLIND_SELECT":
            return self._blind_select(gs)
        if state == "SELECTING_HAND":
            return self._selecting_hand(gs)
        if state == "ROUND_EVAL":
            return Action("cash_out")
        if state == "SHOP":
            return self._shop(gs)
        if state == "SMODS_BOOSTER_OPENED":
            return self._pack(gs)
        raise ValueError(f"Geen actie voor toestand {state!r}")

    def _blind_select(self, gs: GameState) -> Action:
        blinds = gs.get("blinds") or {}
        current = next(
            (b for b in blinds.values() if isinstance(b, dict) and b.get("status") == "SELECT"),
            None,
        )
        can_skip = current is not None and current.get("type") in ("SMALL", "BIG")
        if can_skip and self.rng.random() < 0.1:
            return Action("skip")
        return Action("select")

    def _selecting_hand(self, gs: GameState) -> Action:
        hand = area_cards(gs, "hand")
        n = len(hand)
        if n == 0:
            return Action("play", {"cards": [0]})
        k = self.rng.randint(1, min(5, n))
        cards = sorted(self.rng.sample(range(n), k))
        discards_left = (gs.get("round") or {}).get("discards_left") or 0
        if discards_left > 0 and self.rng.random() < 0.3:
            return Action("discard", {"cards": cards})
        return Action("play", {"cards": cards})

    def _shop(self, gs: GameState) -> Action:
        if self._shop_actions >= self.max_shop_actions:
            return Action("next_round")
        self._shop_actions += 1
        money = gs.get("money") or 0
        options: list[Action] = []
        for area, key in (("shop", "card"), ("vouchers", "voucher"), ("packs", "pack")):
            for i, c in enumerate(area_cards(gs, area)):
                if ((c.get("cost") or {}).get("buy") or 0) <= money:
                    options.append(Action("buy", {key: i}))
        if options and self.rng.random() < 0.5:
            return self.rng.choice(options)
        return Action("next_round")

    def _pack(self, gs: GameState) -> Action:
        cards = area_cards(gs, "pack")
        if cards and self.rng.random() < 0.7:
            return Action("pack", {"card": self.rng.randrange(len(cards))})
        return Action("pack", {"skip": True})
