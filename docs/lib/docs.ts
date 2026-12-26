export const siteName = "Tenchi";
export const siteDescription =
  "A Python framework for building APIs with typed contracts and plain async functions.";
export const defaultSiteUrl = "https://tenchi.io";

export const docsSections = [
  {
    label: "Get started",
    routes: [
      {
        path: "/",
        title: "Tenchi",
        navLabel: "Introduction",
        description: siteDescription,
        priority: 1,
      },
      {
        path: "/getting-started",
        title: "Quickstart",
        navLabel: "Quickstart",
        description:
          "Run the starter API, save a todo and change how titles are validated.",
        priority: 0.95,
      },
      {
        path: "/concepts",
        title: "Core concepts",
        navLabel: "Core concepts",
        description:
          "How contracts, routes, use cases, ports and adapters fit together, explained by following one request.",
        priority: 0.95,
      },
      {
        path: "/architecture",
        title: "Project structure",
        navLabel: "Project structure",
        description:
          "Where each kind of file goes in a Tenchi project, and what it can import.",
        priority: 0.9,
      },
      {
        path: "/existing-project",
        title: "Existing projects",
        navLabel: "Existing projects",
        description:
          "Add one Tenchi endpoint to a Python project you already have, in a single file.",
        priority: 0.95,
      },
      {
        path: "/comparisons",
        title: "Choosing a framework",
        navLabel: "Choosing a framework",
        description:
          "When Tenchi is a good fit, what you give up and how it compares with FastAPI, Litestar and others.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "Tutorials",
    routes: [
      {
        path: "/build-a-feature",
        title: "Add an endpoint",
        navLabel: "Add an endpoint",
        description:
          "Add an endpoint that marks a todo complete, from the contract to the database and tests.",
        priority: 0.9,
      },
      {
        path: "/secure-todos",
        title: "Secure the todos API",
        navLabel: "Secure the todos API",
        description:
          "Add sign-in tokens and give each person their own private list of todos.",
        priority: 0.9,
      },
      {
        path: "/new-feature",
        title: "Build a new feature",
        navLabel: "Build a new feature",
        description:
          "Build private bookmarks from scratch, next to an API that stays public.",
        priority: 0.9,
      },
    ],
  },
  {
    label: "Building an API",
    routes: [
      {
        path: "/contracts",
        title: "Contracts",
        navLabel: "Contracts",
        description:
          "Describe an endpoint’s URL, inputs, responses and errors in one place.",
        priority: 0.85,
      },
      {
        path: "/application",
        title: "Use cases and ports",
        navLabel: "Use cases and ports",
        description:
          "Write the function behind an endpoint and keep it separate from the database.",
        priority: 0.85,
      },
      {
        path: "/server",
        title: "Routes and server",
        navLabel: "Routes and server",
        description:
          "Connect contracts to functions, build the app and give each request its own context.",
        priority: 0.85,
      },
      {
        path: "/responses",
        title: "Responses",
        navLabel: "Responses",
        description:
          "Return headers, more than one success status, files and streams.",
        priority: 0.85,
      },
      {
        path: "/errors",
        title: "Errors",
        navLabel: "Errors",
        description:
          "Give callers stable error codes they can handle, and trace a failed request.",
        priority: 0.85,
      },
      {
        path: "/authentication",
        title: "Authentication",
        navLabel: "Authentication",
        description:
          "Find out who is making a request and decide what they can do.",
        priority: 0.85,
      },
      {
        path: "/database",
        title: "Database transactions",
        navLabel: "Database transactions",
        description:
          "Give each request its own transaction, prevent lost updates and run migrations safely.",
        priority: 0.85,
      },
      {
        path: "/configuration",
        title: "Configuration",
        navLabel: "Configuration",
        description:
          "Read settings from the environment and check them when your app starts.",
        priority: 0.85,
      },
      {
        path: "/testing",
        title: "Testing",
        navLabel: "Testing",
        description:
          "Test a function on its own or through HTTP, without starting a server.",
        priority: 0.85,
      },
      {
        path: "/client",
        title: "Python client",
        navLabel: "Python client",
        description:
          "Call your API from other Python code with full types, errors and retries.",
        priority: 0.85,
      },
      {
        path: "/openapi",
        title: "OpenAPI",
        navLabel: "OpenAPI",
        description:
          "Generate an OpenAPI document and find out when a change would break existing callers.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "Checks and coding agents",
    routes: [
      {
        path: "/verification",
        title: "Checking and verifying changes",
        navLabel: "Checks and verification",
        description:
          "What tenchi check and tenchi verify do, how to read the results and how to choose what’s required.",
        priority: 0.9,
      },
      {
        path: "/agents",
        title: "Coding agents",
        navLabel: "Coding agents",
        description:
          "What a coding agent can use in a Tenchi project, and how to review its work.",
        priority: 0.95,
      },
      {
        path: "/mcp",
        title: "Connect a coding agent",
        navLabel: "Agent MCP server",
        description:
          "Connect your editor to Tenchi’s MCP server so an agent can inspect and check your project.",
        priority: 0.85,
      },
      {
        path: "/change-plans",
        title: "Change plans",
        navLabel: "Change plans",
        description:
          "Record what a finished change should contain, then check that it does.",
        priority: 0.8,
      },
    ],
  },
  {
    label: "Background work",
    routes: [
      {
        path: "/jobs",
        title: "Background jobs",
        navLabel: "Background jobs",
        description:
          "Send typed messages to a queue and handle them in a worker.",
        priority: 0.85,
      },
      {
        path: "/tasks",
        title: "Operational tasks",
        navLabel: "Operational tasks",
        description:
          "Run repairs and backfills as commands with validated input.",
        priority: 0.85,
      },
      {
        path: "/execution",
        title: "Workers and scripts",
        navLabel: "Workers and scripts",
        description:
          "Run a use case from a script, a cron job or your own worker.",
        priority: 0.85,
      },
      {
        path: "/reliability",
        title: "Retries and delivery",
        navLabel: "Retries and delivery",
        description:
          "Make sure follow-up work isn’t lost when something fails, and handle duplicates.",
        priority: 0.85,
      },
      {
        path: "/idempotency",
        title: "Idempotency",
        navLabel: "Idempotency",
        description:
          "Let callers retry a write safely without creating a second record.",
        priority: 0.85,
      },
      {
        path: "/webhooks",
        title: "Signed webhooks",
        navLabel: "Signed webhooks",
        description:
          "Receive events from another service and check that they’re genuine.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "Production",
    routes: [
      {
        path: "/production",
        title: "Production checklist",
        navLabel: "Checklist",
        description:
          "What to decide before you launch, and what to check at each stage of a release.",
        priority: 0.85,
      },
      {
        path: "/deployment",
        title: "Deployment",
        navLabel: "Deployment",
        description:
          "Run your app with an ASGI server, set up health checks and release a new version.",
        priority: 0.85,
      },
      {
        path: "/preflight",
        title: "Preflight checks",
        navLabel: "Preflight checks",
        description:
          "Check that a new version can reach its database and other services before it goes live.",
        priority: 0.85,
      },
      {
        path: "/rate-limits",
        title: "Rate limits",
        navLabel: "Rate limits",
        description: "Limit how often each user can do something.",
        priority: 0.85,
      },
      {
        path: "/observability",
        title: "Observability",
        navLabel: "Observability",
        description:
          "Report request times and errors with OpenTelemetry or your own logs.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "AI and tools",
    routes: [
      {
        path: "/ai",
        title: "AI features",
        navLabel: "AI features",
        description:
          "Call a language model from your app without tying your code to one provider.",
        priority: 0.85,
      },
      {
        path: "/tools",
        title: "Application tools",
        navLabel: "Application tools",
        description:
          "Let an AI agent call your use cases, with your own permission rules.",
        priority: 0.85,
      },
      {
        path: "/tool-mcp",
        title: "Application MCP",
        navLabel: "Application MCP",
        description:
          "Offer your tools to AI apps over MCP, and control who can see and call them.",
        priority: 0.85,
      },
      {
        path: "/evaluations",
        title: "Evaluations",
        navLabel: "Evaluations",
        description:
          "Score a model’s answers so you can tell if a change made them better or worse.",
        priority: 0.85,
      },
      {
        path: "/fieldnotes",
        title: "Fieldnotes example",
        navLabel: "Fieldnotes example",
        description:
          "Run an example app that answers questions from saved documents, with citations.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "Reference",
    routes: [
      {
        path: "/cli",
        title: "CLI reference",
        navLabel: "CLI commands",
        description:
          "Every Tenchi command, with its options and what it’s for.",
        priority: 0.85,
      },
      {
        path: "/reference",
        title: "Python API",
        navLabel: "Python API",
        description:
          "Signatures and explanations for Tenchi’s functions and classes.",
        priority: 0.85,
      },
      {
        path: "/troubleshooting",
        title: "Troubleshooting",
        navLabel: "Troubleshooting",
        description:
          "Find out why a request, a check or your app’s startup is failing.",
        priority: 0.85,
      },
      {
        path: "/stability",
        title: "Releases and upgrades",
        navLabel: "Upgrading",
        description:
          "How to upgrade Tenchi safely, and what changed in recent versions.",
        priority: 0.85,
      },
    ],
  },
] as const;

export type DocsRoute = (typeof docsSections)[number]["routes"][number];
export type DocsPath = DocsRoute["path"];

export const docsRoutes: readonly DocsRoute[] = docsSections.reduce<
  DocsRoute[]
>((routes, section) => {
  routes.push(...section.routes);
  return routes;
}, []);

export function getDocsRoute(path: DocsPath) {
  return docsRoutes.find((route) => route.path === path);
}

export function getAdjacentDocsRoutes(path: DocsPath): {
  previous: DocsRoute | undefined;
  next: DocsRoute | undefined;
} {
  const index = docsRoutes.findIndex((route) => route.path === path);
  return {
    previous: index > 0 ? docsRoutes[index - 1] : undefined,
    next: index < docsRoutes.length - 1 ? docsRoutes[index + 1] : undefined,
  };
}

export function getSectionLabel(path: string): string | undefined {
  return docsSections.find((section) =>
    section.routes.some((route) =>
      route.path === "/"
        ? path === "/"
        : path === route.path || path.startsWith(`${route.path}/`),
    ),
  )?.label;
}
