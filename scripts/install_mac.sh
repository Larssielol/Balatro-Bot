#!/usr/bin/env bash
# Installeert alles wat de bot nodig heeft op een Mac met Balatro via Steam:
#   - uv (Python-gereedschap)
#   - Lovely Injector (laadt mods)
#   - Steamodded (modloader)
#   - BalatroBot (de mod die het spel bestuurbaar maakt)
# Veilig om opnieuw te draaien: bestaande versies worden vervangen.
set -euo pipefail

LOVELY_VERSION="v0.10.0"
SMODS_VERSION="1.0.0-beta-1814a"
BALATROBOT_VERSION="v1.5.2"

GAME_DIR="$HOME/Library/Application Support/Steam/steamapps/common/Balatro"
MODS_DIR="$HOME/Library/Application Support/Balatro/Mods"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

say() { printf '\n==> %s\n' "$1"; }

say "Balatro zoeken"
if [ ! -d "$GAME_DIR/Balatro.app" ]; then
  echo "Balatro niet gevonden in: $GAME_DIR"
  echo "Installeer Balatro via Steam (niet de Apple Arcade- of App Store-versie) en draai dit script opnieuw."
  exit 1
fi
echo "Gevonden: $GAME_DIR"

if [ ! -d "$HOME/Library/Application Support/Balatro" ]; then
  echo "Let op: start Balatro eerst één keer gewoon via Steam en sluit het weer af."
  echo "Daarmee maakt het spel zijn eigen map aan. Draai daarna dit script opnieuw."
  exit 1
fi

say "uv installeren (als het er nog niet is)"
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
uv --version

say "Lovely Injector $LOVELY_VERSION installeren"
case "$(uname -m)" in
  arm64) ARCH="aarch64" ;;
  x86_64) ARCH="x86_64" ;;
  *) echo "Onbekende processor: $(uname -m)"; exit 1 ;;
esac
curl -fL -o "$TMP/lovely.tar.gz" \
  "https://github.com/ethangreen-dev/lovely-injector/releases/download/$LOVELY_VERSION/lovely-$ARCH-apple-darwin.tar.gz"
mkdir -p "$TMP/lovely"
tar -xzf "$TMP/lovely.tar.gz" -C "$TMP/lovely"
DYLIB="$(find "$TMP/lovely" -name liblovely.dylib | head -1)"
if [ -z "$DYLIB" ]; then echo "liblovely.dylib niet gevonden in de download"; exit 1; fi
cp "$DYLIB" "$GAME_DIR/liblovely.dylib"
xattr -d com.apple.quarantine "$GAME_DIR/liblovely.dylib" 2>/dev/null || true
echo "Geplaatst: $GAME_DIR/liblovely.dylib"

mkdir -p "$MODS_DIR"

say "Steamodded $SMODS_VERSION installeren"
curl -fL -o "$TMP/smods.tar.gz" \
  "https://github.com/Steamodded/smods/archive/refs/tags/$SMODS_VERSION.tar.gz"
mkdir -p "$TMP/smods"
tar -xzf "$TMP/smods.tar.gz" -C "$TMP/smods" --strip-components=1
rm -rf "$MODS_DIR/smods"
mv "$TMP/smods" "$MODS_DIR/smods"
echo "Geplaatst: $MODS_DIR/smods"

say "BalatroBot $BALATROBOT_VERSION installeren"
curl -fL -o "$TMP/bb.tar.gz" \
  "https://github.com/coder/balatrobot/archive/refs/tags/$BALATROBOT_VERSION.tar.gz"
mkdir -p "$TMP/bb"
tar -xzf "$TMP/bb.tar.gz" -C "$TMP/bb" --strip-components=1
rm -rf "$MODS_DIR/balatrobot"
mkdir -p "$MODS_DIR/balatrobot/src"
cp "$TMP/bb/balatrobot.json" "$TMP/bb/balatrobot.lua" "$MODS_DIR/balatrobot/"
cp -R "$TMP/bb/src/lua" "$MODS_DIR/balatrobot/src/lua"
echo "Geplaatst: $MODS_DIR/balatrobot"

say "Klaar"
cat <<EOF
Start het spel nu met de bot-API (niet via Steam, dat werkt op de Mac niet met Lovely):

  uvx balatrobot@${BALATROBOT_VERSION#v} serve

Laat dat venster open. Controleer daarna in een tweede terminalvenster:

  uv run balatro-bot check
EOF
