"""Speelkaarten en jokers, omgezet uit de gamestate van BalatroBot."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

RANKS = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9,
         "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14}
RANK_CHIPS = {2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 10: 10, 11: 10, 12: 10, 13: 10, 14: 11}
SUITS = ("H", "D", "C", "S")


@dataclass
class PCard:
    """Een speelkaart."""

    rank: int | None  # 2..14 (ook bij een Stone-kaart: die kan zijn verbetering verliezen)
    suit: str | None
    enhancement: str | None = None  # BONUS MULT WILD GLASS STEEL STONE GOLD LUCKY
    edition: str | None = None  # FOIL HOLO POLYCHROME NEGATIVE
    seal: str | None = None  # RED BLUE GOLD PURPLE
    debuff: bool = False
    perma_bonus: int = 0
    id: int | None = None

    @property
    def is_stone(self) -> bool:
        return self.enhancement == "STONE"

    @property
    def hrank(self) -> int | None:
        """Rang zoals de handherkenning en jokers die zien: Stone-kaarten hebben er geen."""
        return None if self.is_stone else self.rank

    @property
    def hsuit(self) -> str | None:
        return None if self.is_stone else self.suit

    @property
    def is_wild(self) -> bool:
        return self.enhancement == "WILD" and not self.debuff

    def base_chips(self) -> int:
        if self.is_stone:
            return 50
        return RANK_CHIPS[self.rank] if self.rank else 0

    @classmethod
    def from_api(cls, c: dict[str, Any]) -> "PCard":
        v = c.get("value") or {}
        m = c.get("modifier") or {}
        s = c.get("state") or {}
        rank = RANKS.get(str(v.get("rank"))) if v.get("rank") is not None else None
        enh = m.get("enhancement")
        card = cls(
            rank=rank, suit=v.get("suit"),
            enhancement=enh, edition=m.get("edition"), seal=m.get("seal"),
            debuff=bool(s.get("debuff")), id=c.get("id"),
        )
        # De tekst toont alle chips van de kaart, bv. "+11 chips" of "+7 chips +30 extra chips".
        # Wat boven rang + verbetering uitkomt, is permanente bonus (bijv. door Hiker).
        nums = [int(x) for x in re.findall(r"\+(\d+)\s*(?:extra\s*)?chips", v.get("effect") or "", re.I)]
        if nums:
            expected = card.base_chips() + (30 if enh == "BONUS" else 0)
            card.perma_bonus = max(0, sum(nums) - expected)
        return card

    @classmethod
    def parse(cls, text: str, **kw: Any) -> "PCard":
        """Korte notatie voor tests: 'AS' = schoppen aas, 'TH' = harten tien."""
        return cls(rank=RANKS[text[0]], suit=text[1], **kw)


@dataclass
class Joker:
    key: str
    edition: str | None = None
    debuff: bool = False
    effect: str = ""
    sell: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api(cls, c: dict[str, Any]) -> "Joker":
        m = c.get("modifier") or {}
        return cls(
            key=c.get("key", ""), edition=m.get("edition"),
            debuff=bool((c.get("state") or {}).get("debuff")),
            effect=(c.get("value") or {}).get("effect") or "",
            sell=((c.get("cost") or {}).get("sell")) or 0,
        )

    # Waarden uit de effecttekst, zoals "(Currently +12 Mult)" of "(Currently X1.5 Mult)".
    def current(self, kind: str) -> float | None:
        t = self.effect.replace("\n", " ")
        pats = {
            "mult": r"Currently\s*\+?\s*(-?[\d.]+)\s*Mult",
            "chips": r"Currently\s*\+?\s*(-?[\d.]+)\s*Chips",
            "xmult": r"Currently\s*X\s*([\d.]+)\s*Mult",
        }
        mt = re.search(pats[kind], t, re.I)
        return float(mt.group(1)) if mt else None

    def first_number(self, pattern: str) -> float | None:
        mt = re.search(pattern, self.effect.replace("\n", " "), re.I)
        return float(mt.group(1)) if mt else None
