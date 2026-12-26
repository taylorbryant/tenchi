# Changelog

All notable changes to Tenchi are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and Tenchi adheres to
[Semantic Versioning](https://semver.org/) with pre-1.0 semantics: minor
versions may change the public API.

## [Unreleased]

### Changed

- Rewrote the documentation to explain what each feature is for and why it
  works the way it does, instead of listing steps. A new page covers
  `tenchi check` and `tenchi verify`, and the tutorials have their own section.

## [0.21.0] - 2026-12-24

### Added

- CLI and coding-agent MCP `check` now start with a local `policy` step.
  It reports invalid `tenchi.toml` files and missing `[verify]` entries for
  composed jobs, tools, and evaluations. All later checks still run. Historical
  comparisons remain part of `verify`.
- `tenchi new my_app --with jobs --with tools` selects one or both application
  capabilities, including their verification stages. Each feature still opts
  in independently.
- `tenchi make capability jobs` previews or creates a server job group,
  manifest, and snapshot test in an existing app. Coding-agent MCP supports
  the same preview through `make_preview`.
- `tenchi map --impact NODE_ID` shows related bindings, implementations, and
  tests. The optional `impact` input to MCP `app_map` is an additive update to
  agent protocol version 13.

### Changed

- The documentation pairs shorter guides with expandable examples. New
  walkthroughs cover building a private bookmarks API and reviewing a coding
  agent’s changes. The Python reference and troubleshooting guide explain
  common errors and how to fix them.
- Missing default job and tool groups now point to the relevant setup preview.
  Snapshot drift messages explain how to review compatibility before writing.
- Extracted planned-test inspection from verification, separated starter JSON
  templates from application code, and shared the job and tool group loader.
- Separated HTTP parameter validation, client request encoding, evaluation
  binding checks, and manifest comparisons into private modules. Public Python
  APIs and result schemas are unchanged.

### Fixed

- Application maps retain registered routes in namespace packages and omit
  ownership edges when the feature has no corresponding node.
- `llms-full.txt` preserves blank lines in code blocks so copied Python
  examples keep their formatting.

## [0.20.0] - 2026-12-24

### Added

- `tenchi.ToolInputError` exposes the registered tool name and a tuple of
  validation issue types without rejected values, field paths, or messages.
- Application-tool baseline adoption now has the same explicit overrides as
  jobs and evaluations: `tools --diff-ref --allow-missing-baseline` and
  `verify --allow-missing-tool-baseline`, plus matching coding-agent MCP
  inputs. Missing baselines record `tool manifest baseline` metadata; invalid
  refs, malformed baselines, and current snapshot drift still fail. These
  optional MCP inputs are additive updates to agent protocol version 13.

### Changed

- Callers of `ToolRunner.call()` should catch `ToolInputError` in place of
  Pydantic's `ValidationError` for invalid input. Application MCP still
  returns its existing `invalid_input` result.
- Split CLI parsing and output, application map discovery and runtime binding,
  HTTP validation, and compatibility helpers into smaller internal modules.
  This internal split preserves the structured result formats.
- Generated projects explicitly treat `app` as first-party for import sorting,
  including imports of optional modules before their creation.

### Fixed

- OpenAPI generation separates input and output components when a shared
  nested model serializes differently, even if a parent excludes that field
  from its response. Identical schemas continue to share a component.
- `verify_idempotency_store()` detects completed records that expire with the
  reservation lease or start their retention period before work completes.
- `tenchi doctor` checks imports in the `app` and `app.features` initializers
  and reports Python files in unrecognized top-level application packages.
- The todos example returns the declared 401 for non-ASCII API keys.
- Require Pydantic 2.10 and typing-extensions 4.13 or newer. Earlier releases
  could fail while importing Tenchi or binding a route. CI installs the wheel
  at exact runtime minimums on Python 3.12 and exercises a typed create and read.
- Verification fingerprints untracked files hidden by local Git excludes and
  marks the tree dirty. Source paths resolving outside the application root fail
  verification. Check subprocesses load installed tools without prepending the
  working directory or inheriting `PYTHONPATH`.
- Route binding rejects incompatible numeric and UUID path converters while
  accepting named UUID aliases, including aliases inside unions.
- The client and server reject non-finite HTTP request numbers before dispatch,
  including values nested in collections such as deques.
- Job producers reject JSON that passes the input schema but loses a validated
  value, including secret masking or rounding during serialization.
- Client retries honor `Retry-After` as a minimum wait. A valid server delay
  beyond the configured delay cap or remaining time budget stops retries with
  the current response error instead of retrying early. Attempt observers
  report the terminal decision without a retry delay. Code-selected retries
  also honor the header when the error definition does not expose it.
- Generated GitHub Actions CI runs historical `verify` on direct pushes to
  `main` using the commit before the push, including multi-commit pushes.
  Initial pushes explicitly run local checks only; unavailable historical
  commits fail CI instead of falling back to an equality check.
- Every pytest step launched by `check` and `verify` clears inherited
  `PYTEST_ADDOPTS`, `PYTEST_PLUGINS`, and `PYTHONPATH`. Ambient collection-only
  or selection options can no longer produce a passing check without running
  the project's configured tests. Project pytest configuration and plugins
  remain supported.
- HTTP responses, job messages, tool results, application MCP inputs, and
  OpenAPI examples treat JSON Schema payload `format` keywords as annotations.
  Pydantic owns typed format validation, so installing optional jsonschema
  format packages no longer changes accepted datetime and time values.
  Runtime schema assertions and existing Pydantic round trips remain enabled.
- Unexpected webhook verifier failures, including Pydantic validation and
  Unicode decoding errors, unwind the request context before returning a
  generic framework-owned 500. They no longer become request-validation 422s
  that expose verifier field details or allow the context to commit.

## [0.19.0] - 2026-10-18

### Added

- `tenchi make capability tools` creates an empty application tool group,
  canonical `tools.json`, and snapshot test. Preview with `--dry-run --json`,
  then follow the composition, snapshot-review, and `[verify] tools = true`
  instructions. Existing files, composition packages, and symlink paths are
  refused; existing source and policy files are never rewritten. Agent
  MCP `make_preview` accepts `artifact: "capability", name: "tools"` for the
  same read-only preview.

### Changed

- `tenchi make feature` generates the core feature files by default, including
  in applications created with `--full`. Select optional modules explicitly
  with repeatable flags: `--with tasks`, `--with jobs`, `--with tools`, and
  `--with evaluations`. Selection can precede application adoption; follow-up
  steps identify the missing composition setup. MCP feature previews accept
  the equivalent `capabilities` list.
- The agent protocol is version 13, reflecting the new `capability`
  artifact result and explicit feature selection. Earlier protocol snapshots
  are retained; application tool manifests and application MCP are unchanged.
- The guides separate the shared human and agent development workflow
  from optional application AI capabilities. The feature tutorial includes a
  committed baseline and historical verification, and verification summaries
  distinguish structural and test-execution evidence from business correctness.

### Fixed

- Application MCP transport overrides accept MCP 2.2 session and body-size
  options while retaining stateless HTTP, legacy-SSE rejection, and MCP 2.0
  compatibility. Session idle timeouts and session caps are unused in stateless
  mode.
- The `make` generators preserve a destination created by another process
  during file creation and roll back failed or partial writes. They require
  neither hard links nor write access to the application's parent directory.
- Tools-capability previews and generation return structured failures for
  inaccessible paths on every supported Python version, including when using
  `--json` on Python 3.12.
- Documentation examples now compose consistently across contracts, routes,
  response presenters, idempotency headers, evaluation runners, and read-only
  preflight checks. Guides explain input adapters for reusing HTTP use cases
  from jobs, tasks, and tools, application-owned rollback, and the limits of
  verification-report redaction.
- Verification guidance uses the commit recorded in a change plan and describes
  automatic first adoption of optional boundaries. Application structure and
  production guides distinguish required setup from optional capabilities;
  the Python reference includes callable signatures, defaults, and failures.
- Deployment guidance keeps liveness outside database-backed request contexts
  and preserves the mounted API's lifespan. Agent guidance uses
  `--diff-format json` for compatibility reports, and contract guidance
  distinguishes declaration checks from later composition checks.
- The todos tutorials now continue through authentication, owner-scoped memory
  and SQLite storage, and cross-user tests, including the database migration
  and compatibility implications of protecting a previously public API.

## [0.18.0] - 2026-09-07

### Changed

- `tenchi new` generates the minimal application: routes, context, runtime,
  ASGI application, the todos feature with its SQLite and memory adapters,
  the OpenAPI snapshot and its test, and a `tenchi.toml` that requires check,
  architecture, and OpenAPI. The composition modules, snapshots, snapshot
  tests, and policy stages for jobs, tasks, tools, evaluations, and preflight
  are generated only by the new `tenchi new --full` flag. `tenchi make feature`
  emits `tasks.py`, `jobs.py`, `tools.py`, or `evaluations.py` only when the
  matching `app/server/` module exists, and lists only those compose steps.
  The generated `AGENTS.md` and `README.md` describe the optional capabilities
  as additions rather than assuming them. `tenchi.scaffold.app_files()` gains
  a keyword-only `full` parameter, and `feature_files()` a keyword-only
  `capabilities` parameter.
- `tenchi verify` treats a job, tool, or evaluation boundary whose composition
  module did not exist at the baseline commit as a first adoption: the missing
  historical snapshot is compared against an empty manifest and recorded as a
  `job manifest baseline`, `tool manifest baseline`, or `evaluation manifest
  baseline` metadata change, so a capability can be adopted in one change. The
  explicit `--allow-missing-*` overrides remain for a module that existed at
  the baseline while its snapshot did not. A stage omitted from `tenchi.toml`
  while its composition module exists is now a verification error naming the
  fix; `false` remains a deliberate skip.
- The server composition modules for background jobs, operational tasks,
  application tools, evaluations, and preflight checks are optional. `tenchi
  doctor` no longer reports any of them as missing structure. `tenchi map`,
  `tenchi check`, `tenchi verify`, and the coding-agent MCP `app_map` tool
  treat an absent default job, task, tool, or evaluation target as not
  configured instead of failing to import it, whether the module would be a
  file or a package; `tenchi preflight` still requires its module. `check`
  omits a job, tool, or evaluation snapshot step only when
  both the module and its snapshot file are absent; either one alone still runs
  the step so drift fails visibly. Without `tenchi.toml`, the built-in
  verification policy requires check, architecture, and OpenAPI and records
  jobs, tools, and evaluations as `not_configured` while their module is
  absent, judged in the working tree for the current policy and at the
  baseline commit for the historical one. Explicitly overridden targets are
  never optional.
- The documentation simplifies the application model and feature-building
  tutorial, starts from the minimal generated application, and explains how to
  add optional capabilities as the application grows.

### Fixed

- Release smoke tests validate both the minimal and full generated applications
  from the built wheel, and run optional MCP capability checks against the full
  layout.

## [0.17.0] - 2026-09-05

### Fixed

- Typed client path parameters must match their Starlette route converter before
  I/O. Single-segment parameters cannot introduce slashes that select another
  route; explicit `path` converters retain nested paths but reject dot segments.
- JSON response bodies are checked against the published serialization schema
  and revalidated from the emitted bytes before the request scope commits.
  Mutated models, invalid custom validation results, and serializers that violate
  the schema now produce framework-owned 500s and roll back scoped writes.
- Idempotent results use round-trip serialization and must reconstruct the same
  typed value before their reservation is completed. `Json[T]` results replay
  correctly; lossy or unreadable results fail before completion, and serialization
  uses an isolated copy of the result.
- Unreadable response field aliases fail during application composition,
  OpenAPI generation, or typed-client preflight. Use `Field(alias=...)` or include
  the serialization name in `validation_alias`; nested models, dataclasses,
  typed dictionaries, and alias choices follow the same rule.
- Source distributions exclude local documentation dependencies, build caches,
  and generated site output.

### Added

- Coding-agent benchmark v2 adds five production-shaped scenarios covering
  additive persisted-contract evolution, authenticated owner scoping, durable
  idempotency, transactional job handoff, and diagnosis of broken application
  tool composition. Versioned task definitions may include content-addressed
  starting fixtures that are applied before the immutable Git baseline while
  hidden acceptance tests remain withheld until evaluation.

### Changed

- The documentation now follows four reader journeys—start, build, ship, and
  build with AI—with a task-oriented homepage, a shorter first-application
  path, and one guide connecting coding-agent workflows with AI features built
  into an application.
- The coding-agent benchmark protects generated agent instructions, MCP
  configuration, ignore rules, dependency metadata, verification policy, and
  lock state from agent edits during a measured run.

## [0.16.0] - 2026-08-23

### Added

- `JobPayloadError` gives queue consumers a stable, payload-safe failure for a
  delivered message that no longer satisfies its declared input schema.
- `TaskInputError` and `ExecutionInputError` give direct non-HTTP callers the
  same payload-safe validation failure without rejected values or field paths.

### Changed

- Planned-test execution in verification receipts now identifies its
  `project_pytest_process` provenance. Tenchi clears inherited
  `PYTEST_ADDOPTS`, `PYTEST_PLUGINS`, and `PYTHONPATH` for deterministic
  collection and documents that project-owned pytest code is cooperative
  evidence rather than an independent attestation; adversarial evaluation
  belongs outside the edited worktree. Agent protocol v12 publishes the
  provenance while retaining all earlier snapshots.
- `JobDispatcher.dispatch()`, `TaskRunner.run()`, and `execute()` now raise the
  corresponding payload-safe input error instead of Pydantic's
  `ValidationError`. Queue workers and other direct callers should catch the
  new Tenchi exception for their entrypoint.
- `tenchi doctor` now requires the composition modules used by product
  commands, checks feature package initializers, rejects stray top-level
  application modules, and rejects symlinked application paths. Existing
  applications must provide `app/server/evaluations.py`, `jobs.py`,
  `preflight.py`, `tasks.py`, and `tools.py`; each module may compose an empty
  target when the application does not use that capability yet.

### Fixed

- Contracts now reject incompatible text, binary, and JSON request or response
  body declarations and non-text codecs at composition time.
- Declared application errors safely normalize non-finite numbers, binary
  details, and unencodable required text, and drop unrenderable details instead
  of escaping the error boundary or skipping request observers.
- The typed client rejects `.` and `..` path parameter segments and emits
  canonical lowercase boolean request headers.
- Idempotency and rate-limit conformance suites now prove records survive
  before their requested expiry boundary.
- Public project loaders restore `sys.path` and `sys.modules` after every load.

## [0.15.0] - 2026-08-23

### Added

- Contract-driven change plans now bind completion evidence to one exact pytest
  target. `tenchi verify --change-plan` counts invocations without exposing
  parameter values and requires successful setup, call, and teardown for all of
  them; skipped, xfailed, xpassed, deselected, failed, errored, uncollected, and
  ambiguous targets fail the receipt. Verification reuses the normal full
  pytest run when project checks are enabled and runs only the planned target
  when they are disabled. The exact test function must also directly reference
  the planned use case, avoiding evidence from an unrelated test in the same
  file. Verification rejects duplicate target definitions, shadowed or rebound
  use-case imports, and collected callables whose source identity differs from
  the validated function, so a replacing decorator cannot turn a no-op into
  passing evidence. Change-plan schema v2 and agent protocol v11 publish the new
  target and payload-safe execution counts. Earlier plan files are rejected
  with guidance to regenerate them, and generated tests now use the stable
  `test_<use_case>` name that implementations must retain.
- A vendor-neutral coding-agent benchmark now measures whether an agent can
  complete production-shaped changes in fresh generated applications without
  human intervention. The initial tasks cover a persisted HTTP operation, a
  declared not-found read operation, and an application-tool binding. Hidden
  acceptance tests and `tenchi verify` evaluate each run against its immutable
  starting commit. Versioned, payload-safe results record task identity,
  changed paths, verification evidence, timing, interventions, and optional
  token usage; reports aggregate repeated runs without exposing prompts,
  application values, agent output, or hidden-test failures.

### Changed

- The README now leads with Tenchi's core application model, shared human and
  agent verification workflow, production boundaries, AI application surface,
  and candid framework fit, while directing complete reference material to the
  documentation site. The documentation also includes an end-to-end feature
  tutorial that carries a persisted operation from its HTTP contract through
  generation, use-case and adapter implementation, route wiring, tests,
  OpenAPI, and historical verification. Production guidance connects
  contracts, jobs, tasks, evaluations, preflight checks, application tools, and
  deployment evidence into one coherent workflow.

## [0.14.0] - 2026-08-17

### Added

- `tenchi verify` receipts now identify the exact Git-visible application
  source they checked with the current `HEAD` commit, a canonical SHA-256 tree
  digest, and a clean-or-dirty flag. The digest covers tracked files,
  executable modes, symlink targets, tracked deletions, and nonignored
  untracked files below the application root. Verification rechecks that
  identity after every project-owned validation or import stage and fails with
  a stable `source` error if the tree changes. Capture rechecks file identities,
  isolates Git repository selection and command-scoped configuration from
  inherited environment overrides, and stops its Git process on cancellation.
  Index flags that can hide worktree changes cannot produce a clean receipt.
  Ignored runtime artifacts remain outside the receipt. Agent protocol v10
  records the source identity while retaining all earlier protocol snapshots.
  Existing applications should ignore expected local artifacts such as
  `.ruff_cache/`, `.coverage*`, logs,
  and development databases before adopting source-bound receipts; new
  scaffolds include those defaults.
- Contract-driven use-case generation can write a versioned,
  content-addressed structural change plan with `--plan <path> --base-ref
  <ref>`. The generated files and plan are written transactionally; dry runs
  return the prospective plan without writing it. `tenchi verify --change-plan`
  requires the plan and receipt to use the same immutable commit, both generated
  files without incomplete markers, the exact registered contract and use case,
  the current contract-derived signature, exact route bindings, and a direct
  dependency from a top-level `test_*` feature-test function. Plans are read
  before and after project-owned verification commands to detect mutation.
  Coding-agent `make_preview` accepts `base_ref` to return the same plan inline,
  and MCP `verify` accepts a persisted project-relative plan. Change-plan schema
  v1 and agent protocol v9 snapshot these new contracts while retaining all
  earlier protocol snapshots. Application maps now retain exact use-case
  dependencies used inside test functions so this evidence is independently
  inspectable.
- `tenchi make use-case` accepts `--from-contract
  app.features.<feature>.contracts:<name>` to generate an async use-case
  signature from the contract's path-parameter, query, header, request, and
  response types plus the canonical `AppContext`. Dry runs and the coding-agent
  `make_preview` tool expose the same planned files and exact signature.
  Generated contract-driven files carry explicit incomplete markers and a
  failing test, so `tenchi check` cannot report success until the behavior and
  its test replace the placeholders. Presenter-driven response definitions fail
  with a structured configuration error because their use-case result is
  application-owned; annotations that cannot be emitted as formatter-clean
  Python fail early with guidance to declare a named schema alias. Contract
  previews also validate route binding and OpenAPI boundary shapes before
  reporting a successful plan.

### Changed

- The public documentation now teaches one complete historical verification
  loop, includes durable job manifests in agent, testing, and upgrade
  workflows, distinguishes runtime settings from `tenchi.toml`, and uses one
  description of Tenchi as a framework for production backends that humans and
  coding agents can build and verify.

## [0.13.0] - 2026-08-09

### Added

- Generated applications now commit a versioned `tenchi.toml` verification
  policy declaring the checks, architecture evidence, and historical OpenAPI,
  job, tool, and evaluation comparisons required before a change is done.
  `tenchi verify` compares the current policy with its immutable Git baseline,
  enforces the stronger current-or-historical requirement so a weakening
  cannot skip its own gate, rechecks the policy after project-owned code has
  run so a mid-verification mutation fails, and reports passed, failed, skipped,
  not-configured, and not-verifiable evidence in one canonical CLI/MCP
  receipt. Missing policies retain strict built-in requirements; malformed or
  removed repository policies fail closed. Agent protocol v8 records the
  protected policy while retaining all earlier snapshots.
- Background-job groups now publish a versioned, payload-free durable-message
  manifest containing stable names, descriptions, and consumer input schemas.
  `tenchi jobs` prints, writes, checks, and directionally compares `jobs.json`;
  `tenchi check`, historical `tenchi verify`, and the coding-agent MCP server
  enforce the same boundary. Removed jobs and narrower accepted inputs are
  breaking, while queued payloads and process-local handler results never enter
  discovery output. `job_message()` rejects serialized values that do not
  satisfy the published schema before they reach a queue. Agent protocol v7
  adds job discovery, job compatibility, and job evidence to the verification
  receipt while retaining prior protocol snapshots.
- Every `--json` command now returns a versioned `operation_error` object when
  invalid arguments, target-loading failures, invalid composition, unknown
  selections, or baseline failures prevent its normal result from being built.
  JSON compatibility reports provide the same guarantee, nonzero exit statuses
  remain intact, and `operation_error` values omit application exception text
  and payloads. Agent protocol v6 records the additive shared error schema.
- Contracts can declare named `request_examples=` and `response_examples=`;
  response definitions accept their own `examples=` for multi-status routes.
  OpenAPI validates isolated example values through Pydantic, serializes real
  wire aliases, revalidates the serialized payload through the receiving
  boundary, verifies it against the published schema, and emits standard Media
  Type example objects without leaking invalid payloads in configuration
  errors. Example values do not participate in response-generic inference, and
  example-only compatibility changes are metadata.
- Unsafe HTTP contracts can declare `idempotency_key=True`. Route, server,
  client, and OpenAPI composition require one required, non-empty string
  `Idempotency-Key` header; generated operations publish
  `x-tenchi-idempotency-key: Idempotency-Key`, application maps retain the
  promise, and compatibility treats the guarantee itself as additive and its
  removal as breaking. Adding the required header to an existing route remains
  breaking under the normal parameter rules. The metadata documents
  application-owned replay semantics without pretending to implement them.
- Outbound retry policies can now explicitly select raw 400–599 response
  statuses such as proxy-generated 502, 503, and 504 failures. Selected raw
  responses honor decimal or HTTP-date `Retry-After` values within the existing
  delay ceiling while preserving total deadlines, cancellation, unsafe-method
  opt-in, and payload-safe attempt outcomes. Declared application errors may be
  selected by stable code or status; unselected statuses and invalid successful
  responses remain terminal.
- The Fieldnotes reference backend demonstrates a complete cited-AI
  application with authenticated, owner-scoped source ingestion; transactional
  outbox indexing; deterministic passage retrieval; cited answers through HTTP,
  application tools, and MCP; an operational reindex task; deployment
  preflight; OpenTelemetry-ready outcomes; bounded provider calls; and
  protected retrieval, evidence, and citation evaluation policies. Application
  MCP authenticates every request from bearer headers. Its default answer
  adapter runs locally and in CI without provider credentials.

### Changed

- Generated OpenAPI error responses now enumerate the exact codes available at
  each status and require the `x-tenchi-error-source: app | framework` header.
  Every operation documents the framework-owned `INTERNAL_SERVER_ERROR` 500;
  authentication failures remain application-declared rather than inferred
  from security schemes. Compatibility treats exact code documentation as an
  output restriction, newly documents the existing framework 500 as metadata,
  and rejects newly added error codes as breaking.
- Bare `tenchi openapi` commands now use `app.server.routes:api_routes` and
  discover literal `OPENAPI_TITLE`, `OPENAPI_VERSION`,
  `OPENAPI_DESCRIPTION`, and `OPENAPI_SECURITY` declarations, matching
  `tenchi check` and `tenchi verify`. Generated applications and documentation
  use the concise standalone command without repeating that metadata.
- Path inputs now support only non-null scalar fields, query inputs support
  scalar fields or unambiguous repeated fields of non-null scalar values
  (including fixed-length scalar tuples), and request-header inputs support
  only single scalar fields. Header aliases must normalize to unique, valid
  HTTP field names and cannot claim transport-owned framing headers. The
  server, typed client, route binder, and OpenAPI generator validate both
  Pydantic input and serialization schemas, rejecting nested, computed,
  mixed-cardinality, required-nullable, serialization-cardinality, or otherwise
  unsupported wire shapes during composition. Before I/O, the typed client
  also verifies each concrete path/query/header value through its actual HTTP
  encoding and Pydantic validation; inherited defaults, lossy, mutating, or
  masking serializers, unsafe header text, and unrepresentable empty repeated
  values cannot silently change the validated input.
- Annotation-less idempotency fingerprints now distinguish non-JSON root
  values by runtime type. Fingerprints also require canonical JSON to remain
  stable after validation and reserialization, so dynamic or undeclared
  serializer output cannot turn identical requests into false conflicts.
  Typed coercions retain their existing semantic fingerprint behavior.

### Fixed

- Application MCP now rejects the MCP SDK's inherited legacy SSE entrypoints,
  which bypassed Tenchi's Streamable HTTP request-header scope, stateless-mode
  enforcement, and configured transport security. Both Streamable HTTP entry
  points require the literal stateless mode, while discovery authentication and
  visibility failures return one stable, redacted protocol error.
- The typed client now normalizes invalid successful bodies and response
  headers into payload-safe `UnexpectedResponseError` values. The exception
  retains only the contract, status, and a stable reason; malformed dependency
  bodies and headers are not attached to it.
- Required response headers that accept `None` now fail during server, client,
  and OpenAPI composition instead of disappearing during serialization and
  producing a runtime 500. Declared `AppError` values raised by response
  presenters or header projectors now pass through the normal declared-error
  boundary.
- `health_route()` now validates check registries and finite positive timeouts
  at composition, moves synchronous checks off the event loop, bounds them with
  the same timeout as async checks, and converts non-cancellation
  `BaseException` failures into redacted unhealthy results.
- Applications no longer issue Starlette's bare trailing-slash redirects.
  Contract paths are exact, and a slash variant reaches Tenchi's structured,
  request-id-bearing framework 404 boundary.
- Application MCP calls now set the standard MCP `isError` flag whenever their
  structured result has `ok: false`. Generic hosts can recognize invalid input,
  approval failures, application errors, invalid results, and invocation
  failures without losing Tenchi's versioned structured error details.
- Outbound clients now clamp server-provided `Retry-After` delays and HTTP
  dates to the retry policy's `max_delay_seconds`, preventing a dependency or
  intermediary from pinning a caller beyond its configured backoff ceiling.
  Arbitrarily large decimal hints remain bounded, attempt outcomes report the
  delay actually selected, and oversized integer policy bounds fail with a
  configuration error instead of leaking an `OverflowError`. Malformed delay
  syntax and past HTTP dates are ignored.
- Singular contracts reject response bodies for HTTP 204, 205, and 304 at
  declaration time.
- Singular contracts reject informational and error statuses as successful
  outcomes, matching the existing 200–399 requirement for `response()`
  definitions and preventing a framework 500 from colliding with a declared
  success response in OpenAPI.
- Idempotency fingerprints reject lossy `Any` serialization, including
  non-finite floats that Pydantic would otherwise collapse to JSON `null`, and
  compare untouched validated values so custom serializers and allowed model
  extras cannot hide collisions. Every annotation-less non-JSON root type,
  including models and string enums, receives a runtime-type namespace.
- Application-tool compatibility recognizes nested `$defs`, allowing proven
  additive nested schema changes while continuing to fail closed on unknown
  changes.
- Machine-readable route, application-map, and OpenAPI output cannot be
  corrupted by application-controlled stdout during imports, map construction,
  or schema generation. Evaluation imports remain fully suppressed so they
  cannot expose sensitive output.
- Interrupting `tenchi check` or `tenchi verify` now terminates the active
  subprocess and its process group.
- `tenchi doctor` reports unreadable or non-UTF-8 Python source as a structured
  `TENCHI_DOCTOR_SOURCE_ERROR` finding instead of crashing with a traceback.

## [0.12.0] - 2026-08-06

### Added

- Versioned, payload-free evaluation-policy snapshots. `tenchi eval snapshot`
  prints, writes, checks, and directionally compares `evaluations.json` without
  running evaluators or retaining case inputs. Compatibility fails for removed
  evaluations, cases, or metrics; reordered cases; lower thresholds; larger or
  removed budgets; larger timeouts; deterministic-to-model changes; and unknown
  policy changes. Historical snapshots fail closed when the selected path is
  absent; first adoption requires an explicit override, and structured results
  record that override as an `evaluation manifest baseline` metadata change.
  `tenchi check` now verifies exact policy drift, while `tenchi verify` compares
  the policy with the same immutable Git baseline as OpenAPI and application
  tools. The coding-agent MCP server exposes the read-only `evaluation_diff`
  operation, and agent protocol v6 records its result plus the expanded
  verification receipt while retaining earlier snapshots. Existing
  applications create the first baseline with `tenchi eval snapshot --write
  evaluations.json` and run `tenchi check`. When the selected historical ref
  already contains the OpenAPI and tool snapshots but predates only the
  evaluation snapshot, they explicitly authorize that one missing baseline on
  the first `--diff-ref` or `verify` call.
- Provider-neutral AI evaluation gates. `evaluation()` declares typed cases,
  normalized metric thresholds, per-case timeouts, and optional token/cost
  budgets; `EvaluationRunner` applies application lifespan and scoped context
  wiring with revalidated, isolated case inputs, bounded concurrency,
  cancellation cleanup, exact decimal cost accounting, canonical validated case
  schemas, and payload-safe outcomes that distinguish
  exceeded budgets from unverified usage while omitting case inputs, prompts,
  model outputs, context values, and exception messages. Token values are
  limited to an interoperable JSON integer range. `tenchi eval list|run`
  provides human and versioned JSON workflows, while the coding-agent MCP
  server exposes read-only evaluation discovery and keeps execution behind
  `--allow-evaluation-runs`. The scaffold, doctor, application map, generated
  agent guide, and taskboard now include the evaluation composition point.
  Agent protocol v5 adds evaluation results and map nodes while preserving all
  earlier protocol snapshots. Existing applications add
  `app/server/evaluations.py` with an empty `evaluation_group()` and
  `EvaluationRunner` before using `tenchi map`, `tenchi verify`, or the
  coding-agent application map.
- Verifiable application-tool contracts. `tenchi tools` prints, writes, checks,
  and directionally compares canonical `tools.json` snapshots. Compatibility
  analysis treats removed tools, narrower inputs, wider outputs, newly exposed
  application errors, and less-safe annotations as breaking; metadata and
  proven-safe additions remain reviewable without blocking CI. `tenchi check`
  now includes the exact tool snapshot, while generated CI and both example
  applications compare committed contracts against historical baselines.
  Existing applications add `app/server/tools.py` (an empty `tool_group()` is
  valid) and create the first baseline with `tenchi tools --write tools.json`.
- Coding-agent inspection for application tools. The coding MCP server exposes
  `tools` and `tools_diff` with the same versioned result schemas as the CLI,
  and `tenchi map` includes declared and registered tool nodes, safety details,
  feature ownership, and exact use-case bindings. Agent protocol v4 records the
  expanded application map and the new tool-inspection results while retaining
  all earlier protocol snapshots.
- Unified completion receipts for agent-written changes. `tenchi verify
  --base-ref <ref>` resolves one immutable Git commit, runs the complete local
  check, rejects application-map diagnostics and unresolved relationships, and
  compares OpenAPI, application-tool, and evaluation-policy contracts with
  their historical snapshots. The CLI and coding-agent MCP server return the
  same versioned result, preserve partial evidence when a stage cannot run,
  and propagate cancellation to the active validation process. Generated
  pull-request CI uses the receipt as its single source, architecture, and
  compatibility gate.

### Changed

- MCP support now uses the stable 2.x line of the official Python SDK. The
  coding-agent server and application-tool adapter accept modern 2026-07-28
  clients as well as legacy handshake clients. Application HTTP authentication
  now reads a detached, read-only, repr-redacted `McpRequest.headers` mapping
  instead of the v1-only raw Starlette `transport_request`, so the same
  callback works across both protocol generations.
- Application MCP protocol v2 adds the root object type required by legacy MCP
  output-schema validation while retaining the immutable v1 snapshot. Result
  envelopes now carry `schema_version: 2`; the transport-neutral application
  tool manifest remains at version 1.

## [0.11.0] - 2026-07-29

### Added

- Transport-neutral application tools. `tool()` declares stable typed input,
  output, error, and safety metadata; `tool_handler()` checks use-case wiring
  at composition; `ToolRunner` applies input and result validation,
  application lifespan/context scoping, cancellation cleanup, declared-error
  honesty, and payload-safe use-case observation. Undeclared application
  errors and unexpected failures become a generic `ToolInvocationError`.
  `tool_manifest()` returns deterministic JSON Schemas and portable annotations
  without choosing an MCP or model SDK. Request and result schemas are
  validated, canonicalized, and retained when the tool is declared.
  `TOOL_MANIFEST_VERSION` identifies the portable contract, no-input tools
  consistently accept an empty object, and serialized results are checked
  against their published JSON Schema before context commit. Doctor recognizes
  feature `tools.py` modules, and taskboard demonstrates authenticated read and
  write tools with authorization, idempotency, rate limiting, and transaction
  rollback.
- An optional application MCP adapter through `tenchi[mcp]`.
  `create_tool_mcp_server()` authenticates every discovery and invocation,
  filters visible tools per principal, reuses caller-specific `ToolRunner`
  wiring, and denies destructive tools without an explicit approval callback.
  It maps object, scalar, and no-input declarations to MCP schemas; returns
  versioned structured success and failure envelopes; publishes declared
  application error codes; propagates cancellation; and masks authentication,
  configuration, and unexpected failure details. Applications can provide the
  MCP SDK's transport-security settings for production hosts and origins;
  Streamable HTTP runs statelessly so calls do not require sticky routing.
  `TOOL_MCP_PROTOCOL_VERSION` versions this wire contract separately from the
  portable tool manifest.
- Optional OpenTelemetry integration through the `tenchi[otel]` extra.
  `create_opentelemetry_observers()` turns finalized HTTP, use-case, logical
  client-call, and retry-attempt outcomes into internal logical spans and
  bounded-cardinality counters and duration histograms. It records no headers,
  bodies, raw paths, request ids, URLs, or exception objects; application error
  codes and retry details remain span-only rather than metric dimensions.
  Applications continue to own the OpenTelemetry SDK, resources, processors,
  readers, exporters, ASGI/httpx instrumentation, and provider shutdown.
- Finalized `RequestOutcome`, `UseCaseOutcome`, `ClientOutcome`, and
  `ClientAttemptOutcome` values now include a payload-safe UTC `completed_at`
  timestamp. It anchors logs and completed logical spans to the measured
  operation rather than to delayed observer execution.

- Reusable conformance checks for application-owned `IdempotencyStore` and
  `RateLimitStore` adapters. The async test helpers verify persistence across
  fresh scopes, identity isolation, deterministic expiration and reset
  boundaries, stale-token fencing, and atomic concurrent decisions without a
  pytest runtime dependency. `MemoryIdempotencyStore` now provides the same
  concurrency-safe, deterministic test adapter as rate limiting, and taskboard
  demonstrates the checks with transactional SQLite adapters.
- Explicit outbound retry orchestration for the typed client. `retry_policy()`
  bounds attempts, exponential backoff, jitter, and total elapsed time;
  retries only transport failures and explicitly named declared application
  errors; honors `Retry-After`; preserves caller cancellation; never retries
  invalid responses; and requires deliberate authorization for unsafe HTTP
  methods. Logical `ClientOutcome` values now report attempt counts, while
  payload-safe `ClientAttemptOutcome` observers expose individual attempt and
  backoff decisions.
- Queue-neutral background-job contracts. `job()` declares a stable typed
  message, `job_message()` validates and serializes producer input,
  `job_handler()` checks consumer annotations at composition, and
  `JobDispatcher` validates stored JSON and handler results through the shared
  use-case observer boundary. Taskboard now uses these primitives across its
  transactional outbox while retaining application ownership of claims,
  acknowledgements, retry, rollback, and dead letters. The application map and
  scaffold include conventional job composition.
- Agent protocol v3 adds background-job nodes and counts to the application
  map. The complete v1 and v2 snapshots remain intact as immutable protocol
  history.
- Infrastructure-neutral fixed-window rate limiting. `RateLimitStore` defines
  one atomic consume operation, `enforce_rate_limit()` validates policy and
  adapter decisions and raises the standard declared `RATE_LIMITED` 429 with
  `Retry-After`, and `MemoryRateLimitStore` provides deterministic,
  concurrency-safe test storage. Taskboard demonstrates a transactional SQLite
  adapter, rollback behavior, and concurrent enforcement; the user guide covers
  authenticated scoping, idempotent logical-operation placement, and edge
  protection.
- Signed inbound webhook support. Contracts marked `webhook=True` must have an
  exact-body `webhook(contract, verifier)` binding at application composition;
  sync and async verifiers run after request-size/media checks but before
  Pydantic parsing, may attach service identity through an enriched context,
  and follow ordinary declared-error, timeout, cancellation, and transaction
  semantics. OpenAPI exposes `x-tenchi-webhook`, compatibility analysis treats
  adding the requirement as breaking, and taskboard demonstrates HMAC
  verification plus idempotent provider redelivery.
- Payload-safe outbound client observability. `ClientOutcome` reports the
  contract, classification, HTTP status when available, duration, and declared
  application error code without exposing inputs, URLs, headers, bodies, or
  exceptions. Sync and async `ClientObserver` callbacks run in order and remain
  isolated from the call; `open_client()` forwards the same observers in tests.
- Infrastructure-neutral idempotency primitives for retry-safe HTTP commands,
  tasks, workers, and webhooks. `fingerprint()` creates canonical hashes from
  Pydantic-validated input; `IdempotencyStore` defines durable
  reserve/complete/abandon transitions; and `run_idempotently()` validates,
  stores, and replays typed results while mapping conflicts and active
  reservations to standard declared errors. Malformed store decisions fail
  closed, and unordered collections must be normalized before fingerprinting.
  Taskboard now demonstrates memory and transaction-scoped SQLite adapters,
  concurrent request collapse, rollback safety, scoping, reservation and
  completed-record expiration, and migration from its earlier task-specific
  records.
- Environment-aware deployment preflight: `preflight_check()` and
  `preflight_group()` declare zero-argument async observations with stable
  names, failure codes, and per-check timeouts; `run_preflight()` executes them
  concurrently with redacted outcomes and cooperative cancellation. `tenchi
  preflight` and the read-only MCP `preflight` tool share a versioned JSON
  result, generated apps include the composition point, and taskboard verifies
  SQLite connectivity and schema compatibility through a read-only connection.
- Validated operational tasks for backfills, repairs, replays, and maintenance:
  `task()` and `task_group()` bind stable dotted names to plain async use cases,
  while `create_task_runner()` applies input and result validation, application
  lifespan/context scoping, cancellation cleanup, and shared use-case
  observers whose outcomes identify the `task` entrypoint. `tenchi task
  list|run` expose human and versioned JSON results; the application map
  includes task nodes and bindings; MCP provides read-only `task_list` plus an
  explicitly enabled `task_run` tool.
- Agent protocol v2 adds operational-task CLI/MCP results and task nodes to the
  application map. The complete v1 snapshot remains intact as immutable
  protocol history.
- Unified use-case outcomes: `UseCaseOutcome` and `UseCaseObserver` report
  success, application errors, unexpected failures, and cancellation through
  the same observer contract for HTTP routes, `execute()`, and operational
  tasks. Observers run after context cleanup, remain isolated from application
  behavior, and expose no request, result, or exception payloads by default.

## [0.10.0] - 2026-07-24

### Added

- A production handbook now gives application-facing recipes for validated
  configuration, secrets, database lifecycles, request transactions,
  migrations, optimistic concurrency, idempotency, transactional outboxes,
  worker failure handling, observability, audit records, and deployment.
- Optional `tenchi[mcp]` support with a stdio MCP server for application maps,
  route inspection, architecture diagnostics, dry-run generation, OpenAPI
  compatibility, and the complete validation loop. Generated applications
  include the extra as a development dependency and add project-local
  `.mcp.json` registration without adding MCP to runtime dependencies.
- The MCP server exposes repository instructions through
  `tenchi://project/agents`, keeps framework-selected file access inside the
  configured app root, reloads project source for each inspection, reports
  structured failures without losing their diagnostics, and stops the active
  validation process when a check call is cancelled.
- `tenchi map` builds a deterministic, source-backed application graph across
  features, contracts, routes, use cases, policies, ports, adapters, context,
  entrypoints, and tests. Its versioned JSON includes relationship evidence,
  confidence, doctor diagnostics, unresolved references, and feature/kind
  projections for coding agents and automation.
- Agent-ready CLI results: `tenchi doctor --json` emits stable diagnostic
  codes, `tenchi make feature|use-case` supports `--dry-run` and versioned JSON,
  and `tenchi check` runs Ruff, Pyright, pytest, doctor, and the OpenAPI snapshot
  check in one complete pass with durations and bounded failure output.
- `tenchi new` now includes a concise `AGENTS.md` describing the application
  structure, dependency rules, generator workflow, and validation loop. The
  generated README and CI use `tenchi check` as the canonical project gate.
- A public coding-agent guide documents the complete inspect, preview, edit,
  validate, and compatibility workflow; generated `AGENTS.md` files link back
  to it for framework-level details.
- Canonical, versioned JSON Schema snapshots now guard every structured CLI
  result and every MCP tool input and output. CLI and MCP output schemas must
  remain identical, and breaking or unknown schema changes require a new agent
  protocol version instead of replacing the existing baseline.

### Changed

- `tenchi routes --json` and OpenAPI compatibility JSON now include
  `schema_version` and `root` envelopes, aligning every agent-readable CLI and
  MCP result around an explicit versioned schema.

### Fixed

- Asynchronous health checks now run concurrently while retaining
  declaration-order results, so multiple dependency checks share one readiness
  window instead of adding their individual response times together.
- App-map analysis now follows adapter factories only when they are reachable
  from an entrypoint, resolves guarded, local, and module-qualified imports per
  definition, and excludes async generators from use-case discovery.
- `tenchi check` now discovers literal OpenAPI descriptions, keeps subprocess
  output bounded in memory while commands run, and supplies the active virtual
  environment when invoked through an absolute console-script path.
- Failed feature and use-case generation now returns a structured error and
  rolls back files and directories created by the interrupted operation.

## [0.9.0] - 2026-07-18

### Added

- `swagger_ui_route()` serves an interactive Swagger UI for a separately
  composed OpenAPI route. The root-path-safe page uses pinned CDN assets with
  integrity metadata, supports self-hosted asset URLs, and follows the same
  explicit public-route metadata as health and OpenAPI routes.
- `tenchi openapi --diff-ref REF --snapshot PATH` reads a historical snapshot
  directly from Git for pull-request compatibility gates, with the same text,
  JSON, and exit semantics as file-based `--diff`.

### Changed

- `tenchi new` now creates a lifespan-managed SQLite application by default,
  with schema setup at startup and an isolated commit-or-rollback transaction
  for every request. It retains a memory adapter for unit tests, mounts health,
  OpenAPI, and Swagger UI routes, tests persistence and rollback behavior
  through Tenchi's testing helpers, and includes a GitHub Actions workflow with
  a historical OpenAPI compatibility gate.
- The default Swagger UI assets now use version 5.32.9, including its current
  accessibility fixes, with updated subresource integrity metadata.

## [0.8.0] - 2026-07-18

### Added

- A version-aware Next.js documentation site with task-oriented MDX guides,
  responsive navigation, local search, anchored tables of contents, light and
  dark themes, generated `llms.txt` files, and a static GitHub Pages export at
  [tenchi.io](https://tenchi.io/).
  The site now separates the quickstart, mental model, core runtime,
  authentication, testing, operations, comparisons, and module reference into a
  coherent learning path.
- Deterministic application OpenAPI snapshots: `tenchi openapi --write`
  emits canonical, key-sorted JSON and `tenchi openapi --check` fails on drift
  with a semantic summary and unified diff. Description, security schemes, and
  public tags can be supplied so the CLI reproduces the served document. The
  generated starter and both examples now commit and test their snapshots,
  and CI verifies the workflow directly.
- Conservative OpenAPI compatibility reports: `tenchi openapi --diff`
  classifies changes against a committed snapshot as breaking, additive,
  metadata-only, or unknown. Breaking and unknown changes fail closed, while
  `--diff-format json` provides machine-readable output for automation. CI
  compares both examples with their snapshots from the base commit, and the
  generated starter documents the required pre-write workflow. The underlying
  analyzer is available from `tenchi.compatibility` for programmatic checks.
- Explicit public-operation metadata: `contract(public=True)` gives
  authentication hooks and OpenAPI one access-control signal instead of
  overloading documentation tags. `public` defaults to `False`; hooks decide
  how that metadata affects authentication. `health_route()` and
  `openapi_route()` default to public and allow `public=False`. The JSON route
  map now exposes the value.

### Changed

- Official Python support now covers 3.12, 3.13, and 3.14, with the complete
  CI suite running against every supported version.
- The documentation now uses a green visual identity and a lowercase `t` mark
  in both light and dark themes, including its favicon and installable-site
  metadata.
- Dark-mode code blocks now use a custom emerald, sage, and warm-amber syntax
  palette designed for the documentation site's green visual identity.
- Multiple successful responses now have one authoritative declaration:
  `response(Body, status=...)` returns a `ResponseDef`,
  `contract(responses=(...))` derives the aggregate body and header types, and
  `present(definition, body)` selects the wire response. This removes repeated
  aggregate unions while preserving strict presenter and typed-client
  inference. A single response with alternative top-level body schemas uses
  `response(A, B, status=...)`, which Pyright infers as `A | B`; nested unions
  keep their normal spelling. Each response definition declares one fixed
  object-shaped header schema. `ClientResponse.definition` identifies the
  selected definition; singular `contract(response=...)` declarations are
  unchanged.
- Declared media types are authoritative at runtime. Request bodies with a
  missing or mismatched `Content-Type` receive a framework-owned 415
  `UNSUPPORTED_MEDIA_TYPE`, and the typed client rejects successful and error
  responses whose `Content-Type` does not match their declared wire format.
  Charset-qualified text is encoded and decoded strictly in both directions,
  while unsupported declared charsets fail at composition. OpenAPI documents
  the 415 for every operation with a request body.

### Fixed

- Route composition now rejects equivalent templates whose path-parameter
  names differ instead of allowing declaration order to silently choose a
  handler. Runtime route specificity is deterministic, explicit `HEAD`
  contracts take precedence over Starlette's implicit `HEAD` handling, and
  405 responses report every method available at the matching path.
- Documentation examples now show dependency arrows in their true direction,
  a complete repository adapter, and the full relationship between reusable
  authorization abilities and their declared failure semantics. Visibility
  metadata and framework comparisons also use more precise, neutral language.
- The documentation shell now has consistent navigation, search, theme,
  table-of-contents, and code-copying behavior. Search keeps a 16px mobile
  input to prevent iOS Safari focus zoom, and mobile overlays contain their
  scrolling.

### Removed

- The experimental `SuccessDef`, `success()`, `contract(successes=...)`, and
  `ClientResponse.success` response API. Use `ResponseDef`, `response()`,
  `contract(responses=...)`, and `ClientResponse.definition` respectively.
- `openapi_schema(public_tags=...)`, `openapi_route(public_tags=...)`, and the
  CLI's `--public-tag`/`--no-public-tags` options. Set `public=True` on the
  contract instead; documentation tags no longer control security semantics.

## [0.7.0] - 2026-07-16

### Added

- Cancellation-safe request deadlines: `contract(timeout=...)` cooperatively
  cancels overdue route work, waits for request-scope rollback and cleanup, and
  returns a framework-owned 504 `REQUEST_TIMEOUT`. Timed operations document
  the 504 and `x-timeout-seconds` in OpenAPI.
- Named success outcomes and controlled Starlette response passthrough:
  `success()` definitions let one contract declare multiple successful
  statuses, bodies, media types, and header types; a typed synchronous
  `route(..., present=...)` presenter selects the result with `present()`.
  Passthrough outcomes preserve streaming, file, redirect, and background-task
  responses while Tenchi verifies their declared wire metadata. OpenAPI lists
  every outcome, and `ClientResponse.success` identifies and validates the
  status-specific result.
- Request outcome observers: `create_app(observers=...)` invokes sync or async
  observers in order after a matched route's request scope closes. Immutable
  `RequestOutcome` values carry request metadata, status, duration, and error
  ownership for metrics and tracing; observer failures are isolated and
  cannot alter responses.

- Contract-owned successful response headers: declare an object-shaped
  `response_headers=` type on `contract()`, then bind a synchronous, typed
  projector with `route(..., response_headers=...)`. Tenchi validates and
  safely serializes scalar header values before request-scope commit, rejects
  dynamic, undeclared, reserved, and injection-prone headers, and documents
  fixed header fields in OpenAPI. The typed client validates declared headers
  on every call; the new
  `Client.call_with_response()` returns `ClientResponse[Body, Headers]` with
  the validated body, headers, and underlying `httpx.Response` while
  `Client.call()` keeps its body-only API.
- Optimistic concurrency in the taskboard example: task responses carry strong
  `ETag` validators, task creation identifies its resource with `Location`,
  updates require `If-Match`, and both memory and SQLite repositories use
  monotonic versions with atomic compare-and-swap writes. Missing and stale
  preconditions are honest, documented 428 and 412 application errors, and
  existing SQLite task tables migrate safely during concurrent startup.
- Idempotent commands in the taskboard example: task creation requires a typed
  `Idempotency-Key`, atomically creates once across concurrent SQLite requests,
  and replays the original body, `Location`, and `ETag` for matching retries.
  Reusing a key with different input is a declared 409 application error, and
  rolled-back requests do not consume their keys.
- A dependency-free, one-page documentation site covering Tenchi's core
  workflow and framework features, with automatic GitHub Pages deployment.

### Changed

- `UnexpectedResponseError` now accepts and exposes an optional `reason` when
  a response has a declared success status but violates that outcome's wire
  contract.
- The release workflow now reruns the standalone taskboard checks and installs
  the built wheel into a clean environment before generating and validating a
  fresh application, feature, and use-case stub.

### Fixed

- Request deadlines remain authoritative when application code suppresses the
  injected cancellation: a late value can no longer escape as a successful
  response after the deadline has expired.
- Passthrough responses now apply header-injection checks to raw response
  headers, enforce declared media-type parameters such as `charset`, and
  reject streaming or materialized bodies for outcomes that declare no body.
  The typed client likewise rejects non-empty bodies for no-body successes,
  and injection-prone inbound request ids are replaced before being echoed.
- `present()` now preserves each `SuccessDef`'s body and header types for
  Pyright, and aggregate contract response types must exactly match the union
  of their named outcomes instead of advertising impossible client values.
- Observer request headers are now structurally read-only, so one observer
  cannot mutate the `RequestOutcome` seen by later observers.

## [0.6.0] - 2026-07-15

### Added

- The taskboard now separates staleness-tolerant task searches from writes and
  strong reads with a `TaskSearch` port backed by a read-only second SQLite
  connection. Tests cover committed-data visibility and rejected writes.
- `tenchi.execution`: `execute()` runs a use case from any entrypoint —
  worker, script, scheduler, test — with the server's boundary
  guarantees: input validated against the use case's own `request`
  annotation (Python data or raw JSON), undeclared inputs rejected, and
  the same context scoping as `create_app`. `open_context()` exposes
  that scoping directly, and the server now uses it too, so
  commit-on-success / rollback-on-error semantics are defined once.

- Request body size limits: `create_app(max_request_bytes=...)` caps
  bodies app-wide (default 1 MiB) and `contract(max_request_bytes=...)`
  overrides per route with a finite ceiling. Oversized bodies — by
  declared `Content-Length` or by actual stream size — are rejected
  with the framework's 413 `REQUEST_TOO_LARGE` before validation, and
  operations with request bodies document the 413 in OpenAPI.
  **Behavior change on upgrade**: existing apps gain the 1 MiB default
  cap; pass `max_request_bytes=None` to keep unlimited bodies. Clients
  that abandon an upload mid-stream now log at info (499), not as
  unhandled 500s.
- Route lifecycle on the wire: `contract(deprecated=...)` accepts an
  aware datetime and sends an RFC 9745 `Deprecation: @<unix-timestamp>`
  header (plain `True` sends the legacy `Deprecation: true` form), and
  the new `contract(sunset=...)` (aware datetime) sends an RFC 8594
  `Sunset` header and an `x-sunset` OpenAPI extension, both normalized
  to UTC.
- `tenchi routes --json`: the route table as a machine-readable app map
  (method, path, status, use case, errors, tags, lifecycle).
- `ExecutionError` (a `TypeError` subclass): every way an `execute()`
  call can be miswired — missing or positional-only parameters, extra
  required parameters, unannotated or unresolvable `request`
  annotations, unusable context sources — raises one deterministic,
  distinctly catchable type, so queue entrypoints can dead-letter
  miswiring instead of retrying it.

### Changed

- Consolidated the public documentation into a shorter root README and removed
  the separate design notes, roadmap, and example READMEs.
- `route()` now requires explicit annotations for contract-declared boundary
  inputs and the response, and verifies that they exactly match the contract at
  composition time. Contract inputs cannot be hidden behind `**kwargs`, and
  reserved input parameters that the contract does not declare are rejected.
- `execute()` now rejects sync use cases before opening their context, and
  `open_context()` validates that factories take no arguments before invoking
  them. Invalid wiring raises `ExecutionError`; exceptions raised inside a
  valid factory still propagate unchanged.
- Added `TenchiError` and `ConfigurationError` as public exception roots.
  Invalid contracts, route groups, client construction, app assembly, and
  OpenAPI generation now share the configuration type instead of leaking
  plain `ValueError` or Pydantic schema errors. `create_app()` also validates
  lifespan and hook call shapes at composition time. Existing named errors
  (`AppError`, `RouteBindingError`, `ExecutionError`, and
  `UnexpectedResponseError`) now participate in the common hierarchy.
  Error definitions and declaration collections are validated eagerly,
  `AppError` rejects undeclared response headers, and prefixed routes keep
  their default contract names aligned with their rewritten paths. Conflicting
  definitions for one wire error code and unsafe error-header values are also
  rejected before any response is sent. Client calls preflight every declared
  boundary type, malformed schema builders are consistently framed, invalid
  Starlette path syntax is reported as configuration, and contract text
  metadata and OpenAPI document options are type-checked eagerly. The typed
  client also requires the error source header before mapping an envelope to
  `AppError`, so framework-owned failures cannot collide with application
  error codes. Deferred Pydantic adapters are rebuilt during composition and
  rejected there if their forward references remain unresolved. Starlette path
  converters are now substituted by the typed client and normalized in
  OpenAPI while malformed parameter syntax is rejected at declaration;
  multi-scheme security correctly requires every scheme, malformed error
  envelopes remain unexpected responses, and documented error headers are
  deduplicated case-insensitively. Params, query, and header declarations must
  describe object-shaped input across server, client, and OpenAPI; structured
  `+json` media types use JSON encoding, and non-JSON response values that are
  not text or bytes trigger rollback as response-contract violations instead
  of being mislabeled as JSON. Pydantic aliases are now used consistently as
  wire names by the typed client, server response serializer, and OpenAPI.
- The taskboard worker validates payloads through `execute()`; its job
  registry is now just names to use cases. Deterministic failures —
  invalid payloads, miswired handlers, `AppError` rejections — are
  dead-lettered after rolling back the job's transaction, so a poison
  job can neither starve the queue behind it nor commit partial writes
  alongside its dead-letter record.
- `execute()` checks signatures eagerly with the same rules as
  `route()` (`**kwargs` use cases now accepted, positional-only and
  extra-required parameters rejected before the context opens),
  resolves only the `request` annotation (so `TYPE_CHECKING`-only
  context annotations work), honors a defaulted `request` parameter,
  and rejects sync context managers and bare async generators as
  context sources instead of passing them through unscoped.
- `tenchi doctor` treats `tenchi.execution` as runtime: domain code and
  use cases must not import it — running use cases is entrypoint work.
  Root re-exports (`from tenchi import execute` / `create_app` /
  `Client`) are now caught the same as their submodule spellings.

### Fixed

- `contract()` now accepts PEP 604 union annotation objects in its public
  typing, and the typed client distinguishes an omitted request from
  `request=None`, allowing nullable request types to send JSON `null`.
- OpenAPI allocates the framework error-envelope component only after all
  application schemas are known, keeping models named `ErrorResponse`,
  `ErrorResponse_2`, and so on collision-free regardless of route order.
- Repeated contract-declared request headers continue to use the last value,
  including when the header field has a Pydantic alias.
- `AppError` now frames malformed definitions and non-string message overrides
  as `ConfigurationError` instead of leaking incidental attribute errors or
  silently coercing values.

## [0.5.0] - 2026-07-14

### Added

- Established the framework's lane, explicit non-goals, and complexity
  budget for evaluating proposals.
- Defined the approach to events and background work: direct effects are
  ports, deferred effects use a transactional outbox port, and workers are
  ordinary entrypoints rather than a framework job runtime.
- API snapshot guard: `tests/api_snapshot.txt` records every public
  module, signature, field, and constant, and
  `tests/test_api_snapshot.py` fails when the surface drifts from it.
  Intentional changes regenerate the snapshot
  (`TENCHI_UPDATE_API_SNAPSHOT=1 uv run pytest
  tests/test_api_snapshot.py`) so API changes are always visible in
  review.
- The taskboard example demonstrates the transactional outbox end to end:
  `add_project_member` enqueues a `member_added` job through an
  `Outbox` port on the request's transaction (commit persists state and
  job atomically; rollback discards both), and the worker entrypoint
  (`app/server/worker.py`) validates payloads at the boundary,
  delivers notifications through an ordinary use case, and dead-letters
  unknown or malformed jobs.

### Changed

- README status section now reflects the providers decision and points
  at the roadmap instead of promising provider-backed infrastructure.
- `health_route` gained `check_timeout` (default 5 seconds): an async
  check that hangs now fails as `TimeoutError` and produces the promised
  503 instead of hanging the health endpoint.
- `openapi_route` gained `tags` (default `("docs",)`) so authentication
  hooks can exempt the document route by tag instead of hardcoding its
  path.
- `Client.call` now raises `TypeError` when passed an input the contract
  does not declare (previously silently dropped), raises `TypeError`
  for non-JSON request media types with non-`str`/`bytes` request types
  (previously silently sent JSON), and rejects empty path parameter
  values. Declared error headers (such as `Retry-After`) are now carried
  on the raised `AppError`.
- `route()` now fails at import time when a params model's fields do not
  match the path template's parameters, or when a path declares
  parameters without a params type — such routes could never succeed.
- `route_group` rejects prefixes ending in `/` (they built double-slash
  paths that never matched).
- `openapi_schema` raises on duplicate method+path pairs and on
  conflicting component schemas (two different models sharing a class
  name, or one model whose validation and serialization schemas
  diverge) instead of silently documenting the wrong schema.
- `tenchi doctor` got stricter: every non-test module under `app/` is
  parsed (syntax errors in server or unclassified files were previously
  invisible), unrecognized feature modules are findings, shared code
  may not import feature policies, the `# doctor: public` pragma only
  counts as a real comment, only `context.user` (not any `.user`)
  counts as an authorization reference, and `from app.server import
  context` now resolves per imported name instead of being flagged.
- CLI generators reject Python keywords as names (`tenchi make use-case
  todos return` previously generated unparseable code) and validate the
  feature argument.
- The roadmap's complexity budget gained a sixth rule: adversarial
  review before each release, with findings verified by repro before
  they are believed.

### Fixed

- Request validation failures from models with custom validators now
  return 422 as promised; previously the validator's exception object
  leaked into the error details and crashed serialization into a 500.
- A use-case result that fails response validation now raises through
  the request-scoped context, so the request's transaction rolls back
  instead of committing behind the 500.
- Query models with sequence fields (`tags: list[str]`) now accept a
  single occurrence (`?tags=a`); previously only zero or repeated
  occurrences validated.
- `AppError` details that are not JSON-native (datetimes, Decimals) are
  coerced to JSON-safe values instead of crashing the error response
  into an unhandled 500 without a request id.
- 405 responses keep the `Allow` header; HTTPException headers from
  middleware are preserved; the catch-all exception handler now carries
  the request id.
- `tenchi.testing` lifespan driver: startup failures chain the original
  exception, and stuck apps fail after a timeout with a diagnostic
  instead of hanging the suite.
- Taskboard: task updates now require write ability (members could
  previously modify tasks through the view policy), the task list shows
  member-visible tasks (it disagreed with `get`), outbox claiming is a
  single atomic UPDATE so concurrent workers cannot double-deliver, the
  worker loop survives job failures, connections enforce foreign keys
  and set a busy timeout with WAL enabled, and `member_added` payloads
  are self-contained (delivery no longer re-reads state that may have
  changed since enqueue). The todos API-key hook compares keys in
  constant time.

## [0.4.0] - 2026-07-14

### Added

- `tenchi.testing`: `open_client` and `open_http` — in-process test
  clients that drive the app's ASGI lifespan themselves, removing the
  need for `asgi-lifespan` in application test suites.
- `tenchi.pagination`: generic `Page[Item]` response model, `PageQuery`
  base for filterable list queries, and the `page()` constructor.
- `tenchi.health`: `health_route(checks=...)` — a health endpoint served
  through Tenchi's own route machinery; checks receive the app context,
  and failures map to a 503 `UNHEALTHY` envelope exposing exception class
  names only. Tagged `health` for hook exemption.
- `tenchi doctor` authorization consistency check: in an app where any
  use case references authorization (`require_user`, `context.user`, or a
  policy import), use cases that reference none are flagged unless marked
  with `# doctor: public` — a forgotten authorization check becomes a
  finding instead of an open endpoint. Apps with no authorization anywhere
  are left alone.
- The policies convention: `features/<feature>/policy.py` holds business
  authorization as plain functions taking their subjects as arguments;
  abilities live with the feature owning the subject. `tenchi doctor`
  gains a policy category enforcing that policies never import
  infrastructure, the app context, or the HTTP runtime, and
  `tenchi make feature` scaffolds `policy.py`.
- `create_app(middleware=...)`: a passthrough seam for Starlette
  middleware (CORS, compression, trusted hosts) — Tenchi composes the
  list into the underlying Starlette application without wrapping or
  re-exporting anything.
- Request ids: every response carries an `x-request-id` header — the
  inbound header when the client sends one (up to 200 characters),
  otherwise a generated UUID hex. Error envelopes include the id as
  `request_id`, hooks see it on `RequestInfo.request_id`, and server-side
  error logs are stamped with it, so a client-reported failure can be
  matched to its log line.
- OpenAPI security schemes: `openapi_schema` and `openapi_route` accept
  `security={"bearerAuth": {"type": "http", "scheme": "bearer"}}`-style
  declarations. Schemes land in `components.securitySchemes` and apply
  globally; operations whose tags intersect `public_tags`
  (default `("health",)`) are exempted with an empty security list,
  matching the hook-exemption convention.

## [0.3.0] - 2026-07-14

### Added

- Request-scoped contexts: `create_app`'s context factory may return an
  async context manager (typically an `@asynccontextmanager` function),
  entered at request start and exited at request end. Hook and use-case
  exceptions flow through `__aexit__` before the error response is built,
  so per-request transactions commit on success and roll back on error.
  The taskboard example now opens a connection and transaction per
  request this way. Tenchi uses ports, adapters, and scoped resources as
  its integration model instead of growing a provider-package tier.

- `Client` owns more of its transport: `Client(headers=...)` sends default
  headers on every request (the natural home for an `authorization`
  header), and `Client(transport=...)` constructs an owned client over any
  httpx transport — `Client(transport=httpx.ASGITransport(app=app))` makes
  in-process test clients one-liners with no separate httpx lifecycle to
  manage. `http=` remains for fully caller-configured clients and is now
  mutually exclusive with the other transport options.

- `Client(errors=...)`: client-level expected errors, the counterpart of
  `route_group(errors=...)` for errors the server's hooks may raise on
  any route. Discovered by the taskboard stress-test app: group-declared
  errors exist on amended contract copies inside the group, so a client
  calling with the original contract constants had no way to type them.
- `examples/taskboard/`: the stress-test application — projects and tasks
  with cross-feature validation, bearer-token authentication, ownership
  rules in use cases, pagination, partial updates, and SQLite adapters
  sharing one lifespan-managed connection. Runs as a standalone uv
  project with its own CI checks.

## [0.2.0] - 2026-07-14

### Added

- `tenchi doctor`: static dependency-direction and structure checks.
  Imports across `app/` are resolved (including relative imports) and
  validated against the architecture rules — use cases cannot import
  concrete infrastructure or the HTTP runtime, schemas and ports stay
  runtime-free, shared code cannot depend on features, infrastructure
  cannot reach back into use cases, routes, contracts, or server
  composition. Findings carry file, line, and the rule broken.
- `headers=` on contracts: request headers validated into a model and
  passed to the use case, completing the input surface alongside body,
  path, and query. HTTP names map to fields by lowercasing and swapping
  `-` for `_`; the typed client and the OpenAPI document reverse the
  mapping.
- `create_app(hooks=...)`: the authentication seam. Hooks receive a
  `RequestInfo` (method, path, lowercased headers, matched contract) and
  the request context, run before input validation, and either raise an
  `AppError` to reject or return an enriched context to attach identity.
- `route_group(errors=...)`: declare expected errors across every
  contract in a group — the ergonomic way to declare hook-raised errors,
  which also documents them on every route in the OpenAPI document.
- `tenchi.server.RequestInfo` exported from the package root.
- The todos example wires an optional API-key hook (`TODOS_API_KEY`).

## [0.1.0] - 2026-07-14

Initial release.

- Contracts defining and validating the HTTP boundary: JSON bodies, path
  and query parameters, success status, declared errors, documentation
  metadata, and non-JSON media types.
- Routes binding contracts to plain async use-case functions with
  import-time signature validation.
- An ASGI server (`create_app`) with request-scoped context creation,
  lifespan-managed resources, expected-error mapping, and a standard
  error envelope distinguishing framework-owned from app-owned errors.
- Protocol-based ports with memory and SQLite adapters in the todos
  example.
- A contract-driven typed `httpx` client.
- OpenAPI 3.1 generation from contracts, served through the framework's
  own route machinery.
- The `tenchi` CLI: `new`, `make feature`, `make use-case`, `routes`,
  `openapi`, `dev`.
