# balatro-bot

Een bot die [Balatro](https://www.playbalatro.com/) zo goed mogelijk speelt. Het einddoel: elk deck op elke stake winnen waar dat kan, en advies geven (of overnemen) tijdens je eigen potje.

Het plan met alle fases staat in het projectdocument: [Plan: Balatro-bot die elk deck wint](https://claude.ai/artifact/R3Yd9Fw8JZ8Db8j88LqqRH).

De bot praat met het spel via de mod [BalatroBot](https://github.com/coder/balatrobot), die Balatro bestuurbaar maakt via een lokale HTTP-API op poort 12346.

## Huidige fase: 1, fundament

Een bot die willekeurige geldige zetten doet en elke zet logt. Hij is niet bedoeld om te winnen, maar om te bewijzen dat de hele keten werkt.

**Poort van fase 1:** 100 runs achter elkaar zonder crash of vastlopen, elke run volledig gelogd. De samenvatting toont dit als `gate_phase1_passed: true`.

## Installatie op een Mac

Nodig: Balatro via **Steam** (niet de Apple Arcade- of App Store-versie, die kun je niet modden).

1. Installeer Steam en Balatro, start Balatro één keer gewoon op en sluit het weer af.
2. Haal deze repository binnen en draai het installatiescript:

   ```bash
   git clone https://github.com/Larssielol/balatro-bot.git
   cd balatro-bot
   bash scripts/install_mac.sh
   ```

   Dit installeert uv, Lovely Injector, Steamodded en BalatroBot op de juiste plekken.

3. Start het spel met de bot-API en laat dit venster open:

   ```bash
   uvx balatrobot@1.5.2 serve --fast
   ```

   `--fast` speelt 10x sneller. Laat het weg als je wilt meekijken.

4. Controleer in een tweede terminalvenster de verbinding:

   ```bash
   uv run balatro-bot check
   ```

## Gebruik

```bash
# 100 runs met vaste seeds, Red Deck op White Stake
uv run balatro-bot play --deck RED --stake WHITE --runs 100

# Eén specifieke seed
uv run balatro-bot play --seed ABCD1234

# Laat de bot het spel zelf starten en herstarten als het uitvalt
uv run balatro-bot play --runs 100 --manage-game
```

Met `--manage-game` start de bot Balatro zelf (op 10x snelheid, `--slow` om dat uit te zetten). Valt het spel uit, dan herstart hij het en speelt hij dezelfde seed nog eens. In `summary.json` staat dan bij `game_crashes` hoe vaak dat gebeurde, en of de crash bij die seed opnieuw optrad. Laat Steam open staan tijdens het spelen; anders meldt Balatro `SteamAPI_Init() failed`.

Logs komen in `logs/<datum-tijd>/`: één `.jsonl`-bestand per run (één regel per zet) en een `summary.json` met winstpercentage, gemiddelde ante en de fase-1-poort.

Seeds zijn vast en reproduceerbaar: `--seed-set 0` geeft altijd dezelfde reeks. Zo vergelijken we bots eerlijk op dezelfde runs.

## Ontwikkelen

```bash
uv run --group dev pytest
```

De tests gebruiken een nepspel en hebben Balatro niet nodig.

## Structuur

| Pad | Inhoud |
| --- | --- |
| `src/balatro_bot/client.py` | JSON-RPC-client voor BalatroBot |
| `src/balatro_bot/bots/` | Bots; `random_bot.py` is fase 1 |
| `src/balatro_bot/runner.py` | Speelt runs, logt elke zet, vat resultaten samen |
| `src/balatro_bot/cli.py` | `balatro-bot check` en `balatro-bot play` |
| `scripts/install_mac.sh` | Installatie van mods op macOS |
