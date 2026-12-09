"""Vergelijk de rekenkern met echte scores uit opgenomen runs.

Gebruik: balatro-bot validate logs/<map> [--show 15]
Werkt op de .jsonl-bestanden die de labbot (of --record) maakt.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from balatro_bot.engine.score import score_play


def _actual(step: dict[str, Any]) -> int | None:
    before = ((step["gs_before"].get("round") or {}).get("chips")) or 0
    after = ((step["gs_after"].get("round") or {}).get("chips"))
    if after is None or after < before:
        return None
    return int(after - before)


def _describe(gs: dict[str, Any], idx: list[int]) -> dict[str, Any]:
    hand = ((gs.get("hand") or {}).get("cards")) or []
    def card(c):
        v, m = c.get("value") or {}, c.get("modifier") or {}
        bits = [f"{v.get('rank')}{v.get('suit')}"] + [str(m[k]) for k in ("enhancement", "edition", "seal") if m.get(k)]
        if (c.get("state") or {}).get("debuff"):
            bits.append("debuff")
        return "/".join(bits)
    return {
        "played": [card(hand[i]) for i in idx],
        "held": [card(c) for i, c in enumerate(hand) if i not in idx],
        "jokers": [f"{j.get('key')}{'/' + (j.get('modifier') or {}).get('edition') if (j.get('modifier') or {}).get('edition') else ''}"
                   f"{' (debuff)' if (j.get('state') or {}).get('debuff') else ''}: {(j.get('value') or {}).get('effect', '')[:90]}"
                   for j in ((gs.get("jokers") or {}).get("cards") or [])],
        "boss": [b.get("name") for b in (gs.get("blinds") or {}).values()
                 if isinstance(b, dict) and b.get("status") == "CURRENT"],
    }


def validate(paths: list[Path], show: int = 15) -> dict[str, Any]:
    files: list[Path] = []
    for p in paths:
        files += sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
    total = exact_n = exact_ok = range_n = range_ok = unknown_n = no_actual = 0
    mismatches: list[dict[str, Any]] = []
    unknown_reasons: Counter[str] = Counter()
    for f in files:
        for line in f.open():
            step = json.loads(line)
            if step.get("event") != "step" or "gs_before" not in step:
                continue
            total += 1
            idx = step["action"]["params"]["cards"]
            actual = _actual(step)
            if actual is None:
                no_actual += 1
                continue
            s = score_play(step["gs_before"], idx)
            if s.unknown:
                unknown_n += 1
                unknown_reasons.update(s.unknown)
                continue
            if s.exact:
                exact_n += 1
                ok = s.total == actual
                exact_ok += ok
            else:
                range_n += 1
                ok = s.min_total <= actual <= s.max_total
                range_ok += ok
            if not ok:
                mismatches.append({
                    "file": f.name, "step": step["n"], "actual": actual,
                    "predicted": s.total if s.exact else [s.min_total, s.max_total],
                    "hand": s.hand, "chips_mult": [round(s.chips, 2), round(s.mult, 2)],
                    **_describe(step["gs_before"], idx),
                })
    report = {
        "hands": total,
        "no_actual_score": no_actual,
        "uncertain_unknown_joker": unknown_n,
        "exact_checked": exact_n,
        "exact_correct": exact_ok,
        "exact_accuracy": round(exact_ok / exact_n, 4) if exact_n else None,
        "random_checked": range_n,
        "random_in_range": range_ok,
        "unknown_reasons": unknown_reasons.most_common(20),
        "mismatches_total": len(mismatches),
        "mismatches": mismatches[:show],
    }
    return report


def main(paths: list[str], show: int, out: str | None) -> int:
    report = validate([Path(p) for p in paths], show=show)
    text = json.dumps(report, indent=1, ensure_ascii=False)
    if out:
        Path(out).write_text(text)
    print(text)
    return 0
