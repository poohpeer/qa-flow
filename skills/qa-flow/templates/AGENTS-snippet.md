<!-- Add this block to the autotests repository's agent instructions file (AGENTS.md, CLAUDE.md, GEMINI.md or a Cursor rule). -->

## Testing goes through `qa-flow`

When the tester asks to test, verify or QA something, run the `qa-flow` skill first. Settings: `qa/qa-config.md`.

## Production is read-only

Never change anything on production (the hosts, databases and accounts in `qa/qa-config.md`, or anything that looks like
production): no forms, no state-changing clicks, no POST/PUT/PATCH/DELETE, no writes to a database, no deploys, restarts
or new accounts. Reading is allowed. The only exception is the tester's explicit "yes" to one exact action, asked right
before it. Unsure whether it is production or a write: treat it as both, and ask.

## The tracker is read-only during the work

No comments, statuses or fields. A task is created only when the tester described the work without a key and confirmed
the draft; bugs are filed only at the end, after the tester says which ones.

## Script mode, not step by step

Several operations followed by an analysis of their output: write one script, run it once, print only the reduced
result. Direct tool calls only for a single call, a step that needs judgment between calls, a connector-only service, or
a write that needs approval. Raw data goes to files, not into the context.
