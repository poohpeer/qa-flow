# Agent adapters

The flow is plain Markdown and works in any agent that reads skills. An adapter adds sub-agents with a model per role, a
production guard enforced by the agent itself, and statistics.

| Agent | Adapter |
|---|---|
| Claude Code | [claude-code/](claude-code/README.md) |
| Others | None yet: roles run in the main session, the production rules are enforced by the skill text only. Prefer giving the agent read-only production credentials. Contributions welcome. |
