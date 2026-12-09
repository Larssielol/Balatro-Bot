"""Opdrachtregel: `balatro-bot check` en `balatro-bot play`."""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from balatro_bot.bots import BOTS
from balatro_bot.client import DECKS, STAKES, BalatroClient
from balatro_bot.game import GameManager
from balatro_bot.runner import fixed_seeds, play_session, summarize


def cmd_check(args: argparse.Namespace) -> int:
    client = BalatroClient(port=args.port)
    if not client.health():
        print(f"Geen verbinding met BalatroBot op {client.url}.")
        print("Start het spel eerst met: uvx balatrobot@1.5.2 serve --fast")
        return 1
    gs = client.call("gamestate")
    print(f"Verbonden met BalatroBot op {client.url}. Toestand: {gs.get('state')}")
    return 0


def cmd_play(args: argparse.Namespace) -> int:
    client = BalatroClient(port=args.port)
    out_dir = Path(args.log_dir) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    game = None
    if args.manage_game:
        game = GameManager(client, fast=not args.slow, log_dir=out_dir / "game")
        print("Balatro starten...")
        game.start()
    elif not client.health():
        print(f"Geen verbinding met BalatroBot op {client.url}. "
              "Start het spel, of gebruik --manage-game.")
        return 1

    seeds = args.seed or fixed_seeds(args.runs, salt=args.seed_set)

    def show(i: int, r) -> None:
        print(f"[{i}/{len(seeds)}] {r.seed}: {r.outcome:9} ante {r.ante} "
              f"({r.steps} zetten, {r.errors} fouten, {r.seconds}s) {r.detail}", flush=True)

    try:
        results, crashes = play_session(
            client, lambda seed: BOTS[args.bot](rng=random.Random(seed)),
            args.deck, args.stake, seeds, out_dir,
            game=game, health=client.health, on_result=show,
            record_full=args.record or args.bot == "lab",
        )
    finally:
        if game and not args.keep_game:
            game.stop()

    summary = {"bot": args.bot, "deck": args.deck, "stake": args.stake,
               "seed_set": args.seed_set, **summarize(results),
               "game_crashes": len(crashes),
               "game_crashes_reproducible": sum(c["reproducible"] for c in crashes),
               "crash_details": crashes,
               "results": [asdict(r) for r in results]}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    s = {k: v for k, v in summary.items() if k != "results"}
    print(json.dumps(s, indent=2))
    print(f"Logs: {out_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="balatro-bot")
    p.add_argument("--port", type=int, default=12346)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="Controleer de verbinding met BalatroBot")

    pl = sub.add_parser("play", help="Speel runs en log ze")
    pl.add_argument("--bot", choices=sorted(BOTS), default="random")
    pl.add_argument("--deck", choices=DECKS, default="RED")
    pl.add_argument("--stake", choices=STAKES, default="WHITE")
    pl.add_argument("--runs", type=int, default=100)
    pl.add_argument("--seed-set", type=int, default=0,
                    help="Welke vaste set seeds (zelfde getal = zelfde seeds)")
    pl.add_argument("--seed", action="append", help="Speel specifieke seed(s)")
    pl.add_argument("--log-dir", default="logs")
    pl.add_argument("--record", action="store_true",
                    help="Sla bij elke gespeelde hand de volledige speltoestand op (lab doet dit altijd)")
    pl.add_argument("--manage-game", action="store_true",
                    help="Start Balatro zelf en herstart het als het uitvalt")
    pl.add_argument("--slow", action="store_true", help="Met --manage-game: zonder --fast")
    pl.add_argument("--keep-game", action="store_true",
                    help="Met --manage-game: laat het spel na afloop draaien")

    va = sub.add_parser("validate", help="Vergelijk de rekenkern met opgenomen echte scores")
    va.add_argument("paths", nargs="+")
    va.add_argument("--show", type=int, default=15)
    va.add_argument("--out")

    args = p.parse_args(argv)
    if args.cmd == "validate":
        from balatro_bot.validate import main as vmain
        return vmain(args.paths, args.show, args.out)
    return {"check": cmd_check, "play": cmd_play}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
