#!/usr/bin/env bash
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RULE_SRC="$SKILL_DIR/templates/t3-global-rule.md"

chmod +x "$SKILL_DIR/budget.py"

mkdir -p "$HOME/.codex/skills" "$HOME/.gemini/config/skills" "$HOME/.gemini/config/rules"
ln -sfn "$SKILL_DIR" "$HOME/.codex/skills/budget-router"
ln -sfn "$SKILL_DIR" "$HOME/.gemini/config/skills/budget-router"

cp "$RULE_SRC" "$HOME/.codex/AGENTS.md"
cp "$RULE_SRC" "$HOME/.gemini/GEMINI.md"
cp "$RULE_SRC" "$HOME/.gemini/config/rules/t3-budget-router.md"

for prof in "$HOME"/.t3/userdata/providers/antigravity/*; do
  if [ -d "$prof/config" ]; then
    ln -sfn "$HOME/.gemini/config/rules" "$prof/config/rules"
    ln -sfn "$HOME/.gemini/GEMINI.md" "$prof/GEMINI.md"
  fi
done

echo "budget-router installed and linked for Codex + Antigravity (T3 Code)."
