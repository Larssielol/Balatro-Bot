"""Labbot: verzamelt testdata voor de rekenkern.

Per ronde voegt hij willekeurige jokers en bijzondere speelkaarten toe (via de
`add`-actie van BalatroBot), geeft zichzelf extra handen, en speelt gevarieerde
pokerhanden. Elke gespeelde hand wordt met de volledige speltoestand gelogd, zodat
we onze berekende score kunnen vergelijken met wat het spel echt gaf.
"""

from __future__ import annotations

import random
from collections import deque

from balatro_bot.bots.base import Action, area_cards
from balatro_bot.bots.random_bot import RandomBot
from balatro_bot.client import GameState
from balatro_bot.engine.cards import PCard
from balatro_bot.engine.hands import HAND_ORDER, Rules, evaluate
from balatro_bot.engine.keys import ALL_JOKERS

ENHANCEMENTS = ("BONUS", "MULT", "WILD", "GLASS", "STEEL", "STONE", "GOLD", "LUCKY")
SEALS = ("RED", "BLUE", "GOLD", "PURPLE")
EDITIONS = ("FOIL", "HOLO", "POLYCHROME")
# Jokers die een run kunnen laten stoppen of de test verstoren, slaan we over.
SKIP = {"j_mr_bones"}


class LabBot(RandomBot):
    name = "lab"

    def __init__(self, rng: random.Random | None = None, max_jokers: int = 5):
        super().__init__(rng=rng)
        self.max_jokers = max_jokers
        self.queue: deque[Action] = deque()
        self.setup_round: object = None

    def choose(self, gs: GameState) -> Action:
        if gs.get("state") == "SELECTING_HAND":
            key = (gs.get("ante_num"), gs.get("round_num"))
            if key != self.setup_round:
                self.setup_round = key
                self._plan_setup(gs)
            if self.queue:
                return self.queue.popleft()
        else:
            self.queue.clear()
        return super().choose(gs)

    def _plan_setup(self, gs: GameState) -> None:
        r = self.rng
        jokers = area_cards(gs, "jokers")
        limit = ((gs.get("jokers") or {}).get("limit")) or 5
        room = max(0, min(self.max_jokers, limit) - len(jokers))
        pool = [k for k in ALL_JOKERS if k not in SKIP]
        for _ in range(r.randint(0, room)):
            params: dict = {"key": r.choice(pool)}
            if r.random() < 0.15:
                params["edition"] = r.choice(EDITIONS)
            self.queue.append(Action("add", params))
        for _ in range(r.randint(1, 3)):
            params = {"key": f"{r.choice('HDCS')}_{r.choice('23456789TJQKA')}"}
            if r.random() < 0.6:
                params["enhancement"] = r.choice(ENHANCEMENTS)
            if r.random() < 0.3:
                params["seal"] = r.choice(SEALS)
            if r.random() < 0.25:
                params["edition"] = r.choice(EDITIONS)
            self.queue.append(Action("add", params))
        self.queue.append(Action("set", {"hands": 6, "discards": 3}))

    def _selecting_hand(self, gs: GameState) -> Action:
        hand = area_cards(gs, "hand")
        n = len(hand)
        if n == 0:
            return Action("play", {"cards": [0]})
        discards_left = (gs.get("round") or {}).get("discards_left") or 0
        if discards_left > 0 and self.rng.random() < 0.15:
            k = self.rng.randint(1, min(5, n))
            return Action("discard", {"cards": sorted(self.rng.sample(range(n), k))})
        if self.rng.random() < 0.3:
            k = self.rng.randint(1, min(5, n))
            return Action("play", {"cards": sorted(self.rng.sample(range(n), k))})
        # Zoek een sterke hand tussen willekeurige combinaties, voor meer variatie.
        cards = [PCard.from_api(c) for c in hand]
        rules = Rules.from_jokers([j.get("key", "") for j in area_cards(gs, "jokers")])
        best, best_rank = None, len(HAND_ORDER)
        for _ in range(40):
            k = self.rng.randint(1, min(5, n))
            idx = sorted(self.rng.sample(range(n), k))
            rank = HAND_ORDER.index(evaluate([cards[i] for i in idx], rules).name)
            if rank < best_rank:
                best, best_rank = idx, rank
        return Action("play", {"cards": best})
