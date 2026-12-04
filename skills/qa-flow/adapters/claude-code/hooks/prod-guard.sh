#!/usr/bin/env bash
# PreToolUse hook of qa-flow: production is read-only.
# Reads the production hosts and names from qa/qa-config.md (rows "Production hosts" and
# "Production databases / clusters / accounts") and asks the tester before any tool call that could change them.
# Reading is let through: plain GET requests, WebFetch, and looking at a production page in the browser.
# Everything else that names production (or acts in a browser tab that is on production) gets "ask". Needs jq.
set -u
input="$(cat)"
dir="${CLAUDE_PROJECT_DIR:-$(pwd)}"
cfg="$dir/qa/qa-config.md"
state="$dir/.claude/.qa-prod-tab"
[ -f "$cfg" ] || exit 0

names="$(grep -E '^\| *(Production hosts|Production databases[^|]*) *\|' "$cfg" | grep -oE '`[^`]+`' | tr -d '`' | grep -vE '^-$' | sort -u)"
[ -z "$names" ] && exit 0

tool="$(jq -r '.tool_name // empty' <<<"$input")"
tin="$(jq -c '.tool_input // {}' <<<"$input")"

ask() {
  jq -n --arg r "qa-flow production guard: $1. Production is read-only; this needs the tester's explicit yes for this exact action." \
    '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask",permissionDecisionReason:$r}}'
  exit 0
}
# A name matches only as a whole host or word: "api.example.com" does not match "staging-api.example.com".
mentions_prod() {
  local t="$1" n re
  while IFS= read -r n; do
    [ -z "$n" ] && continue
    re="$(sed 's/[][\.^$*+?(){}|/]/\\&/g' <<<"$n")"
    grep -qiE -- "(^|[^A-Za-z0-9.-])${re}(\$|[^A-Za-z0-9.-])" <<<"$t" && { echo "$n"; return 0; }
  done <<<"$names"
  return 1
}

case "$tool" in
  WebFetch|WebSearch) exit 0 ;;
  Read|Glob|Grep|LS) exit 0 ;;
  Bash)
    cmd="$(jq -r '.command // empty' <<<"$tin")"
    hit="$(mentions_prod "$cmd")" || exit 0
    # A plain read: curl/wget/dig/host/ping/nslookup only, no method other than GET/HEAD, no body, no upload.
    if grep -qE '^[[:space:]]*(curl|wget|dig|host|nslookup|ping)[[:space:]]' <<<"$cmd" \
       && ! grep -qE '(;|&&|\|\||\||`|\$\()' <<<"$cmd" \
       && ! grep -qiE '(-X|--request)[[:space:]=]*["'"'"']?(POST|PUT|PATCH|DELETE)|(^|[[:space:]])(-d|--data[a-z-]*|-F|--form[a-z-]*|--json|-T|--upload-file|--post-data|--post-file|--method)([[:space:]=]|$)' <<<"$cmd"; then
      exit 0
    fi
    ask "a shell command names production ($hit) and is not a plain read"
    ;;
  *)
    # Browser tools of any MCP server: track whether the tab is on production; any interaction there is asked.
    if grep -qiE 'browser|chrome|playwright|puppeteer' <<<"$tool"; then
      url="$(jq -r '.url // empty' <<<"$tin")"
      short="${tool##*__}"
      if [ "$short" = navigate ] && [ -n "$url" ]; then
        if hit="$(mentions_prod "$url")"; then mkdir -p "$(dirname "$state")"; echo "$hit" > "$state"; else rm -f "$state"; fi
        exit 0
      fi
      action="$(jq -r '.action // empty' <<<"$tin")"
      case "$short:$action" in
        computer:screenshot|computer:zoom|computer:scroll|computer:scroll_to|computer:hover|computer:wait|read_page:*|find:*|get_page_text:*|read_console_messages:*|read_network_requests:*|tabs_context*:*) exit 0 ;;
      esac
      if hit="$(mentions_prod "$tin")"; then ask "a browser action names production ($hit)"; fi
      if [ -f "$state" ]; then ask "a browser action ($short${action:+ $action}) on a production page ($(cat "$state"))"; fi
      exit 0
    fi
    # Any other tool (database, cloud, cluster MCP servers, ...) whose input names production.
    if hit="$(mentions_prod "$tin")"; then ask "the tool $tool names production ($hit)"; fi
    ;;
esac
exit 0
