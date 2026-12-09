"""Speelt runs met een bot via BalatroBot en logt elke stap.

Elke run komt in een eigen JSONL-bestand (één regel per zet); `summary.json`
vat de hele sessie samen. Dat is de basis voor alle metingen in latere fases.
"""

from __future__ import annotations

import json
import random
import string
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from balatro_bot.bots.base import Action, Bot
from balatro_bot.client import APIError, Client, GameState

SEED_ALPHABET = string.ascii_uppercase + "123456789"


def fixed_seeds(n: int, salt: int = 0) -> list[str]:
    """Vaste, reproduceerbare set seeds. Dezelfde n en salt geven altijd dezelfde seeds."""
    rng = random.Random(f"balatro-bot-seeds-{salt}")
    return ["".join(rng.choice(SEED_ALPHABET) for _ in range(8)) for _ in range(n)]


@dataclass
class RunResult:
    deck: str
    stake: str
    seed: str
    outcome: str  # "won", "lost", "stuck", "max_steps", "crash"
    ante: int
    round: int
    steps: int
    errors: int
    seconds: float
    detail: str = ""


def _snapshot(gs: GameState) -> dict[str, Any]:
    rnd = gs.get("round") or {}
    blind = next((b.get("name") for b in (gs.get("blinds") or {}).values()
                  if isinstance(b, dict) and b.get("status") in ("CURRENT", "SELECT")), None)
    return {
        "blind": blind,
        "jokers": [c.get("key") for c in ((gs.get("jokers") or {}).get("cards") or [])],
        "state": gs.get("state"),
        "ante": gs.get("ante_num"),
        "round": gs.get("round_num"),
        "money": gs.get("money"),
        "chips": rnd.get("chips"),
        "hands_left": rnd.get("hands_left"),
        "discards_left": rnd.get("discards_left"),
    }


def _is_gamestate(x: Any) -> bool:
    return isinstance(x, dict) and "state" in x


def play_run(
    client: Client,
    bot: Bot,
    deck: str,
    stake: str,
    seed: str,
    log_path: Path | None = None,
    max_steps: int = 3000,
    max_consecutive_errors: int = 5,
    record_full: bool = False,
) -> RunResult:
    t0 = time.monotonic()
    steps = errors = consecutive = 0
    log = log_path.open("w") if log_path else None

    def write(entry: dict[str, Any]) -> None:
        if log:
            log.write(json.dumps(entry) + "\n")

    def result(outcome: str, gs: GameState, detail: str = "") -> RunResult:
        r = RunResult(
            deck=deck, stake=stake, seed=seed, outcome=outcome,
            ante=gs.get("ante_num") or 0, round=gs.get("round_num") or 0,
            steps=steps, errors=errors, seconds=round(time.monotonic() - t0, 2), detail=detail,
        )
        write({"event": "end", **asdict(r)})
        if log:
            log.close()
        return r

    gs: GameState = {}
    try:
        client.call("menu")
        gs = client.call("start", {"deck": deck, "stake": stake, "seed": seed})
        write({"event": "start", "deck": deck, "stake": stake, "seed": seed, "bot": bot.name})

        while steps < max_steps:
            if gs.get("won"):
                return result("won", gs)
            if gs.get("state") == "GAME_OVER":
                return result("lost", gs)

            action: Action | None = bot.choose(gs)
            before = _snapshot(gs)
            gs_before = gs
            try:
                out = client.call(action.method, action.params)
                consecutive = 0
                err = None
            except APIError as e:
                errors += 1
                consecutive += 1
                err = e.name
                out = None
                fb = bot.fallback(gs)
                if fb is not None and consecutive < max_consecutive_errors:
                    try:
                        out = client.call(fb.method, fb.params)
                        action = fb
                    except APIError as e2:
                        errors += 1
                        consecutive += 1
                        err = f"{err}; fallback {e2.name}"
            steps += 1
            gs = out if _is_gamestate(out) else client.call("gamestate")
            entry = {"event": "step", "n": steps, "before": before, "action": action.as_dict(),
                     "error": err, "after": _snapshot(gs)}
            if record_full and action.method == "play" and err is None:
                entry["gs_before"] = gs_before
                entry["gs_after"] = gs
            write(entry)
            if consecutive >= max_consecutive_errors:
                return result("stuck", gs, f"{consecutive} fouten op rij in {gs.get('state')}")
        return result("max_steps", gs)
    except (OSError, ValueError, KeyError, TypeError) as e:
        return result("crash", gs, f"{type(e).__name__}: {e}")


def summarize(results: list[RunResult]) -> dict[str, Any]:
    n = len(results)
    by = lambda o: sum(1 for r in results if r.outcome == o)  # noqa: E731
    antes = [r.ante for r in results]
    return {
        "runs": n,
        "won": by("won"),
        "lost": by("lost"),
        "stuck": by("stuck"),
        "max_steps": by("max_steps"),
        "crash": by("crash"),
        "win_rate": round(by("won") / n, 4) if n else 0.0,
        "avg_ante": round(sum(antes) / n, 2) if n else 0.0,
        "max_ante": max(antes) if antes else 0,
        "api_errors": sum(r.errors for r in results),
        "seconds": round(sum(r.seconds for r in results), 1),
        "gate_phase1_passed": n >= 100 and by("crash") == 0 and by("stuck") == 0,
    }


class Restartable(Protocol):
    restarts: int

    def restart(self) -> None: ...


def play_session(
    client: Client,
    make_bot: Callable[[str], Bot],
    deck: str,
    stake: str,
    seeds: list[str],
    out_dir: Path,
    game: Restartable | None = None,
    health: Callable[[], bool] | None = None,
    on_result: Callable[[int, RunResult], None] | None = None,
    record_full: bool = False,
) -> tuple[list[RunResult], list[dict[str, Any]]]:
    """Speelt alle seeds. Valt het spel uit, dan herstart `game` het en wordt
    dezelfde seed één keer opnieuw gespeeld (met dezelfde bot-keuzes)."""
    results: list[RunResult] = []
    game_crashes: list[dict[str, Any]] = []
    for i, seed in enumerate(seeds, 1):
        log = out_dir / f"{deck}-{stake}-{seed}.jsonl"
        r = play_run(client, make_bot(seed), deck, stake, seed, log_path=log, record_full=record_full)
        if r.outcome == "crash" and game is not None and not (health and health()):
            crash = {"seed": seed, "detail": r.detail, "step": r.steps}
            log.rename(log.with_suffix(".crash1.jsonl"))
            game.restart()
            r = play_run(client, make_bot(seed), deck, stake, seed, log_path=log, record_full=record_full)
            crash["retry_outcome"] = r.outcome
            crash["reproducible"] = r.outcome == "crash"
            game_crashes.append(crash)
            if r.outcome == "crash" and not (health and health()):
                game.restart()
        results.append(r)
        if on_result:
            on_result(i, r)
        if r.outcome == "crash" and game is None and health and not health():
            break
    return results, game_crashes
