"""Pokerhanden herkennen zoals Balatro dat doet (nagebouwd naar evaluate_poker_hand).

Belangrijk verschil met gewoon poker: alleen de kaarten die de hand vormen scoren
(plus Stone-kaarten, en alles met Splash), en jokers als Four Fingers, Shortcut en
Smeared Joker veranderen de regels.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from balatro_bot.engine.cards import PCard

HAND_ORDER = (
    "Flush Five", "Flush House", "Five of a Kind", "Straight Flush", "Four of a Kind",
    "Full House", "Flush", "Straight", "Three of a Kind", "Two Pair", "Pair", "High Card",
)
SUIT_NOMINAL = {"D": 0.01, "C": 0.02, "H": 0.03, "S": 0.04}
FLUSH_SUIT_ORDER = ("S", "H", "C", "D")
RED = {"H", "D"}


@dataclass
class Rules:
    four_fingers: bool = False
    shortcut: bool = False
    smeared: bool = False
    splash: bool = False
    pareidolia: bool = False

    @classmethod
    def from_jokers(cls, keys: list[str]) -> "Rules":
        k = set(keys)
        return cls("j_four_fingers" in k, "j_shortcut" in k, "j_smeared" in k,
                   "j_splash" in k, "j_pareidolia" in k)


@dataclass
class HandResult:
    name: str
    scoring: list[int]  # indices in de gespeelde kaarten, links naar rechts
    contains: set[str] = field(default_factory=set)


def is_suit(c: PCard, suit: str, rules: Rules, flush_calc: bool = False) -> bool:
    if not flush_calc and c.debuff:
        return False
    if c.is_stone:
        return False
    if c.enhancement == "WILD" and not c.debuff:
        return True
    if rules.smeared and c.suit is not None and ((c.suit in RED) == (suit in RED)):
        return True
    return c.suit == suit


def is_face(c: PCard, rules: Rules) -> bool:
    if c.debuff:
        return False
    if rules.pareidolia:
        return True
    return c.rank in (11, 12, 13)


def _x_same(num: int, cards: list[PCard]) -> list[list[int]]:
    groups: dict[int, list[int]] = {}
    for i in range(len(cards) - 1, -1, -1):
        if cards[i].rank is None:
            continue
        cur = [i] + [j for j in range(len(cards)) if j != i and cards[j].rank == cards[i].rank]
        if len(cur) == num:
            groups[cards[i].rank] = cur
    return [groups[r] for r in sorted(groups, reverse=True)]


def _flush(cards: list[PCard], rules: Rules) -> list[int]:
    need = 4 if rules.four_fingers else 5
    if len(cards) > 5 or len(cards) < need:
        return []
    for suit in FLUSH_SUIT_ORDER:
        t = [i for i, c in enumerate(cards) if is_suit(c, suit, rules, flush_calc=True)]
        if len(t) >= need:
            return t
    return []


def _straight(cards: list[PCard], rules: Rules) -> list[int]:
    need = 4 if rules.four_fingers else 5
    if len(cards) > 5 or len(cards) < need:
        return []
    ids: dict[int, list[int]] = {}
    for i, c in enumerate(cards):
        if c.rank is not None and c.rank > 1:
            ids.setdefault(c.rank, []).append(i)
    t: list[int] = []
    length, straight, skipped = 0, False, False
    for j in range(1, 15):
        r = 14 if j == 1 else j
        if r in ids:
            length += 1
            skipped = False
            t.extend(ids[r])
        elif rules.shortcut and not skipped and j != 14:
            skipped = True
        else:
            length, skipped = 0, False
            if not straight:
                t = []
            else:
                break
        if length >= need:
            straight = True
    return sorted(set(t)) if straight else []


def _nominal(c: PCard) -> float:
    if c.rank is None:
        return 0.0
    face = {11: 0.1, 12: 0.2, 13: 0.3, 14: 0.4}.get(c.rank, 0.0)
    base = {11: 10, 12: 10, 13: 10, 14: 11}.get(c.rank, c.rank)
    return base + face + SUIT_NOMINAL.get(c.suit or "", 0.0)


def _highest(cards: list[PCard]) -> list[int]:
    best = None
    for i, c in enumerate(cards):
        if best is None or _nominal(c) > _nominal(cards[best]):
            best = i
    return [best] if best is not None else []


def evaluate(cards: list[PCard], rules: Rules | None = None) -> HandResult:
    rules = rules or Rules()
    p5, p4, p3, p2 = (_x_same(n, cards) for n in (5, 4, 3, 2))
    fl, st, hi = _flush(cards, rules), _straight(cards, rules), _highest(cards)

    res: dict[str, list[int]] = {}
    if p5 and fl:
        res["Flush Five"] = p5[0]
    if p3 and p2 and fl:
        res["Flush House"] = sorted(set(p3[0] + p2[0]))
    if p5:
        res["Five of a Kind"] = p5[0]
    if fl and st:
        res["Straight Flush"] = sorted(set(fl + st))
    if p4:
        res["Four of a Kind"] = p4[0]
    if p3 and p2:
        res["Full House"] = sorted(set(p3[0] + p2[0]))
    if fl:
        res["Flush"] = fl
    if st:
        res["Straight"] = st
    if p3:
        res["Three of a Kind"] = p3[0]
    if len(p2) == 2 or (len(p3) == 1 and len(p2) == 1):
        res["Two Pair"] = sorted(set(sum(p2, []) + (p3[0] if p3 else [])))
    if p2:
        res["Pair"] = p2[0]
    if hi:
        res["High Card"] = hi
    # Een hogere hand 'bevat' de lagere (Three of a Kind bevat een Pair, enz.).
    if "Five of a Kind" in res:
        res.setdefault("Four of a Kind", res["Five of a Kind"][:4])
    if "Four of a Kind" in res:
        res.setdefault("Three of a Kind", res["Four of a Kind"][:3])
    if "Three of a Kind" in res:
        res.setdefault("Pair", res["Three of a Kind"][:2])

    name = next((h for h in HAND_ORDER if h in res), "High Card")
    scoring = list(res.get(name, []))
    for i, c in enumerate(cards):
        if i not in scoring and (rules.splash or c.is_stone):
            scoring.append(i)
    return HandResult(name=name, scoring=sorted(scoring), contains=set(res))
