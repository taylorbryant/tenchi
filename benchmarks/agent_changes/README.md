# Tenchi coding-agent benchmark v3

This benchmark measures whether a coding agent can turn a user-style backend
request into a production-shaped Tenchi change without human rescue. It is a
repository development tool, not part of the published framework or an agent
leaderboard.

Every run starts from a newly rendered Tenchi scaffold in a disposable Git
repository. A task may overlay repository-owned starting files that model an
existing application or provide an infrastructure adapter. The harness applies
those files before dependency synchronization and the immutable baseline
commit. The agent receives only that starting application, its generated
`AGENTS.md`, and `TASK.md`.

The harness runs changed tests and verifies the submitted application against
the immutable starting commit. It then runs the withheld acceptance tests
from a separate temporary directory. This keeps evaluator files out of the
source receipt, project lint, type checks, and project pytest collection.

The task digest covers the starting configuration, fixtures, hidden tests,
evaluator, and current framework source. Changes produce a new benchmark
identity. Task format version 3 keeps the version 1 result protocol.

See the [jobs and tools walkthrough](adoption.md) for measured setup and
evaluation times from scripted replays, along with limits on interpreting them.

## Choose a task

| Minimal starter | Full starter | What to compare |
| --- | --- | --- |
| `adopt_todos_tool` | `list_todos_tool` | Expose existing behavior as a read-only tool. |
| `adopt_todo_jobs` | `queue_todo_notification` | Enqueue a validated job in the same SQLite transaction as creation. |
| `evolve_owner_todos` | | Persist priority, migrate existing rows, and prevent cross-user updates. |

The first two pairs share behavioral acceptance tests. The minimal tasks also
require the initial composition, manifest, and policy stage. The other full
starter tasks cover completion, declared errors, optional descriptions,
owner-scoped reads, durable idempotency, and missing tool registration.

The description and priority fixtures reserve the response fields before
the starting commit. Tenchi classifies new response properties as breaking.
These tasks can therefore add optional request fields, storage, and behavior
without requiring an incompatible change or a weaker gate.

Each task has one narrow user outcome. A passing result means the submitted
change satisfied that task's hidden acceptance checks and Tenchi's verification
policy. It does not prove that the agent, model, or framework handles arbitrary
backend work.

## Keep the agent isolated

Hidden tests are absent from the prepared workspace until evaluation. Configure
the agent's filesystem sandbox so it can read and write only that workspace.
Running an agent with access to this Tenchi checkout would let it inspect the
hidden evaluator and invalidates the result.

The generated workspace installs the current Tenchi checkout through a local
file dependency. Do not count dependency synchronization as agent time; the
harness completes `uv sync` before creating the baseline commit.

## List tasks

```sh
uv run python -m benchmarks.agent_changes list
uv run python -m benchmarks.agent_changes list --json
```

## Run an agent command

The integrated runner sends the task prompt to the agent command on standard
input and sets `TENCHI_BENCHMARK_TASK`, `TENCHI_BENCHMARK_PROMPT_PATH`, and
`TENCHI_BENCHMARK_WORKSPACE`. The command runs with the prepared application as
its working directory:

```sh
uv run python -m benchmarks.agent_changes run complete_todo \
  --output /tmp/tenchi-complete-todo-run-1.json \
  --agent-label agent-name \
  --interface mcp \
  --attempt 1 \
  --interventions 0 \
  /tmp/tenchi-complete-todo-run-1 \
  -- agent-command-that-reads-stdin
```

Options may appear before or after the task and workspace. The `--` separator
is required because everything after it belongs to the agent command.

For example, the installed Codex CLI can run a CLI-only baseline with:

```sh
uv run python -m benchmarks.agent_changes run \
  --output /tmp/tenchi-get-todo-run-1.json \
  --agent-label codex-default \
  --interface cli \
  --attempt 1 \
  --interventions 0 \
  get_todo \
  /tmp/tenchi-get-todo-run-1 \
  -- \
  codex exec \
    --ephemeral \
    --ignore-user-config \
    --approve-for-me \
    -
```

`--approve-for-me` already selects Codex's workspace-write sandbox. Do not
combine it with Codex's separate `--sandbox` option.

The harness deliberately does not prescribe a model vendor or agent CLI. Use a
small adapter when the selected agent cannot receive its prompt on standard
input.

Agent standard output and error remain attached to the invoking terminal and
are never copied into the result. The versioned result contains only task and
agent labels, a content digest identifying the exact task corpus, timing and
intervention counts, an optional runner-reported token count, changed paths,
stable evaluator statuses, and exit codes. It never contains prompts,
application values, hidden-test failures, or agent logs.

The integrated harness is vendor-neutral and cannot infer token usage from an
arbitrary agent command. When the agent reports its total only after exiting,
record it atomically in the completed result:

```sh
uv run python -m benchmarks.agent_changes record-usage \
  /tmp/tenchi-get-todo-run-1.json \
  --token-count 58662
```

`token_count` is the total reported by the selected agent runtime. Tokenizers
and cache accounting differ, so compare it only within a consistently labeled
agent and model configuration. Externally managed runs may pass
`--agent-token-count` directly to `evaluate`.

The complete list, state, result, and summary shapes are retained in
`protocol-v1.json`. Bump the benchmark protocol version and retain the previous
snapshot before making a breaking or ambiguous machine-readable change.

Evaluation uses the harness interpreter and its pytest configuration.
`TASK.md`, `AGENTS.md`, `.mcp.json`, `.gitignore`, `pyproject.toml`, and
`uv.lock` are protected. `tenchi.toml` is also protected except for the
specific adoption change described below.

## Understand task-owned starting files

Each version 3 task declares `scaffold = "minimal"` or `scaffold = "full"`.
Ordinary tasks set `adopt = ""`. A minimal task may instead specify
`adopt = "tools"` or `adopt = "jobs"`. The submission must add that exact
boolean `true` stage under `[verify]` and preserve all other policy values.
Comments and key order do not affect this comparison.

The `fixture` field is empty or names a directory of starting files. Fixture
and hidden-test paths resolve within their task, or within `tasks/_shared/`
for paths beginning with `_shared/`. Only the fixture enters the starting
workspace. Both sets of bytes contribute to the task digest.

Fixtures cannot contain symlinks, hidden acceptance-test paths, Git or virtual
environment state, or protected benchmark inputs. They are starting code, not
answer code: the task prompt tells the agent what the supplied pieces do and
the agent must still compose, test, and verify the requested behavior.

## Manage an external run

Use separate preparation and evaluation when another system owns the agent
process. Keep the state file outside the agent's workspace and do not grant the
agent permission to read or change it:

```sh
uv run python -m benchmarks.agent_changes prepare get_todo \
  /tmp/tenchi-get-todo-run-1 \
  --state /tmp/tenchi-get-todo-run-1.state.json

# Run the isolated agent in /tmp/tenchi-get-todo-run-1.

uv run python -m benchmarks.agent_changes evaluate \
  --state /tmp/tenchi-get-todo-run-1.state.json \
  --output /tmp/tenchi-get-todo-run-1.json \
  --agent-label agent-name \
  --interface cli \
  --agent-status passed \
  --agent-exit-code 0 \
  --agent-duration 420 \
  --agent-token-count 58662 \
  --attempt 1 \
  --interventions 0
```

An externally managed run is scored from the supplied metadata and evaluator
evidence. Use `--agent-status external` only when the surrounding system cannot
report the process outcome; such a run can pass evaluation but is not counted
as first-pass evidence.

Evaluation runs every changed `test_*.py` file explicitly and runs historical
verification before running hidden tests. The harness removes the temporary
test directory after evaluation. For debugging, the original templates remain
in the benchmark checkout. Prepare a fresh workspace for each measured run.

## Aggregate repetitions

Run every task at least three times before drawing conclusions. Aggregate the
versioned results without exposing their application workspaces:

```sh
uv run python -m benchmarks.agent_changes report \
  /tmp/tenchi-complete-todo-run-1.json \
  /tmp/tenchi-complete-todo-run-2.json \
  /tmp/tenchi-complete-todo-run-3.json
```

`ok` requires an acceptable agent process outcome, an unchanged task prompt, at
least one passing agent-authored changed test file, passing hidden tests, and a
valid passing `tenchi verify` JSON receipt. The task digest prevents results
from different revisions of the same named task from being aggregated together.
`first_pass` additionally requires attempt 1 and zero human interventions.
Pass rates diagnose workflow friction; they are not broad claims about a model's
coding ability.

For a paired comparison, keep the agent label, model, interface, time limit,
and intervention policy fixed. Record active human review time separately
from agent time. Start when opening the diff, stop after deciding whether the
behavior and tests meet the prompt, and omit interruptions. Supply one
`--review-seconds` per result in the same order.

```sh
uv run python -m benchmarks.agent_changes report \
  /tmp/tools-minimal-1.json /tmp/tools-full-1.json \
  --review-seconds 240 --review-seconds 190
```

The text report groups results by task and digest and shows intervention
totals, median agent time, median reported tokens with sample counts, and
median review time when supplied. Missing token counts are excluded. Review
times stay outside the JSON protocol and the agent workspace. Record any
confusing step separately so that a timing difference can be investigated.

Normal CI tests the task loader, workspace isolation, process lifecycle,
payload schemas, hidden-test syntax, and report aggregation. It does not invoke
a model. Real runs belong in a deliberate manual or scheduled workflow with an
explicit model and cost budget.

The harness executes agent-written application code during evaluation. Treat
benchmark workspaces as untrusted and run manual or scheduled evaluations in a
disposable operating-system sandbox with network and credential access denied.
