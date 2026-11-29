#!/usr/bin/env sh
# Link every skill in this repo into ~/.claude/skills and install the leadhunter command.
set -e
repo="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$HOME/.claude/skills"
for d in "$repo"/skills/*/; do
  name="$(basename "$d")"
  if [ -e "$HOME/.claude/skills/$name" ]; then
    echo "skip  $name (already exists)"
  else
    ln -s "$d" "$HOME/.claude/skills/$name"
    echo "link  $name"
  fi
done
python3 -m pip install -e "$repo"
echo "Done. Optional: pip install playwright openpyxl && python3 -m playwright install chromium"
