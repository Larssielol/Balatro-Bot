from balatro_bot.engine.cards import PCard
from balatro_bot.engine.hands import Rules, evaluate


def ev(spec, rules=None, **mods):
    cards = [PCard.parse(s) for s in spec.split()]
    for i, kw in mods.items():
        for k, v in kw.items():
            setattr(cards[int(i[1:])], k, v)
    return evaluate(cards, rules)


def test_basic_hands():
    assert ev("AS").name == "High Card"
    assert ev("AS AH").name == "Pair"
    assert ev("AS AH KS KH").name == "Two Pair"
    assert ev("AS AH AD").name == "Three of a Kind"
    assert ev("2S 3H 4D 5C 6S").name == "Straight"
    assert ev("AS 2H 3D 4C 5S").name == "Straight"
    assert ev("TS JH QD KC AS").name == "Straight"
    assert ev("2S 7S 9S JS KS").name == "Flush"
    assert ev("AS AH AD KC KS").name == "Full House"
    assert ev("AS AH AD AC KS").name == "Four of a Kind"
    assert ev("9S TS JS QS KS").name == "Straight Flush"
    assert ev("QS KS AS 2S 3S").name == "Flush"  # geen wrap-around


def test_scoring_cards_only_the_hand():
    r = ev("AS AH 7D 2C 9S")
    assert r.name == "Pair" and r.scoring == [0, 1]
    r = ev("2C 9S KD")
    assert r.name == "High Card" and r.scoring == [2]


def test_high_card_tiebreak_by_suit():
    assert ev("KD KS").name == "Pair"
    r = ev("KD 2C")
    assert r.scoring == [0]


def test_contains():
    r = ev("AS AH AD 2C 3S")
    assert {"Three of a Kind", "Pair", "High Card"} <= r.contains
    assert "Two Pair" not in r.contains
    r = ev("AS AH AD KC KS")
    assert {"Full House", "Three of a Kind", "Two Pair", "Pair"} <= r.contains
    r = ev("AS AH AD AC KS")
    assert {"Four of a Kind", "Three of a Kind", "Pair"} <= r.contains
    assert "Two Pair" not in r.contains


def test_four_fingers_and_shortcut():
    r = ev("2S 7S 9S JS KH", Rules(four_fingers=True))
    assert r.name == "Flush" and r.scoring == [0, 1, 2, 3]
    assert ev("2S 3H 4D 5C", Rules(four_fingers=True)).name == "Straight"
    assert ev("2S 4H 6D 8C TS", Rules(shortcut=True)).name == "Straight"
    assert ev("2S 4H 6D 8C TS").name == "High Card"


def test_wild_smeared_and_stone():
    r = ev("2S 7S 9S JS KH", c4={"enhancement": "WILD"})
    assert r.name == "Flush"
    assert ev("2D 7H 9D JH KD", Rules(smeared=True)).name == "Flush"
    r = ev("AS AH 5C", c2={"enhancement": "STONE", "rank": None, "suit": None})
    assert r.name == "Pair" and r.scoring == [0, 1, 2]


def test_debuffed_cards_still_form_flush():
    assert ev("2S 7S 9S JS KS", c0={"debuff": True}).name == "Flush"


def test_splash_scores_everything():
    assert ev("AS AH 7D 2C 9S", Rules(splash=True)).scoring == [0, 1, 2, 3, 4]
