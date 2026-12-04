# Claude Code adapter

Optional. The flow works without it (roles then run in the main session); with it, every role runs as its own sub-agent
on its model, the production guard hook asks before any change to production, and the report has real numbers per pass.

## Install

`install.sh claude` in the repository root does all of this. By hand, from the autotests repository's root:

```bash
A=.claude/skills/qa-flow/adapters/claude-code
mkdir -p .claude/agents .claude/hooks
cp $A/agents/*.md .claude/agents/
cp $A/hooks/prod-guard.sh .claude/hooks/
```

Register the hook in `.claude/settings.json` (the matcher catches every tool, so browser and database MCP servers are
covered too):

```json
{
  "hooks": {
    "PreToolUse": [
      { "matcher": "*", "hooks": [ { "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/prod-guard.sh" } ] }
    ]
  }
}
```

The agents follow the balanced preset (`opus` = strong, `sonnet` = standard). Change `model` and `effort` in their front
matter to match `qa/qa-config.md`.

## The production guard

`hooks/prod-guard.sh` reads the production hosts and names from `qa/qa-config.md` and, before every tool call:

- lets through what only reads: `WebFetch`, a plain `curl`/`wget` GET, opening a production page in the browser,
  screenshots and reading the page;
- asks the tester before everything else that names production: a shell command (any method other than GET, a body, an
  upload, a pipe, `ssh`, `psql`, a test run with a production URL), any click, typing or form input in a browser tab that
  is on production, and any other tool (database, cloud, cluster) whose input names production.

A host matches only as a whole name (`api.example.com` does not match `staging-api.example.com`). It is a safety net on
top of the rules, not a replacement: it cannot see production reached through an IP address, a variable or a script file
it is not shown. Keep the production hosts in the config complete, and do not give the agent production credentials that
can write.

## Statistics

The project's statistics live in `qa/stats/` (see the skill, section "Statistics"). This adapter adds the real
numbers: `qa-stats.py` reads Claude Code's transcripts and keeps a ledger per task in `~/.claude/qa-stats/<key>.jsonl`.
`S=.claude/skills/qa-flow/adapters/claude-code/qa-stats.py`:

- a role run as a sub-agent: `python3 $S record --key PROJ-1 --stage systematic --agent <agentId>`
  (`--pass 2 --reason "..."` for a repeated pass)
- the main session's own work: `python3 $S record --key PROJ-1 --stage main --main --since <start> --until <end>`
- the table: `python3 $S report --key PROJ-1` (`--lang ru` for Russian headers)

Roles: `main`, `planner`, `plan-reviewer`, `systematic`, `explorer`, `automator`, `runner`, `retest`.

After recording, `python3 .claude/skills/qa-flow/stats/stats.py import-claude --task PROJ-1` copies them into
`qa/stats/passes.jsonl`.
