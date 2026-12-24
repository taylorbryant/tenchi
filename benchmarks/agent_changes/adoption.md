# Adding jobs and tools to an existing application

An existing minimal application needed three files from the full starter
before its first job could be registered. The tools generator already created
the equivalent files. Using the jobs generator produced **byte-identical
changed application files** to the manual setup, including the reviewed
manifest. All five workflows passed on both revisions in all three repeats.

## What changed for the developer

- **Tools.** Both revisions support previewing and creating a group, manifest,
  and test. The minimal starter needs an explicit policy change and a new
  snapshot test. The full starter already has both.
- **Jobs.** On 0.20 the jobs preview returned `TENCHI_CLI_INVALID_ARGUMENTS`.
  The walkthrough copied `app/server/jobs.py`, `jobs.json`, and
  `tests/test_job_snapshot.py` from the full starter. In the development build,
  `tenchi make capability jobs --dry-run --json` lists those files and the
  commands to review and verify the manifest. Running without `--dry-run`
  creates them. A reviewer still needs to inspect the transaction boundary,
  consumer registration, and policy change. The generator supplies no queue.
- **Owner-scoped persistence.** The change crossed both adapters, a port,
  use cases, a migration, and HTTP tests. Reviewers need to check old rows and
  cross-owner access. In the starting fixture, `map --feature todos` and
  `map --impact port:todos.TodoRepository` both returned 12 nodes and 22 edges.
  Focusing on `use-case:todos.create_todo` reduced that to 9 nodes and 15 edges.

The distinction mattered more in Taskboard. Run these from `examples/taskboard`.

```sh
uv run tenchi map --feature projects --json
uv run tenchi map --impact port:projects.Outbox --json
```

At the tested revision the feature view returned 49 nodes and 112 edges. The
outbox view returned 10 nodes and 15 edges, including both adapters, the
membership use case, its route, and unit and HTTP tests. This projection helps
locate code to read. It cannot prove complete impact or test coverage.

## Measurements

The [v3 harness](README.md) evaluated three fresh workspaces per row per
revision. In each pair the first value is 0.20.0 (`332427d`) and the second
is the development build (`94fab3f`). Times are medians in seconds, and the
last column identifies the two sets of inputs by task digest prefix.

| Task | Files changed | Script (s) | Evaluation (s) | Task fingerprints |
| --- | ---: | ---: | ---: | --- |
| `adopt_todos_tool` | 6 | 1.60 / 1.72 | 4.44 / 6.03 | `e256a767b652` / `78c7704ef7c5` |
| `list_todos_tool` | 4 | 1.18 / 1.29 | 5.61 / 6.17 | `cc60c91133e8` / `87b47f6b1dee` |
| `adopt_todo_jobs` | 13 | 1.21 / 1.83 | 4.52 / 5.25 | `b61a6b91243e` / `09b61fb91ead` |
| `queue_todo_notification` | 11 | 1.22 / 1.29 | 5.56 / 6.09 | `08f69031501c` / `fd2c3ce2bc9d` |
| `evolve_owner_todos` | 10 | 1.20 / 1.25 | 3.76 / 3.96 | `c9ce6b38e756` / `f184d9c55e97` |

The script timer includes applying the edits, running generators where
applicable, formatting, and checking the manifest diff. Snapshot acceptance
happened separately. Evaluation sums task integrity, changed tests, withheld
acceptance, and `tenchi verify` durations. File counts include new files and
snapshots. Every replay compared the same changed paths and bytes for a given
task. The generated starter documentation itself differs between revisions.

As a cross-check, I timed `tenchi verify --base-ref HEAD --json` alone in each
completed workspace. After the local framework suite finished, all 15 pairs
passed, alternating which revision ran first. The median paired difference
(development minus 0.20.0) was −0.065 seconds. These repeated checks use the
same applications and do not increase the independent trial count.

## Limits

These were scripted walkthroughs on one machine with Python 3.14.6. An
initial pilot exposed import ordering in the two jobs drafts and a long SQL
line in the persistence draft. Those failed verification despite passing
acceptance. The edits were corrected before measuring, then held fixed apart
from jobs setup. No manual corrections were needed during the timed replays.

The harness used `--agent-status external`. No live model ran. First-pass
success, model cost, human interventions in an agent session, and active human
review time remain unmeasured. File count describes review scope only.
Verification ran alongside other local work and the jobs preview adds CLI
calls. These timings do not establish a speedup or a performance regression.
Keep the revisions separate in future reports because the framework source
is part of the benchmark digest.
