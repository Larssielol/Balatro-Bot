"""Fase 3: regelbot.

Spelen: rekent elke mogelijke hand (alle combinaties van 1 tot 5 kaarten) exact door
met de rekenkern en speelt de hoogste. Haalt de beste hand de blind niet en zijn er
nog weggooibeurten, dan kiest hij welke kaarten weg moeten door een paar honderd keer
de trekstapel te simuleren (Monte Carlo).

Winkel: waardeert jokers door met de rekenkern uit te rekenen hoeveel punten ze
toevoegen aan de handen die de bot het meest speelt, en koopt de beste die hij kan
betalen. Planeten voor de meestgespeelde hand worden gekocht en direct gebruikt.
"""

from __future__ import annotations

import itertools
import random
from collections import Counter
from typing import Any

from balatro_bot.bots.base import Action, Bot, area_cards
from balatro_bot.client import GameState
from balatro_bot.engine.cards import PCard
from balatro_bot.engine.hands import Rules, evaluate
from balatro_bot.engine.score import PLANET_FOR, Context, Joker, score_hand

PLANET_OF = {v: k for k, v in PLANET_FOR.items()}
# Jokers met vooral economische of lange-termijnwaarde die de directe score niet ziet.
ECONOMY_BONUS = {
    "j_golden": 25, "j_rocket": 25, "j_to_the_moon": 10, "j_cloud_9": 15, "j_egg": 5,
    "j_business": 10, "j_delayed_grat": 10, "j_satellite": 10, "j_gift": 5,
    "j_blueprint": 60, "j_brainstorm": 60, "j_four_fingers": 15, "j_shortcut": 10,
    "j_smeared": 10, "j_splash": 5, "j_hiker": 15, "j_vampire": 20, "j_hologram": 20,
    "j_madness": 25, "j_constellation": 25, "j_green_joker": 15, "j_ride_the_bus": 15,
    "j_runner": 15, "j_square": 10, "j_wee": 20, "j_obelisk": 25, "j_lucky_cat": 15,
    "j_campfire": 20, "j_throwback": 15, "j_caino": 20, "j_yorick": 30, "j_hit_the_road": 15,
    "j_supernova": 10, "j_trousers": 15, "j_castle": 15, "j_flash": 10, "j_red_card": 10,
}


def _cards(gs: GameState, area: str) -> list[PCard]:
    return [PCard.from_api(c) for c in area_cards(gs, area)]


class RuleBot(Bot):
    name = "rule"

    def __init__(self, rng: random.Random | None = None, samples: int = 60):
        self.rng = rng or random.Random()
        self.samples = samples
        self.played_hands: Counter[str] = Counter()
        self.shop_steps = 0
        self.rerolls = 0

    # ------------------------------------------------------------------ algemeen
    def choose(self, gs: GameState) -> Action:
        state = gs.get("state")
        if state != "SHOP":
            self.shop_steps = 0
            self.rerolls = 0
        if state == "BLIND_SELECT":
            return Action("select")
        if state == "SELECTING_HAND":
            return self._play_or_discard(gs)
        if state == "ROUND_EVAL":
            return Action("cash_out")
        if state == "SHOP":
            return self._shop(gs)
        if state == "SMODS_BOOSTER_OPENED":
            return self._pack(gs)
        raise ValueError(f"Geen actie voor toestand {state!r}")

    # ------------------------------------------------------------------ spelen
    def best_play(self, gs: GameState, hand: list[dict[str, Any]] | None = None
                  ) -> tuple[list[int], float, str]:
        hand = hand if hand is not None else area_cards(gs, "hand")
        base = Context.from_gamestate(gs, [])
        cards = [PCard.from_api(c) for c in hand]
        best: tuple[list[int], float, str] = ([0], -1.0, "High Card")
        limit = ((gs.get("hand") or {}).get("highlighted_limit")) or 5
        for k in range(1, min(limit, len(cards)) + 1):
            for idx in itertools.combinations(range(len(cards)), k):
                base.played = [cards[i] for i in idx]
                base.held = [cards[i] for i in range(len(cards)) if i not in idx]
                s = score_hand(base)
                val = (s.min_total + s.max_total) / 2
                # Bij gelijke score: speel zo min mogelijk kaarten die niet scoren.
                val -= 0.01 * (k - len(s.scoring))
                if val > best[1]:
                    best = (list(idx), val, s.hand)
        return best

    def _play_or_discard(self, gs: GameState) -> Action:
        hand = area_cards(gs, "hand")
        if not hand:
            return Action("play", {"cards": [0]})
        rnd = gs.get("round") or {}
        need = self._blind_score(gs) - (rnd.get("chips") or 0)
        hands_left = rnd.get("hands_left") or 1
        discards_left = rnd.get("discards_left") or 0
        idx, val, name = self.best_play(gs)
        if val >= need or discards_left == 0 or hands_left == 0:
            self.played_hands[name] += 1
            return Action("play", {"cards": idx})
        # Zou het met de resterende handen lukken als elke hand zo goed is? Dan spelen.
        if val * hands_left >= need * 1.25 and hands_left > 1:
            self.played_hands[name] += 1
            return Action("play", {"cards": idx})
        disc = self._best_discard(gs, val)
        if disc is None:
            self.played_hands[name] += 1
            return Action("play", {"cards": idx})
        return Action("discard", {"cards": disc})

    def _blind_score(self, gs: GameState) -> float:
        for b in (gs.get("blinds") or {}).values():
            if isinstance(b, dict) and b.get("status") == "CURRENT":
                return b.get("score") or 0
        return 0

    def _quick_value(self, cards: list[PCard], ctx: Context, rules: Rules) -> float:
        """Snelle schatting van de beste hand uit deze kaarten (voor Monte Carlo)."""
        best = 0.0
        n = len(cards)
        for k in range(1, min(5, n) + 1):
            for idx in itertools.combinations(range(n), k):
                sub = [cards[i] for i in idx]
                hr = evaluate(sub, rules)
                info = ctx.hands.get(hr.name)
                if info is None:
                    continue
                chips = info.chips + sum(sub[i].base_chips() for i in hr.scoring)
                v = chips * info.mult
                if v > best:
                    best = v
        return best

    def _best_discard(self, gs: GameState, current: float) -> list[int] | None:
        hand = _cards(gs, "hand")
        deck = _cards(gs, "cards")
        if not deck:
            return None
        ctx = Context.from_gamestate(gs, [])
        rules = Rules.from_jokers([j.key for j in ctx.jokers if not j.debuff])
        limit = 5
        cands = self._discard_candidates(hand, limit)
        best_disc, best_ev = None, self._quick_value(hand, ctx, rules) * 1.05
        draws = min(self.samples, 25)
        for disc in cands:
            keep = [c for i, c in enumerate(hand) if i not in disc]
            total = 0.0
            for _ in range(draws):
                new = self.rng.sample(deck, min(len(disc), len(deck)))
                total += self._quick_value(keep + new, ctx, rules)
            ev = total / draws
            if ev > best_ev:
                best_disc, best_ev = disc, ev
        return sorted(best_disc) if best_disc else None

    def _discard_candidates(self, hand: list[PCard], limit: int) -> list[tuple[int, ...]]:
        n = len(hand)
        cands: set[tuple[int, ...]] = set()
        # Flush najagen: houd de meest voorkomende kleur.
        suits = Counter(c.hsuit for c in hand if c.hsuit)
        for suit, _ in suits.most_common(2):
            d = tuple(i for i, c in enumerate(hand) if c.suit != suit and c.enhancement != "WILD")
            if 0 < len(d) <= limit:
                cands.add(d)
            elif len(d) > limit:
                cands.add(tuple(sorted(d, key=lambda i: hand[i].hrank or 0)[:limit]))
        # Paren/drietallen houden: gooi losse lage kaarten weg.
        ranks = Counter(c.hrank for c in hand if c.hrank)
        singles = sorted((i for i, c in enumerate(hand) if c.hrank and ranks[c.hrank] == 1),
                         key=lambda i: hand[i].hrank or 0)
        for k in range(1, min(limit, len(singles)) + 1):
            cands.add(tuple(singles[:k]))
        # Straat najagen: houd het beste venster van 5 opeenvolgende rangen.
        present = {c.hrank for c in hand if c.hrank}
        for lo in range(1, 11):
            window = {14 if r == 1 else r for r in range(lo, lo + 5)}
            if len(present & window) >= 3:
                seen: set[int] = set()
                d = []
                for i, c in enumerate(hand):
                    if c.hrank in window and c.hrank not in seen:
                        seen.add(c.hrank)
                    else:
                        d.append(i)
                if 0 < len(d) <= limit:
                    cands.add(tuple(d))
        # Gooi de laagste kaarten weg.
        low = sorted(range(n), key=lambda i: hand[i].hrank or 0)
        for k in (1, 2, 3, 5):
            if k <= min(limit, n):
                cands.add(tuple(low[:k]))
        return [c for c in cands if c]

    # ------------------------------------------------------------------ winkel
    def _sample_plays(self, gs: GameState) -> list[tuple[list[PCard], list[PCard]]]:
        """Representatieve handen om jokers mee te waarderen."""
        top = [h for h, _ in self.played_hands.most_common(2)] or ["Pair"]
        samples = []
        ex = {
            "High Card": ["AS"], "Pair": ["KS", "KH"], "Two Pair": ["KS", "KH", "7C", "7D"],
            "Three of a Kind": ["QS", "QH", "QD"], "Straight": ["5S", "6H", "7D", "8C", "9S"],
            "Flush": ["2H", "6H", "9H", "JH", "AH"], "Full House": ["9S", "9H", "9D", "4C", "4S"],
            "Four of a Kind": ["8S", "8H", "8D", "8C"],
        }
        held = [PCard.parse(s) for s in ("3C", "TD", "JS")]
        for h in top + ["Pair", "Flush"]:
            if h in ex:
                samples.append(([PCard.parse(s) for s in ex[h]], held))
        return samples

    def _team_value(self, gs: GameState, jokers: list[Joker]) -> float:
        ctx = Context.from_gamestate(gs, [])
        ctx.jokers = jokers
        ctx.hands_left = 3
        total = 0.0
        for played, held in self._sample_plays(gs):
            ctx.played, ctx.held = played, held
            s = score_hand(ctx)
            total += (s.min_total + s.max_total) / 2
        return total

    def _joker_gain(self, gs: GameState, new: Joker, current: list[Joker]) -> float:
        before = self._team_value(gs, current)
        after = self._team_value(gs, current + [new])
        rel = (after - before) / max(before, 1.0) * 100
        return rel + ECONOMY_BONUS.get(new.key, 0)

    def _shop(self, gs: GameState) -> Action:
        self.shop_steps += 1
        if self.shop_steps > 30:
            return Action("next_round")
        money = gs.get("money") or 0
        ante = gs.get("ante_num") or 1
        # Vroeg in de run alles in jokers steken; later rente sparen (max $25 voor $5 rente).
        reserve = 0 if ante <= 2 else min(25, 5 * (ante - 1))
        spare = money - reserve
        jokers_area = gs.get("jokers") or {}
        current = [Joker.from_api(c) for c in (jokers_area.get("cards") or [])]
        slots = (jokers_area.get("limit") or 5) - len(current)
        top = [h for h, _ in self.played_hands.most_common(2)]

        # Planeten in bezit direct gebruiken.
        for i, c in enumerate(area_cards(gs, "consumables")):
            if c.get("set") == "PLANET":
                return Action("use", {"consumable": i})

        best: tuple[float, Action] | None = None

        def offer(score: float, action: Action) -> None:
            nonlocal best
            if best is None or score > best[0]:
                best = (score, action)

        weakest = self._weakest(gs, current) if slots <= 0 else None
        for i, c in enumerate(area_cards(gs, "shop")):
            cost = ((c.get("cost") or {}).get("buy")) or 0
            if cost > money:
                continue
            kind = c.get("set")
            if kind == "JOKER":
                gain = self._joker_gain(gs, Joker.from_api(c), current)
                if slots <= 0:
                    if weakest is not None and gain > weakest[1] + 10 and (
                            cost <= spare + current[weakest[0]].sell or gain >= 30):
                        return Action("sell", {"joker": weakest[0]})
                    continue
                if gain > 2 and (cost <= spare or gain >= 30):
                    offer(gain / max(cost, 1), Action("buy", {"card": i}))
            elif kind == "PLANET":
                hand = PLANET_FOR.get(c.get("key", ""))
                if hand in top[:1] and cost <= money:
                    offer(4.0, Action("buy", {"card": i}))
                elif hand in top and cost <= spare:
                    offer(2.0, Action("buy", {"card": i}))
                elif cost <= spare - 20:
                    offer(0.5, Action("buy", {"card": i}))
        for i, v in enumerate(area_cards(gs, "vouchers")):
            cost = ((v.get("cost") or {}).get("buy")) or 0
            if cost <= spare:
                offer(1.5, Action("buy", {"voucher": i}))
        if best:
            return best[1]
        for i, p in enumerate(area_cards(gs, "packs")):
            cost = ((p.get("cost") or {}).get("buy")) or 0
            key = p.get("key", "")
            if cost <= spare and (("buffoon" in key and slots > 0) or "celestial" in key):
                return Action("buy", {"pack": i})
        # Rerollen zolang er geld over is boven de spaarpot.
        reroll = ((gs.get("round") or {}).get("reroll_cost")) or 5
        if self.rerolls < 8 and spare - reroll >= 4 and (slots > 0 or spare >= 30):
            self.rerolls += 1
            return Action("reroll")
        return Action("next_round")

    def _weakest(self, gs: GameState, current: list[Joker]) -> tuple[int, float] | None:
        worst = None
        for i, j in enumerate(current):
            if "eternal" in j.effect.lower():
                continue
            rest = current[:i] + current[i + 1:]
            g = self._joker_gain(gs, j, rest)
            if worst is None or g < worst[1]:
                worst = (i, g)
        return worst

    def _pack(self, gs: GameState) -> Action:
        cards = area_cards(gs, "pack")
        if not cards:
            return Action("pack", {"skip": True})
        jokers_area = gs.get("jokers") or {}
        current = [Joker.from_api(c) for c in (jokers_area.get("cards") or [])]
        slots = (jokers_area.get("limit") or 5) - len(current)
        best_i, best_v = None, 0.0
        top = [h for h, _ in self.played_hands.most_common(2)]
        for i, c in enumerate(cards):
            s = c.get("set")
            if s == "JOKER" and slots > 0:
                v = self._joker_gain(gs, Joker.from_api(c), current)
            elif s == "PLANET":
                h = PLANET_FOR.get(c.get("key", ""))
                v = 30.0 if h in top else (10.0 if h else 0.0)
            else:
                v = 0.0
            if v > best_v:
                best_i, best_v = i, v
        if best_i is None:
            return Action("pack", {"skip": True})
        return Action("pack", {"card": best_i})

    def fallback(self, gs: GameState) -> Action | None:
        fb = super().fallback(gs)
        if gs.get("state") == "SELECTING_HAND":
            idx, _, _ = self.best_play(gs)
            return Action("play", {"cards": idx})
        return fb

