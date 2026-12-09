from balatro_bot.engine.cards import Joker, PCard
from balatro_bot.engine.score import Context, HandInfo, score_hand

BASE = {
    "High Card": HandInfo(5, 1), "Pair": HandInfo(10, 2), "Two Pair": HandInfo(20, 2),
    "Three of a Kind": HandInfo(30, 3), "Straight": HandInfo(30, 4), "Flush": HandInfo(35, 4),
    "Full House": HandInfo(40, 4), "Four of a Kind": HandInfo(60, 7),
    "Straight Flush": HandInfo(100, 8),
}


def ctx(played, held="", jokers=(), **kw):
    p = [PCard.parse(s) for s in played.split()]
    h = [PCard.parse(s) for s in held.split()]
    return Context(played=p, held=h, jokers=[Joker(k) if isinstance(k, str) else k for k in jokers],
                   hands={k: HandInfo(v.chips, v.mult) for k, v in BASE.items()}, **kw)


def test_pair_of_aces():
    s = score_hand(ctx("AS AH 2C"))
    assert s.hand == "Pair" and s.total == (10 + 11 + 11) * 2 and s.exact


def test_flush_with_joker_and_jolly():
    s = score_hand(ctx("2S 7S 9S JS KS", jokers=["j_joker", "j_droll"]))
    assert s.total == (35 + 2 + 7 + 9 + 10 + 10) * (4 + 4 + 10)


def test_enhancements_and_editions():
    c = ctx("KS KH")
    c.played[0].enhancement = "BONUS"
    c.played[1].edition = "POLYCHROME"
    s = score_hand(c)
    assert s.total == int((10 + 10 + 30 + 10) * (2 * 1.5))


def test_red_seal_and_glass():
    c = ctx("5S")
    c.played[0].seal = "RED"
    c.played[0].enhancement = "GLASS"
    s = score_hand(c)
    assert s.total == (5 + 5 + 5) * (1 * 2 * 2)


def test_held_steel_and_baron():
    c = ctx("2S", held="KH KD")
    c.held[0].enhancement = "STEEL"
    s = score_hand(c)
    s2 = score_hand(ctx("2S", held="KH KD", jokers=["j_baron"]))
    assert s.total == int(7 * 1.5)
    assert s2.total == int(7 * 1.5 * 1.5)


def test_order_matters_add_before_multiply():
    a = score_hand(ctx("2S", jokers=["j_joker", "j_cavendish"]))
    b = score_hand(ctx("2S", jokers=["j_cavendish", "j_joker"]))
    assert a.total == 7 * (1 + 4) * 3
    assert b.total == 7 * (1 * 3 + 4)


def test_blueprint_copies_right_neighbour():
    s = score_hand(ctx("2S", jokers=["j_blueprint", "j_joker"]))
    assert s.total == 7 * 9


def test_lucky_is_random_range():
    c = ctx("2S")
    c.played[0].enhancement = "LUCKY"
    s = score_hand(c)
    assert not s.exact and s.min_total == 7 and s.max_total == 7 * 21


def test_scaling_joker_from_text():
    j = Joker("j_ride_the_bus", effect="This Joker gains +1 Mult per consecutive hand played "
              "without a scoring face card (Currently +3 Mult)")
    s = score_hand(ctx("2S", jokers=[j]))
    assert s.total == 7 * (1 + 4)
    s = score_hand(ctx("KS", jokers=[j]))
    assert s.total == 15 * 1


def test_unknown_joker_marks_uncertain():
    s = score_hand(ctx("2S", jokers=["j_does_not_exist"]))
    assert not s.exact and s.unknown


def test_flint_halves_base():
    s = score_hand(ctx("AS AH", boss="The Flint"))
    assert s.total == (5 + 22) * 1 and not s.exact


def test_plasma_balances():
    s = score_hand(ctx("AS AH", deck="PLASMA"))
    assert s.total == ((32 + 2) // 2) ** 2


def test_vampire_strips_stone_card_which_then_scores_its_rank():
    vamp = Joker("j_vampire", edition="FOIL", effect="... (Currently X1.7 Mult)")
    c = ctx("8S 6H 6D 5C 2S", jokers=[vamp])
    c.played[4].enhancement = "STONE"
    s = score_hand(c)
    assert s.total == int((10 + 6 + 6 + 2 + 50) * (2 * 1.8))


def test_bonus_card_text_is_not_double_counted():
    card = PCard.from_api({"value": {"rank": "7", "suit": "H", "effect": "+7 chips\n+30 extra chips"},
                           "modifier": {"enhancement": "BONUS"}, "state": {}})
    assert card.perma_bonus == 0
    card = PCard.from_api({"value": {"rank": "7", "suit": "H", "effect": "+7 chips\n+10 extra chips"},
                           "modifier": [], "state": []})
    assert card.perma_bonus == 10
