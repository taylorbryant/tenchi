export const siteName = "Tenchi";
export const siteDescription =
  "Build a Python API with typed contracts and plain async functions.";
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
          "Run the starter API and test a change to how it saves todos.",
        priority: 0.95,
      },
      {
        path: "/concepts",
        title: "Core concepts",
        navLabel: "Core concepts",
        description: "Follow a request from its contract to the database.",
        priority: 0.95,
      },
      {
        path: "/existing-project",
        title: "Existing projects",
        navLabel: "Existing projects",
        description: "Serve one endpoint in a Python project you already have.",
        priority: 0.95,
      },
      {
        path: "/agents",
        title: "Coding agents",
        navLabel: "Coding agents",
        description:
          "Give a coding agent a specific task and review its changes.",
        priority: 0.95,
      },
    ],
  },
  {
    label: "Building an API",
    routes: [
      {
        path: "/build-a-feature",
        title: "Add an endpoint",
        navLabel: "Add an endpoint",
        description: "Save a completed todo through a new PATCH endpoint.",
        priority: 0.85,
      },
      {
        path: "/secure-todos",
        title: "Secure the todos API",
        navLabel: "Secure a feature",
        description: "Limit reads and writes to each todo’s owner.",
        priority: 0.85,
      },
      {
        path: "/new-feature",
        title: "Build a new feature",
        navLabel: "Build a new feature",
        description: "Add private bookmarks to the starter and test two users.",
        priority: 0.85,
      },
      {
        path: "/architecture",
        title: "Project structure",
        navLabel: "Project structure",
        description: "Find the right file for each part of a feature.",
        priority: 0.85,
      },
      {
        path: "/contracts",
        title: "Contracts",
        navLabel: "Contracts",
        description:
          "Describe the HTTP request, successful response and possible errors.",
        priority: 0.85,
      },
      {
        path: "/application",
        title: "Use cases and ports",
        navLabel: "Use cases and ports",
        description: "Pass a repository into an async function.",
        priority: 0.85,
      },
      {
        path: "/server",
        title: "Routes and server",
        navLabel: "Routes and server",
        description:
          "Connect contracts to functions and build a Starlette app.",
        priority: 0.85,
      },
      {
        path: "/responses",
        title: "Responses",
        navLabel: "Responses",
        description: "Return typed headers, bodies and status codes.",
        priority: 0.85,
      },
      {
        path: "/errors",
        title: "Errors",
        navLabel: "Errors",
        description: "Define the errors callers can handle.",
        priority: 0.85,
      },
      {
        path: "/authentication",
        title: "Authentication",
        navLabel: "Authentication",
        description: "Verify identity and check permissions.",
        priority: 0.85,
      },
      {
        path: "/testing",
        title: "Testing",
        navLabel: "Testing",
        description: "Test a function, an API call and a raw HTTP response.",
        priority: 0.85,
      },
      {
        path: "/client",
        title: "Python client",
        navLabel: "Python client",
        description: "Call an API with its contract and handle errors.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "Development",
    routes: [
      {
        path: "/openapi",
        title: "OpenAPI",
        navLabel: "OpenAPI",
        description: "Review a change to the API before updating its snapshot.",
        priority: 0.85,
      },
      {
        path: "/mcp",
        title: "Connect a coding agent",
        navLabel: "Agent MCP",
        description:
          "Give an editor access to inspection, previews and checks.",
        priority: 0.85,
      },
      {
        path: "/change-plans",
        title: "Change plans",
        navLabel: "Change plans",
        description: "Generate a use case and verify its wiring and test.",
        priority: 0.85,
      },
    ],
  },
  {
    label: "Background work",
    routes: [
      {
        path: "/execution",
        title: "Workers and scripts",
        navLabel: "Workers and scripts",
        description: "Run a use case outside an HTTP request.",
        priority: 0.85,
      },
      {
        path: "/jobs",
        title: "Background jobs",
        navLabel: "Background jobs",
        description: "Queue a typed message and dispatch it to a handler.",
        priority: 0.85,
      },
      {
        path: "/tasks",
        title: "Operational tasks",
        navLabel: "Operational tasks",
        description: "Run maintenance commands with validated inputs.",
        priority: 0.85,
      },
      {
        path: "/reliability",
        title: "Retries and delivery",
        navLabel: "Retries and delivery",
        description: "Keep database writes and deferred work in sync.",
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
        description: "Decide what to check before a release.",
        priority: 0.85,
      },
      {
        path: "/configuration",
        title: "Configuration",
        navLabel: "Configuration",
        description: "Validate environment settings at startup.",
        priority: 0.85,
      },
      {
        path: "/database",
        title: "Database transactions",
        navLabel: "Databases",
        description: "Scope a transaction to each request.",
        priority: 0.85,
      },
      {
        path: "/idempotency",
        title: "Idempotency",
        navLabel: "Idempotency",
        description: "Replay the result of a repeated write.",
        priority: 0.85,
      },
      {
        path: "/rate-limits",
        title: "Rate limits",
        navLabel: "Rate limits",
        description: "Apply a quota to an authenticated user.",
        priority: 0.85,
      },
      {
        path: "/webhooks",
        title: "Signed webhooks",
        navLabel: "Signed webhooks",
        description: "Verify an incoming event before reading its payload.",
        priority: 0.85,
      },
      {
        path: "/observability",
        title: "Observability",
        navLabel: "Observability",
        description: "Measure requests without collecting payloads.",
        priority: 0.85,
      },
      {
        path: "/preflight",
        title: "Preflight checks",
        navLabel: "Preflight checks",
        description: "Test access to deployment dependencies.",
        priority: 0.85,
      },
      {
        path: "/deployment",
        title: "Deployment",
        navLabel: "Deployment",
        description: "Run an ASGI server and check its health.",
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
        description: "Keep a model provider behind a Python interface.",
        priority: 0.85,
      },
      {
        path: "/tools",
        title: "Application tools",
        navLabel: "Application tools",
        description: "Expose a use case to a machine caller.",
        priority: 0.85,
      },
      {
        path: "/tool-mcp",
        title: "Application MCP",
        navLabel: "Application MCP",
        description: "Control tool discovery, approval and access.",
        priority: 0.85,
      },
      {
        path: "/evaluations",
        title: "Evaluations",
        navLabel: "Evaluations",
        description: "Measure quality and usage on known inputs.",
        priority: 0.85,
      },
      {
        path: "/fieldnotes",
        title: "Fieldnotes example",
        navLabel: "Fieldnotes example",
        description: "Run a backend that answers questions with citations.",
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
        description: "Look up a Tenchi command or option.",
        priority: 0.85,
      },
      {
        path: "/reference",
        title: "Python API",
        navLabel: "Python API",
        description: "Look up signatures, return values and common mistakes.",
        priority: 0.85,
      },
      {
        path: "/troubleshooting",
        title: "Troubleshooting",
        navLabel: "Troubleshooting",
        description:
          "Diagnose startup errors, failed requests and failing checks.",
        priority: 0.85,
      },
      {
        path: "/stability",
        title: "Releases and upgrades",
        navLabel: "Upgrading",
        description: "Check compatibility when updating Tenchi.",
        priority: 0.85,
      },
      {
        path: "/comparisons",
        title: "Choosing a framework",
        navLabel: "Comparisons",
        description: "Compare how Python frameworks define an endpoint.",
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
