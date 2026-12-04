# qa-flow

A QA flow for a tester working with an AI coding agent, packaged as an [Agent Skill](https://agentskills.io). The agent
does the legwork of testing; the tester decides.

1. **Task.** Give a task key, or describe what you are going to test and confirm the drafted task.
2. **Code.** The agent pulls the fresh code of the task's branch and reads what changed.
3. **Level.** light, medium or heavy, recommended from the risk and size of the change; you confirm.
4. **Test plan and test design.** Scope, risks, techniques, cases with priorities, traceability, regression area.
5. **Open questions** from the requirements and the code.
6. **Briefing.** What will be checked, where and how; you say go.
7. **Manual testing by the agent** in the browser and over the API, with evidence and bug drafts. Heavy tasks get a
   second, independent exploratory pass on a strong model.
8. **Autotests.** Written for the cases and every bug, pushed to the autotests repository after each test. Before any
   run the agent proposes scopes from the change ("only the checkout UI changed: run `@ui-checkout`, about 3 min") and
   you pick one.
9. **Report**, then one question: open the found bugs in the tracker?

## Safety

- **Production is read-only** on every level: the skill's hard rules, every role's brief, the instructions block in your
  repository, and (in Claude Code) a hook that asks before any tool call that could change a production host from your
  config. A change on production happens only after your explicit yes to that one action.
- **The tracker is read-only** during the work. A task is created only from your confirmed description; bugs are filed
  only at the end, the ones you choose.
- Only the test accounts from the config are used; the agent never types a real password.

## Models

Works with any agent and model. The onboarding detects yours and maps two tiers, strong and standard, with an effort per
role, from a preset:

| Role | Economy | Balanced (default) | Max |
|---|---|---|---|
| Test plan and design | standard, high | strong, medium | strong, high |
| Plan review (medium, heavy) | strong, medium | strong, medium | strong, high |
| Systematic manual pass | standard, medium | standard, high | strong, high |
| Exploratory pass (heavy) | strong, medium | strong, high | strong, high |
| Writing autotests | standard, medium | standard, medium | standard, high |
| Running and triaging autotests | standard, high | strong, medium | strong, high |

Why: the model sets the ceiling (subtle defects, test design), the effort sets the thoroughness (no skipped steps), so
low effort is never used. A second pass gains most from a different model and a different charter. The flow records
which pass found which bug, so after about ten tasks you can see whether to move to economy or max.

## Statistics dashboard

Every pass and every bug is recorded in `qa/stats/` of the autotests repository, and `qa/stats/index.html` is rebuilt
at the end of each task: bugs per pass by role and model, what only one pass found, tokens per bug, false positives,
the value of the second pass, escaped bugs per preset, the trend, and recommendations once there is enough data (10
tasks). It is one offline HTML file with a light and a dark theme. Script: `skills/qa-flow/stats/stats.py` (Python 3,
no dependencies).

## Install

```bash
git clone https://github.com/poohpeer/qa-flow
```

```bash
qa-flow/install.sh /path/to/autotests-repo claude
```

```bash
qa-flow/install.sh /path/to/autotests-repo codex
```

```bash
qa-flow/install.sh /path/to/autotests-repo dir:.your-agent/skills
```

`claude` also installs the sub-agents and registers the production guard in `.claude/settings.json` (needs `jq`). No
autotests repository yet? Install into an empty directory; the onboarding creates the project and its git repository.

Then ask your agent: **"set up qa-flow"**. It asks about the tracker, the agent and models, the code under test, the
autotests project, the test environment, production and the language, and writes `qa/qa-config.md`.

After that: **"test PROJ-123"**, or **"I'm going to test the new checkout discounts"**.

## Inside

| Path | What |
|---|---|
| `skills/qa-flow/SKILL.md` | The flow and its hard rules. |
| `skills/qa-flow/roles/` | Briefs of the roles: planner, plan-reviewer, systematic, explorer, automator, runner. |
| `skills/qa-flow/templates/` | Config, test plan, bug report, test report, instructions block. |
| `skills/qa-flow/stats/stats.py` | Statistics store and dashboard. |
| `skills/qa-flow/adapters/claude-code/` | Sub-agents, the production guard hook, statistics. |

A sibling for developers: [coding-flow](https://github.com/poohpeer/coding-flow).

## License

MIT, see `LICENSE`.
