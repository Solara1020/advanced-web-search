#!/usr/bin/env bash
# Install advanced-web-search into every AI agent found on this machine.
# Scans the known skill directories, installs only where the agent itself exists.
# Usage: ./install.sh [--dry-run] [--project] [--only claude,zcode]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL="advanced-web-search"
DRY_RUN=0
PROJECT=0
ONLY=""

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --project) PROJECT=1 ;;
    --only) ONLY="$2"; shift ;;
    *) echo "unknown option: $1"; exit 1 ;;
  esac
  shift
done

# name|skill_dir — the parent of "skills" existing means that agent is installed here.
if [ "$PROJECT" -eq 1 ]; then
  TARGETS="project|$PWD/.agents/skills"
else
  TARGETS="agents|$HOME/.agents/skills
claude|$HOME/.claude/skills
zcode|$HOME/.zcode/skills
trae|$HOME/.trae/skills
trae-cn|$HOME/.trae-cn/skills
qoder|$HOME/.qoder/skills
qoder-cn|$HOME/.qoder-cn/skills
cursor|$HOME/.cursor/skills
copilot|$HOME/.copilot/skills
gemini|$HOME/.gemini/skills
codex|$HOME/.codex/skills
roo|$HOME/.roo/skills
opencode|$HOME/.config/opencode/skills
openclaw|$HOME/.openclaw/skills
windsurf|$HOME/.codeium/windsurf/skills"
fi

ITEMS="SKILL.md scripts references evals config.example.json LICENSE"

echo "$TARGETS" | while IFS='|' read -r key dir; do
  [ -z "$key" ] && continue
  if [ -n "$ONLY" ] && [[ ",$ONLY," != *",$key,"* ]]; then continue; fi

  parent="$(dirname "$dir")"
  dst="$dir/$SKILL"

  # ~/.agents/skills is the shared location: create it even when empty.
  if [ ! -d "$parent" ] && [ "$key" != "agents" ]; then
    printf 'skip    %-11s (agent not installed)\n' "$key"
    continue
  fi

  if [ "$DRY_RUN" -eq 1 ]; then
    printf 'dry-run %-11s -> %s\n' "$key" "$dst"
    continue
  fi

  mkdir -p "$dst"
  for it in $ITEMS; do
    [ -e "$ROOT/$it" ] || continue
    if [ -d "$ROOT/$it" ]; then
      if command -v rsync >/dev/null 2>&1; then
        rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$ROOT/$it/" "$dst/$it/"
      else
        rm -rf "$dst/$it"
        cp -R "$ROOT/$it" "$dst/$it"
        find "$dst/$it" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
        find "$dst/$it" -name '*.pyc' -delete 2>/dev/null || true
      fi
    else
      cp "$ROOT/$it" "$dst/$it"
    fi
  done
  # Agent Skills spec: no README inside the skill dir, whatever the language.
  rm -f "$dst"/README*.md
  printf 'install %-11s -> %s\n' "$key" "$dst"
done

if [ "$DRY_RUN" -eq 1 ]; then
  echo
  echo "dry-run complete; nothing was copied."
else
  echo
  echo "Done. Next: pip install requests beautifulsoup4 jieba"
  echo "Check: python \"$HOME/.agents/skills/$SKILL/scripts/check_docs.py\""
fi
