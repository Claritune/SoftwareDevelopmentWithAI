# Exercise: Self-Healing CI Harness

Module: Failure triage and logs
Language: Python 3.11+
Agent: GitHub Copilot in VS Code, standing in for an LLM API

## The problem

CI went red. There are hundreds of failing tests, a log far too large to read, and some errors that show up only in the logs while the tests pass. Some failures are real bugs, some are flaky tests, some are wrong tests, and some come from the environment.

Build a harness that turns this into a short list of bugs. For each bug it should propose ready-to-merge fixes, so a developer can choose what ships in minutes.

## What you get

- `url-monitor-service/`: a FastAPI service that monitors URLs in the background, with a pytest suite. It contains seeded defects, and you don't know which ones or how many. Its `README.md` explains how to run it.
- `url-monitor-service/scripts/ci.sh`: the CI pipeline (build, lint, test, production simulation). It writes all evidence to `url-monitor-service/ci-artifacts/`.
- `url-monitor-service/scripts/generate_load.py`: runs the service against a simulated production fleet with the real monitor list (`data/monitors.seed.json`) and client traffic, and produces a large application log (`ci-artifacts/service.log`).
- `url-monitor-service/docs/spec.md`: the functional spec, the source of truth when code and tests disagree. Section 7 describes the log format.

## Requirements

1. Detect problems from test failures and from logs, including logs of runs where all tests pass.
2. Reduce raw failures to distinct bugs. Hundreds of failures may share one cause.
3. Tell real regressions apart from flaky tests, test defects and environment issues.
4. For each bug, produce a report with evidence, root-cause hypotheses and a minimal reproduction.
5. For each bug, create one or more git branches, each with a different candidate fix.
6. Verify every candidate in a deterministic way. The agent does not decide whether its own fix works.
7. Propose a recommended combination of candidates across all bugs.
8. Let a human review the proposals and select one candidate (or none) per bug, quickly.
9. Merge all selected candidates into a new branch and test that branch again.
10. If the new branch still fails, the process can run again from that branch.

## Constraints

- There is no LLM API. Agent steps run in Copilot Chat in VS Code. Design the harness so the Copilot steps could later be replaced by API calls without rewriting it.
- Fix the URL monitor service only through the harness, never by hand.
- The harness must not merge to main or decide on its own what ships.

## Method: QRSPI

Work through each phase and keep its output in `docs/qrspi/`. Have the instructor review your Specify and Plan outputs before you implement.

1. Question: what do you need to know before you can design this? List the open questions and the assumptions you are making.
2. Research: explore the URL monitor service, its tests, its logs and its spec with the agent. What kinds of failure exist? What do the logs look like?
3. Specify: write your own specification of the harness. What does it do, what are its inputs and outputs, what does a human see?
4. Plan: break the work into steps. Decide which parts are deterministic code and which are agent judgment, and how they hand work to each other.
5. Implement: build it, then run it end to end on the URL monitor service.
6. Verify (optional): how do you know your harness found everything?

## Things to think about

- Which work should a script do, and which should the model do?
- The log is too big for the context window. How will the agent use it anyway?
- How will you notice when the agent skips items or claims success it didn't earn?
- What does a developer need to see to choose between two fixes in under two minutes?
- What happens when two good fixes conflict, or one fix reveals a new bug?

## Deliverables

- Your QRSPI documents.
- The harness code and its Copilot configuration (instructions, prompts, agents).
- A live run on the URL monitor service that ends with a tested integration branch, or a clear report explaining what is still failing.

## Out of scope

- Real CI integration. The harness runs locally.
- Merging to main or production rollout.