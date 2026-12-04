# Test plan: <KEY> <title>

| | |
|---|---|
| Level | light / medium / heavy, and why |
| Build / commit under test | branch, commit |
| Environment | test environment URL, data, accounts |

## Scope

In scope: ...

Out of scope (and why): ...

## Risks

| Risk | Impact | How it is tested |
|---|---|---|

## Techniques

Which techniques are used where (equivalence classes, boundary values, decision tables, state transitions, pairwise,
error guessing).

## Test cases

| ID | Title | Priority | Preconditions | Steps | Expected | Requirement | Automate |
|---|---|---|---|---|---|---|---|
| TC-1 | | P1 | | | | R1 | yes |

## Traceability

| Requirement | Cases |
|---|---|
| R1 | TC-1 |

## Regression area

Existing behavior the change can break, and the existing autotests that cover it (tags).

## Autotests to write

## Open questions

## Exit criteria

All P1 cases pass; no open bug of severity critical or major; the chosen autotest scope is green or every failure is triaged.
