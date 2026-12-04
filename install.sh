#!/usr/bin/env bash
# Install the qa-flow skill into the autotests repository (or any directory the tester works in) for one agent.
#   ./install.sh <dir> [claude|codex|dir:<skills-dir>]
# claude: <dir>/.claude/skills, plus the sub-agents and the production guard hook, registered in .claude/settings.json
# codex:  <dir>/.agents/skills
# dir:X:  <dir>/X for any other agent that reads Agent Skills from a directory
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)/skills/qa-flow"
proj="${1:?usage: install.sh <dir> [claude|codex|dir:<skills-dir>]}"
agent="${2:-claude}"
case "$agent" in
  claude) dest="$proj/.claude/skills" ;;
  codex)  dest="$proj/.agents/skills" ;;
  dir:*)  dest="$proj/${agent#dir:}" ;;
  *) echo "unknown agent: $agent" >&2; exit 2 ;;
esac
mkdir -p "$dest"
if [ -e "$dest/qa-flow" ]; then echo "skip: $dest/qa-flow exists (remove it to update)"; else cp -R "$src" "$dest/qa-flow"; echo "installed qa-flow"; fi
if [ "$agent" = claude ]; then
  command -v jq >/dev/null || { echo "jq is needed for the production guard hook; install it and run again" >&2; exit 1; }
  a="$dest/qa-flow/adapters/claude-code"
  mkdir -p "$proj/.claude/agents" "$proj/.claude/hooks"
  for f in "$a"/agents/*.md; do [ -e "$proj/.claude/agents/$(basename "$f")" ] || cp "$f" "$proj/.claude/agents/"; done
  cp "$a/hooks/prod-guard.sh" "$proj/.claude/hooks/prod-guard.sh"; chmod +x "$proj/.claude/hooks/prod-guard.sh"
  s="$proj/.claude/settings.json"; [ -f "$s" ] || echo '{}' > "$s"
  cmd='"$CLAUDE_PROJECT_DIR"/.claude/hooks/prod-guard.sh'
  if jq -e --arg c "$cmd" '[.hooks.PreToolUse[]?.hooks[]?.command] | index($c)' "$s" >/dev/null; then
    echo "production guard already registered"
  else
    tmp="$(mktemp)"
    jq --arg c "$cmd" '.hooks.PreToolUse = ((.hooks.PreToolUse // []) + [{matcher:"*",hooks:[{type:"command",command:$c}]}])' "$s" > "$tmp" && mv "$tmp" "$s"
    echo "production guard registered in .claude/settings.json"
  fi
fi
echo "Done. Ask your agent: \"set up qa-flow\" for the onboarding."
