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
from balatro_bot.runner import fixed_seeds, play_run, summarize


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
    if not client.health():
        print(f"Geen verbinding met BalatroBot op {client.url}. Draai eerst `balatro-bot check`.")
        return 1

    seeds = args.seed or fixed_seeds(args.runs, salt=args.seed_set)
    out_dir = Path(args.log_dir) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for i, seed in enumerate(seeds, 1):
        bot = BOTS[args.bot](rng=random.Random(seed))
        r = play_run(client, bot, args.deck, args.stake, seed,
                     log_path=out_dir / f"{args.deck}-{args.stake}-{seed}.jsonl")
        results.append(r)
        print(f"[{i}/{len(seeds)}] {seed}: {r.outcome:9} ante {r.ante} "
              f"({r.steps} zetten, {r.errors} fouten, {r.seconds}s) {r.detail}")
        if r.outcome == "crash" and not client.health():
            print("Verbinding met het spel verloren; sessie gestopt.")
            break

    summary = {"bot": args.bot, "deck": args.deck, "stake": args.stake,
               "seed_set": args.seed_set, **summarize(results),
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

    args = p.parse_args(argv)
    return {"check": cmd_check, "play": cmd_play}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
