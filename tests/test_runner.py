"""Tests zonder echt spel: een nepspel dat de toestanden van BalatroBot nabootst."""

import json
import random

from balatro_bot.bots import RandomBot
from balatro_bot.client import APIError
from balatro_bot.runner import fixed_seeds, play_run, summarize


def card(i, cost=3):
    return {"id": i, "key": f"x{i}", "cost": {"buy": cost, "sell": 1}}


class FakeGame:
    """Heel klein nepspel: elke blind vergt 2 gespeelde handen; na `lose_at_ante` game over."""

    def __init__(self, lose_at_ante=3, win_at_ante=None, reject_every=0):
        self.lose_at_ante = lose_at_ante
        self.win_at_ante = win_at_ante
        self.reject_every = reject_every
        self.calls = 0
        self.state, self.ante, self.round_num, self.money = "MENU", 0, 0, 0
        self.played, self.won = 0, False

    def gs(self):
        return {
            "state": self.state, "ante_num": self.ante, "round_num": self.round_num,
            "money": self.money, "won": self.won,
            "round": {"hands_left": 4 - self.played, "discards_left": 3, "chips": self.played * 100},
            "blinds": {"small": {"type": "SMALL", "status": "SELECT"}},
            "hand": {"cards": [card(i) for i in range(8)]} if self.state == "SELECTING_HAND" else None,
            "shop": {"cards": [card(0), card(1, cost=99)]} if self.state == "SHOP" else None,
            "pack": {"cards": [card(0)]} if self.state == "SMODS_BOOSTER_OPENED" else None,
        }

    def call(self, method, params=None):
        self.calls += 1
        params = params or {}
        if method == "menu":
            self.state = "MENU"
            return self.gs()
        if method == "start":
            self.state, self.ante, self.round_num, self.money = "BLIND_SELECT", 1, 0, 4
            self.played, self.won = 0, False
            return self.gs()
        if method == "gamestate":
            return self.gs()
        if self.reject_every and self.calls % self.reject_every == 0:
            raise APIError("BAD_REQUEST", "nep-weigering", -32001)
        s = self.state
        if s == "BLIND_SELECT" and method in ("select", "skip"):
            self.state = "SELECTING_HAND" if method == "select" else "BLIND_SELECT"
            if method == "select":
                self.round_num += 1
        elif s == "SELECTING_HAND" and method == "play":
            assert 1 <= len(params["cards"]) <= 5
            self.played += 1
            if self.played >= 2:
                self.played = 0
                if self.ante >= self.lose_at_ante:
                    self.state = "GAME_OVER"
                else:
                    self.state = "ROUND_EVAL"
                    if self.win_at_ante and self.ante >= self.win_at_ante:
                        self.won = True
        elif s == "SELECTING_HAND" and method == "discard":
            pass
        elif s == "ROUND_EVAL" and method == "cash_out":
            self.state, self.money = "SHOP", self.money + 5
        elif s == "SHOP" and method == "buy":
            if "pack" in params:
                self.state = "SMODS_BOOSTER_OPENED"
        elif s == "SHOP" and method == "reroll":
            self.money -= 5
        elif s == "SHOP" and method == "next_round":
            self.state, self.ante = "BLIND_SELECT", self.ante + 1
        elif s == "SMODS_BOOSTER_OPENED" and method == "pack":
            self.state = "SHOP"
        else:
            raise APIError("INVALID_STATE", f"{method} in {s}", -32002)
        return self.gs()


def test_fixed_seeds_are_reproducible():
    a, b = fixed_seeds(5), fixed_seeds(5)
    assert a == b and len(set(a)) == 5 and all(len(s) == 8 for s in a)
    assert fixed_seeds(5, salt=1) != a


def test_random_bot_plays_until_game_over(tmp_path):
    log = tmp_path / "run.jsonl"
    r = play_run(FakeGame(lose_at_ante=3), RandomBot(random.Random(1)), "RED", "WHITE", "AAAA1111", log)
    assert r.outcome == "lost"
    assert r.ante == 3
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert lines[0]["event"] == "start" and lines[-1]["event"] == "end"
    assert all("action" in x for x in lines[1:-1])


def test_win_is_detected():
    r = play_run(FakeGame(lose_at_ante=99, win_at_ante=2), RandomBot(random.Random(2)), "RED", "WHITE", "S")
    assert r.outcome == "won"


def test_rejected_actions_fall_back_and_continue():
    r = play_run(FakeGame(lose_at_ante=2, reject_every=7), RandomBot(random.Random(3)), "RED", "WHITE", "S")
    assert r.outcome == "lost"
    assert r.errors > 0


def test_summary_gate():
    rs = [play_run(FakeGame(), RandomBot(random.Random(i)), "RED", "WHITE", str(i)) for i in range(100)]
    s = summarize(rs)
    assert s["runs"] == 100 and s["crash"] == 0 and s["gate_phase1_passed"]


def test_connection_loss_is_a_crash():
    class Dead:
        def call(self, method, params=None):
            raise ConnectionRefusedError("weg")

    r = play_run(Dead(), RandomBot(), "RED", "WHITE", "S")
    assert r.outcome == "crash"


def test_session_restarts_game_after_crash(tmp_path):
    from balatro_bot.runner import play_session

    class CrashOnce(FakeGame):
        def __init__(self):
            super().__init__(lose_at_ante=2)
            self.alive = True
            self.crashed = False
            self.restarts = 0

        def call(self, method, params=None):
            if not self.alive:
                raise ConnectionRefusedError("spel weg")
            if method == "play" and not self.crashed:
                self.crashed, self.alive = True, False
                raise ConnectionResetError("spel uitgevallen")
            return super().call(method, params)

        def restart(self):
            self.restarts += 1
            self.alive = True

    g = CrashOnce()
    results, crashes = play_session(
        g, lambda s: RandomBot(random.Random(s)), "RED", "WHITE", ["A", "B", "C"], tmp_path,
        game=g, health=lambda: g.alive,
    )
    assert [r.outcome for r in results] == ["lost", "lost", "lost"]
    assert g.restarts == 1
    assert crashes == [{"seed": "A", "detail": crashes[0]["detail"], "step": 1,
                        "retry_outcome": "lost", "reproducible": False}]
    assert (tmp_path / "RED-WHITE-A.crash1.jsonl").exists()


def test_lab_bot_records_full_state(tmp_path):
    from balatro_bot.bots import LabBot

    class LabGame(FakeGame):
        def call(self, method, params=None):
            if method in ("add", "set"):
                return self.gs()
            return super().call(method, params)

    log = tmp_path / "lab.jsonl"
    r = play_run(LabGame(lose_at_ante=2), LabBot(random.Random(5)), "RED", "WHITE", "S", log,
                 record_full=True)
    assert r.outcome == "lost"
    steps = [json.loads(x) for x in log.read_text().splitlines()][1:-1]
    plays = [s for s in steps if s["action"]["method"] == "play"]
    assert plays and all("gs_before" in s and "gs_after" in s for s in plays)
    assert any(s["action"]["method"] == "add" for s in steps)


def test_rule_bot_runs_on_fake_game():
    from balatro_bot.bots import RuleBot

    r = play_run(FakeGame(lose_at_ante=2), RuleBot(random.Random(1)), "RED", "WHITE", "S")
    assert r.outcome == "lost" and r.errors == 0
