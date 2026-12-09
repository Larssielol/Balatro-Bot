"""Exacte scoreberekening, in dezelfde volgorde als Balatro.

Volgorde per hand:
1. 'before'-effecten van jokers (Ride the Bus, Green Joker, Midas Mask, ...)
2. basis-chips en -mult van de pokerhand (niveau), boss-effecten (The Flint)
3. elke scorende kaart van links naar rechts, met hertriggers:
   kaartchips, verbetering, editie, gold seal, daarna jokers die op die kaart reageren
4. kaarten die in de hand blijven (Steel, Baron, Shoot the Moon, Raised Fist), met Mime
5. jokers van links naar rechts: editie (foil/holo), effect, polychrome
6. Observatory, Plasma Deck, en tot slot floor(chips x mult)

Willekeur (Lucky-kaarten, Misprint, Bloodstone, Space Joker) rekenen we twee keer uit:
met alles mislukt (min) en alles gelukt (max). Jokers die we nog niet kennen maken de
uitkomst 'onzeker'; zo weten we bij het testen precies waar het model tekortschiet.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from balatro_bot.engine.cards import Joker, PCard
from balatro_bot.engine.hands import HandResult, Rules, evaluate, is_face, is_suit

# Wat één niveau extra oplevert per hand (chips, mult). Nodig voor The Arm en Space Joker.
LEVEL_STEP = {
    "High Card": (10, 1), "Pair": (15, 1), "Two Pair": (20, 1), "Three of a Kind": (20, 2),
    "Straight": (30, 3), "Flush": (15, 2), "Full House": (25, 2), "Four of a Kind": (30, 3),
    "Straight Flush": (40, 4), "Five of a Kind": (35, 3), "Flush House": (40, 4),
    "Flush Five": (50, 3),
}
PLANET_FOR = {
    "c_mercury": "Pair", "c_venus": "Three of a Kind", "c_earth": "Full House",
    "c_mars": "Four of a Kind", "c_jupiter": "Flush", "c_saturn": "Straight",
    "c_uranus": "Two Pair", "c_neptune": "Straight Flush", "c_pluto": "High Card",
    "c_planet_x": "Five of a Kind", "c_ceres": "Flush House", "c_eris": "Flush Five",
}
SUIT_WORD = {"Hearts": "H", "Diamonds": "D", "Clubs": "C", "Spades": "S"}
RANK_WORD = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9, "10": 10,
             "Jack": 11, "Queen": 12, "King": 13, "Ace": 14}

# Jokers zonder invloed op de score van de hand zelf (geld, winkel, packs, enz.).
NO_SCORE = {
    "j_four_fingers", "j_shortcut", "j_smeared", "j_splash", "j_pareidolia", "j_credit_card",
    "j_marble", "j_8_ball", "j_chaos", "j_delayed_grat", "j_business", "j_egg", "j_burglar",
    "j_dna", "j_sixth_sense", "j_superposition", "j_todo_list", "j_cloud_9", "j_rocket",
    "j_luchador", "j_gift", "j_turtle_bean", "j_reserved_parking", "j_mail", "j_to_the_moon",
    "j_hallucination", "j_juggler", "j_drunkard", "j_golden", "j_diet_cola", "j_trading",
    "j_troubadour", "j_certificate", "j_mr_bones", "j_seance", "j_riff_raff", "j_vagabond",
    "j_faceless", "j_space", "j_midas_mask", "j_hiker", "j_ticket", "j_rough_gem",
    "j_merry_andy", "j_oops", "j_invisible", "j_satellite", "j_cartomancer", "j_astronomer",
    "j_burnt", "j_chicot", "j_perkeo", "j_ring_master", "j_matador", "j_gros_michel_extinct",
    "j_mime", "j_hack", "j_dusk", "j_sock_and_buskin", "j_selzer", "j_hanging_chad",
    "j_baron", "j_shoot_the_moon", "j_raised_fist", "j_greedy_joker", "j_lusty_joker",
    "j_wrathful_joker", "j_gluttenous_joker", "j_scholar", "j_walkie_talkie", "j_fibonacci",
    "j_even_steven", "j_odd_todd", "j_scary_face", "j_smiley", "j_photograph", "j_triboulet",
    "j_arrowhead", "j_onyx_agate", "j_bloodstone", "j_ancient", "j_idol", "j_wee_individual",
}


@dataclass
class HandInfo:
    chips: float
    mult: float
    level: int = 1
    played: int = 0
    played_this_round: int = 0


@dataclass
class Context:
    played: list[PCard]
    held: list[PCard]
    jokers: list[Joker]
    hands: dict[str, HandInfo]
    money: int = 0
    hands_left: int = 4  # voor het spelen van deze hand
    discards_left: int = 3
    deck_remaining: int = 44
    joker_limit: int = 5
    consumables: list[str] = field(default_factory=list)
    vouchers: list[str] = field(default_factory=list)
    deck: str = "RED"
    boss: str | None = None  # naam van de boss blind als die nu gespeeld wordt

    @classmethod
    def from_gamestate(cls, gs: dict[str, Any], play_idx: list[int]) -> "Context":
        hand_cards = ((gs.get("hand") or {}).get("cards")) or []
        played = [PCard.from_api(hand_cards[i]) for i in play_idx]
        held = [PCard.from_api(c) for i, c in enumerate(hand_cards) if i not in set(play_idx)]
        jok = gs.get("jokers") or {}
        hands = {
            name: HandInfo(chips=h.get("chips", 0), mult=h.get("mult", 0), level=h.get("level", 1),
                           played=h.get("played", 0),
                           played_this_round=h.get("played_this_round", 0))
            for name, h in (gs.get("hands") or {}).items()
        }
        rnd = gs.get("round") or {}
        boss = None
        for b in (gs.get("blinds") or {}).values():
            if isinstance(b, dict) and b.get("status") == "CURRENT" and b.get("type") == "BOSS":
                boss = b.get("name")
        return cls(
            played=played, held=held,
            jokers=[Joker.from_api(c) for c in (jok.get("cards") or [])],
            hands=hands, money=gs.get("money") or 0,
            hands_left=rnd.get("hands_left") or 0, discards_left=rnd.get("discards_left") or 0,
            deck_remaining=((gs.get("cards") or {}).get("count")) or 0,
            joker_limit=jok.get("limit") or 5,
            consumables=[c.get("key", "") for c in ((gs.get("consumables") or {}).get("cards") or [])],
            vouchers=list((gs.get("used_vouchers") or {}).keys()),
            deck=gs.get("deck") or "RED", boss=boss,
        )


@dataclass
class Score:
    total: int
    chips: float
    mult: float
    hand: str
    scoring: list[int]
    exact: bool
    min_total: int
    max_total: int
    unknown: list[str] = field(default_factory=list)
    random: list[str] = field(default_factory=list)


def _resolve_copy(jokers: list[Joker], i: int, seen: set[int] | None = None) -> Joker | None:
    """Blueprint kopieert de joker rechts ervan, Brainstorm de meest linkse."""
    seen = seen or set()
    if i in seen or i >= len(jokers):
        return None
    seen.add(i)
    j = jokers[i]
    if j.debuff:
        return None
    if j.key == "j_blueprint":
        return _resolve_copy(jokers, i + 1, seen) if i + 1 < len(jokers) else None
    if j.key == "j_brainstorm":
        return _resolve_copy(jokers, 0, seen)
    return j


class _Run:
    def __init__(self, ctx: Context, lucky: bool):
        self.ctx = ctx
        self.lucky = lucky
        self.unknown: list[str] = []
        self.random: list[str] = []
        self.chips = 0.0
        self.mult = 0.0
        self.dollars = 0  # geld verdiend tijdens het scoren (Bull, Bootstraps)
        self.state: dict[int, float] = {}  # bijgewerkte waarden van schaaljokers, per positie

    def chance(self, what: str) -> bool:
        if what not in self.random:
            self.random.append(what)
        return self.lucky

    def cur(self, idx: int, j: Joker, kind: str) -> float | None:
        if idx in self.state:
            return self.state[idx]
        v = j.current(kind)
        if v is None:
            self.unknown.append(f"{j.key}: geen waarde in tekst")
        return v

    # --- hoofdberekening -------------------------------------------------------------
    def run(self) -> tuple[int, HandResult]:
        ctx = self.ctx
        active = [j for j in ctx.jokers if not j.debuff]
        keys = [j.key for j in active]
        rules = Rules.from_jokers(keys)
        played = [PCard(**vars(c)) for c in ctx.played]  # kopie: before-effecten wijzigen kaarten
        hr = evaluate(played, rules)
        name = hr.name
        info = ctx.hands.get(name, HandInfo(0, 0))

        # Boss-regels die de hand ongeldig maken
        if ctx.boss == "The Psychic" and len(played) < 5:
            return 0, hr
        if ctx.boss == "The Eye" and info.played_this_round > 0:
            return 0, hr
        if ctx.boss == "The Mouth" and any(
            h.played_this_round > 0 for n, h in ctx.hands.items() if n != name
        ):
            return 0, hr

        level_chips, level_mult = info.chips, info.mult
        if ctx.boss == "The Arm" and info.level > 1:
            level_chips -= LEVEL_STEP[name][0]
            level_mult -= LEVEL_STEP[name][1]

        # 1. before-effecten
        scoring_cards = [played[i] for i in hr.scoring]
        for idx, j in enumerate(ctx.jokers):
            if j.debuff:
                continue
            k = j.key
            if k == "j_ride_the_bus":
                faces = any(is_face(c, rules) for c in scoring_cards)
                v = j.current("mult")
                self.state[idx] = 0 if faces else (v + 1 if v is not None else None)
            elif k == "j_green_joker":
                v = j.current("mult")
                self.state[idx] = v + 1 if v is not None else None
            elif k == "j_runner" and "Straight" in hr.contains:
                v = j.current("chips")
                self.state[idx] = v + 15 if v is not None else None
            elif k == "j_square" and len(played) == 4:
                v = j.current("chips")
                self.state[idx] = v + 4 if v is not None else None
            elif k == "j_trousers" and ({"Two Pair", "Full House"} & hr.contains):
                v = j.current("mult")
                self.state[idx] = v + 2 if v is not None else None
            elif k == "j_obelisk":
                v = j.current("xmult")
                mine = info.played + 1
                reset = not any(h.played >= mine for n, h in ctx.hands.items() if n != name)
                self.state[idx] = 1.0 if reset else (v + 0.2 if v is not None else None)
            elif k == "j_vampire":
                v = j.current("xmult")
                n_enh = 0
                for c in scoring_cards:
                    if c.enhancement and not c.debuff:
                        n_enh += 1
                        c.enhancement = None
                self.state[idx] = v + 0.1 * n_enh if v is not None else None
            elif k == "j_midas_mask":
                for c in scoring_cards:
                    if is_face(c, rules):
                        c.enhancement = "GOLD"
            elif k == "j_space":
                if self.chance("Space Joker"):
                    level_chips += LEVEL_STEP[name][0]
                    level_mult += LEVEL_STEP[name][1]
        for idx in [i for i, v in self.state.items() if v is None]:
            del self.state[idx]

        self.chips, self.mult = float(level_chips), float(level_mult)
        if ctx.boss == "The Flint":
            # In een echte meting halveerde The Flint niet; tot dat is uitgezocht: onzeker.
            self.unknown.append("The Flint: halvering nog niet bevestigd")
            self.chips = max(math.floor(self.chips * 0.5 + 0.5), 0)
            self.mult = max(math.floor(self.mult * 0.5 + 0.5), 1)

        # Effectieve jokers per positie (Blueprint/Brainstorm opgelost)
        eff = [_resolve_copy(ctx.jokers, i) for i in range(len(ctx.jokers))]

        # 3. scorende kaarten
        first_face_done = False
        for pos, ci in enumerate(hr.scoring):
            c = played[ci]
            if c.debuff:
                continue
            reps = 1 + (1 if c.seal == "RED" else 0)
            for idx, e in enumerate(eff):
                if e is None:
                    continue
                k = e.key
                if k == "j_hack" and c.hrank in (2, 3, 4, 5):
                    reps += 1
                elif k == "j_dusk" and ctx.hands_left == 1:
                    reps += 1
                elif k == "j_sock_and_buskin" and is_face(c, rules):
                    reps += 1
                elif k == "j_selzer":
                    reps += 1
                elif k == "j_hanging_chad" and pos == 0:
                    reps += 2
            is_first_face = False
            if not first_face_done and is_face(c, rules):
                is_first_face = first_face_done = True
            for _ in range(reps):
                self._score_card(c, rules, eff, is_first_face)

        # 4. kaarten in de hand
        fist_target = None
        low = 15
        for i, c in enumerate(ctx.held):
            if c.hrank is not None and low >= c.hrank:
                low, fist_target = c.hrank, i
        for i, c in enumerate(ctx.held):
            if c.debuff:
                continue
            reps = 1 + (1 if c.seal == "RED" else 0)
            reps += sum(1 for e in eff if e is not None and e.key == "j_mime")
            for _ in range(reps):
                if c.enhancement == "STEEL":
                    self.mult *= 1.5
                for e in eff:
                    if e is None:
                        continue
                    if e.key == "j_baron" and c.hrank == 13:
                        self.mult *= 1.5
                    elif e.key == "j_shoot_the_moon" and c.hrank == 12:
                        self.mult += 13
                    elif e.key == "j_raised_fist" and i == fist_target:
                        self.mult += 2 * {11: 10, 12: 10, 13: 10, 14: 11}.get(c.rank, c.rank)

        # 5. jokers
        for idx, j in enumerate(ctx.jokers):
            if j.debuff:
                continue
            if j.edition == "FOIL":
                self.chips += 50
            elif j.edition == "HOLO":
                self.mult += 10
            e = eff[idx]
            if e is not None:
                src = ctx.jokers.index(e)
                self._joker_main(e, src, hr, played, rules, name, info)
            if j.key == "j_baseball" or (e is not None and e.key == "j_baseball"):
                self.unknown.append("j_baseball: zeldzaamheid van jokers onbekend")
            if j.edition == "POLYCHROME":
                self.mult *= 1.5

        if "v_observatory" in ctx.vouchers:
            for key in ctx.consumables:
                if PLANET_FOR.get(key) == name:
                    self.mult *= 1.5

        if ctx.deck == "PLASMA":
            tot = self.chips + self.mult
            self.chips = self.mult = math.floor(tot / 2)

        return math.floor(self.chips * self.mult), hr

    def _score_card(self, c: PCard, rules: Rules, eff: list[Joker | None], first_face: bool) -> None:
        ctx = self.ctx
        self.chips += c.base_chips() + c.perma_bonus
        if c.enhancement == "BONUS":
            self.chips += 30
        if c.enhancement == "MULT":
            self.mult += 4
        if c.enhancement == "LUCKY":
            if self.chance("Lucky-kaart"):
                self.mult += 20
                for idx, e in enumerate(eff):
                    if e is not None and e.key == "j_lucky_cat" and e is ctx.jokers[idx]:
                        v = self.state.get(idx, e.current("xmult"))
                        if v is not None:
                            self.state[idx] = v + 0.25
        if c.enhancement == "GLASS":
            self.mult *= 2
        if c.edition == "FOIL":
            self.chips += 50
        elif c.edition == "HOLO":
            self.mult += 10
        elif c.edition == "POLYCHROME":
            self.mult *= 1.5
        if c.seal == "GOLD":
            self.dollars += 3

        r = c.hrank
        for idx, e in enumerate(eff):
            if e is None:
                continue
            k = e.key
            if k == "j_greedy_joker" and is_suit(c, "D", rules):
                self.mult += 3
            elif k == "j_lusty_joker" and is_suit(c, "H", rules):
                self.mult += 3
            elif k == "j_wrathful_joker" and is_suit(c, "S", rules):
                self.mult += 3
            elif k == "j_gluttenous_joker" and is_suit(c, "C", rules):
                self.mult += 3
            elif k == "j_scholar" and r == 14:
                self.chips += 20
                self.mult += 4
            elif k == "j_walkie_talkie" and r in (10, 4):
                self.chips += 10
                self.mult += 4
            elif k == "j_fibonacci" and r in (14, 2, 3, 5, 8):
                self.mult += 8
            elif k == "j_even_steven" and r in (2, 4, 6, 8, 10):
                self.mult += 4
            elif k == "j_odd_todd" and r in (14, 3, 5, 7, 9):
                self.chips += 31
            elif k == "j_scary_face" and is_face(c, rules):
                self.chips += 30
            elif k == "j_smiley" and is_face(c, rules):
                self.mult += 5
            elif k == "j_photograph" and first_face:
                self.mult *= 2
            elif k == "j_triboulet" and r in (12, 13):
                self.mult *= 2
            elif k == "j_arrowhead" and is_suit(c, "S", rules):
                self.chips += 50
            elif k == "j_onyx_agate" and is_suit(c, "C", rules):
                self.mult += 7
            elif k == "j_bloodstone" and is_suit(c, "H", rules):
                if self.chance("Bloodstone"):
                    self.mult *= 1.5
            elif k == "j_ancient":
                suit = _suit_in_text(e.effect)
                if suit is None:
                    self.unknown.append("j_ancient: kleur niet in tekst")
                elif is_suit(c, suit, rules):
                    self.mult *= 1.5
            elif k == "j_idol":
                rs = _rank_suit_in_text(e.effect)
                if rs is None:
                    self.unknown.append("j_idol: kaart niet in tekst")
                elif r == rs[0] and is_suit(c, rs[1], rules):
                    self.mult *= 2
            elif k == "j_wee" and r == 2 and e is ctx.jokers[idx]:
                v = self.state.get(idx, e.current("chips"))
                if v is not None:
                    self.state[idx] = v + 8
            elif k == "j_hiker" and e is ctx.jokers[idx]:
                c.perma_bonus += 5
            elif k == "j_ticket" and c.enhancement == "GOLD":
                self.dollars += 4
            elif k == "j_rough_gem" and is_suit(c, "D", rules):
                self.dollars += 1
            elif k == "j_business" and is_face(c, rules):
                if self.chance("Business Card"):
                    self.dollars += 2
        if c.enhancement == "LUCKY" and self.lucky:
            self.dollars += 20

    def _joker_main(self, j: Joker, idx: int, hr: HandResult, played: list[PCard],
                    rules: Rules, name: str, info: HandInfo) -> None:
        ctx = self.ctx
        k = j.key
        c = hr.contains
        scoring = [played[i] for i in hr.scoring]
        add_m = {"j_jolly": ("Pair", 8), "j_zany": ("Three of a Kind", 12),
                 "j_mad": ("Two Pair", 10), "j_crazy": ("Straight", 12), "j_droll": ("Flush", 10)}
        add_c = {"j_sly": ("Pair", 50), "j_wily": ("Three of a Kind", 100),
                 "j_clever": ("Two Pair", 80), "j_devious": ("Straight", 100),
                 "j_crafty": ("Flush", 80)}
        x_m = {"j_duo": ("Pair", 2), "j_trio": ("Three of a Kind", 3),
               "j_family": ("Four of a Kind", 4), "j_order": ("Straight", 3),
               "j_tribe": ("Flush", 2)}
        if k in add_m:
            if add_m[k][0] in c:
                self.mult += add_m[k][1]
        elif k in add_c:
            if add_c[k][0] in c:
                self.chips += add_c[k][1]
        elif k in x_m:
            if x_m[k][0] in c:
                self.mult *= x_m[k][1]
        elif k == "j_joker":
            self.mult += 4
        elif k == "j_half":
            if len(played) <= 3:
                self.mult += 20
        elif k == "j_banner":
            self.chips += 30 * ctx.discards_left
        elif k == "j_mystic_summit":
            if ctx.discards_left == 0:
                self.mult += 15
        elif k == "j_misprint":
            self.mult += 23 if self.chance("Misprint") else 0
        elif k == "j_abstract":
            self.mult += 3 * len(ctx.jokers)
        elif k == "j_gros_michel":
            self.mult += 15
        elif k == "j_cavendish":
            self.mult *= 3
        elif k == "j_supernova":
            self.mult += info.played + 1
        elif k == "j_blackboard":
            if all(is_suit(h, "S", rules, flush_calc=True) or is_suit(h, "C", rules, flush_calc=True)
                   for h in ctx.held):
                self.mult *= 3
        elif k == "j_card_sharp":
            if info.played_this_round > 0:
                self.mult *= 3
        elif k == "j_acrobat":
            if ctx.hands_left == 1:
                self.mult *= 3
        elif k == "j_stuntman":
            self.chips += 250
        elif k == "j_bull":
            self.chips += 2 * max(0, ctx.money + self.dollars)
        elif k == "j_bootstraps":
            self.mult += 2 * max(0, (ctx.money + self.dollars) // 5)
        elif k == "j_flower_pot":
            if _all_suits(scoring, rules):
                self.mult *= 3
        elif k == "j_seeing_double":
            if _seeing_double(scoring, rules):
                self.mult *= 2
        elif k == "j_drivers_license":
            n = j.first_number(r"Currently\s*(\d+)")
            if n is None:
                self.unknown.append("j_drivers_license: aantal niet in tekst")
            elif n >= 16:
                self.mult *= 3
        elif k == "j_loyalty_card":
            if re.search(r"active", j.effect, re.I):
                self.mult *= 4
            elif j.first_number(r"(\d+)\s*remaining") is None:
                self.unknown.append("j_loyalty_card: teller niet in tekst")
        elif k in ("j_ride_the_bus", "j_green_joker", "j_red_card", "j_flash", "j_trousers",
                   "j_erosion", "j_fortune_teller", "j_ceremonial", "j_swashbuckler"):
            v = self.cur(idx, j, "mult")
            if v is not None:
                self.mult += v
        elif k in ("j_popcorn",):
            v = j.current("mult") or j.first_number(r"\+(\d+)\s*Mult")
            if v is None:
                self.unknown.append(f"{k}: geen waarde")
            else:
                self.mult += v
        elif k in ("j_runner", "j_square", "j_blue_joker", "j_castle", "j_stone", "j_wee"):
            v = self.cur(idx, j, "chips")
            if v is not None:
                self.chips += v
        elif k == "j_ice_cream":
            v = j.current("chips") or j.first_number(r"\+(\d+)\s*Chips")
            if v is None:
                self.unknown.append(f"{k}: geen waarde")
            else:
                self.chips += v
        elif k in ("j_stencil", "j_constellation", "j_madness", "j_vampire", "j_hologram",
                   "j_obelisk", "j_lucky_cat", "j_campfire", "j_throwback", "j_caino",
                   "j_yorick", "j_hit_the_road", "j_steel_joker", "j_glass"):
            v = self.cur(idx, j, "xmult")
            if v is not None:
                self.mult *= v
        elif k == "j_ramen":
            v = j.current("xmult") or j.first_number(r"X\s*([\d.]+)")
            if v is None:
                self.unknown.append(f"{k}: geen waarde")
            else:
                self.mult *= v
        elif k in NO_SCORE or k == "j_baseball":
            pass
        else:
            self.unknown.append(f"{k}: nog niet gemodelleerd")


def _suit_in_text(text: str) -> str | None:
    for word, s in SUIT_WORD.items():
        if word in text:
            return s
    return None


def _rank_suit_in_text(text: str) -> tuple[int, str] | None:
    m = re.search(r"(Ace|King|Queen|Jack|10|[2-9]) of (Hearts|Diamonds|Clubs|Spades)", text)
    if not m:
        return None
    return RANK_WORD[m.group(1)], SUIT_WORD[m.group(2)]


def _all_suits(cards: list[PCard], rules: Rules) -> bool:
    have = set()
    wild = 0
    for c in cards:
        if c.debuff:
            continue
        if c.enhancement == "WILD":
            wild += 1
            continue
        for s in ("H", "D", "S", "C"):
            if s not in have and is_suit(c, s, rules):
                have.add(s)
                break
    return len(have) + wild >= 4


def _seeing_double(cards: list[PCard], rules: Rules) -> bool:
    clubs = other = wild = 0
    for c in cards:
        if c.debuff:
            continue
        if c.enhancement == "WILD":
            wild += 1
        elif is_suit(c, "C", rules):
            clubs += 1
        elif any(is_suit(c, s, rules) for s in ("H", "D", "S")):
            other += 1
    if clubs == 0 and wild:
        clubs, wild = 1, wild - 1
    if other == 0 and wild:
        other = 1
    return clubs > 0 and other > 0


def score_hand(ctx: Context) -> Score:
    lo = _Run(ctx, lucky=False)
    lo_total, hr = lo.run()
    hi = _Run(ctx, lucky=True)
    hi_total, _ = hi.run()
    unknown = sorted(set(lo.unknown + hi.unknown))
    rnd = sorted(set(lo.random + hi.random))
    return Score(
        total=lo_total, chips=lo.chips, mult=lo.mult, hand=hr.name, scoring=hr.scoring,
        exact=not unknown and lo_total == hi_total,
        min_total=min(lo_total, hi_total), max_total=max(lo_total, hi_total),
        unknown=unknown, random=rnd,
    )


def score_play(gs: dict[str, Any], play_idx: list[int]) -> Score:
    return score_hand(Context.from_gamestate(gs, play_idx))
