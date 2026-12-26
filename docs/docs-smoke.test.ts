import { describe, expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import GithubSlugger from "github-slugger";
import {
  docsRoutes,
  docsSections,
  getAdjacentDocsRoutes,
  getSectionLabel,
} from "./lib/docs";
import { search } from "./lib/search";
import { cleanPage } from "./scripts/build-llms-txt";
import { parsePage } from "./scripts/build-search-index";

const docsRoot = import.meta.dir;
const contentRoot = path.join(docsRoot, "content");

function pagePath(route: string): string {
  return route === "/"
    ? path.join(contentRoot, "index.mdx")
    : path.join(contentRoot, `${route.slice(1)}.mdx`);
}

function withoutCode(source: string): string {
  return source.replace(/```[^\n`]*\n[\s\S]*?```/g, "");
}

function headingIds(source: string): Set<string> {
  const slugger = new GithubSlugger();
  const ids = new Set<string>();
  for (const match of withoutCode(source).matchAll(/^#{1,6}\s+(.+)$/gm)) {
    const heading = (match[1] ?? "")
      .replace(/\s+#+\s*$/, "")
      .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/[`*]/g, "")
      .trim();
    ids.add(slugger.slug(heading));
  }
  for (const match of withoutCode(source).matchAll(
    /^<details id="([^"]+)">/gm,
  )) {
    ids.add(match[1]);
  }
  return ids;
}

describe("documentation", () => {
  test("navigation keeps each topic in one section", () => {
    expect(docsSections.map((section) => section.label)).toEqual([
      "Get started",
      "Tutorials",
      "Building an API",
      "Checks and coding agents",
      "Background work",
      "Production",
      "AI and tools",
      "Reference",
    ]);
    expect(new Set(docsRoutes.map((r) => r.path)).size).toBe(docsRoutes.length);
    expect(getSectionLabel("/getting-started")).toBe("Get started");
    expect(getSectionLabel("/new-feature")).toBe("Tutorials");
    expect(getSectionLabel("/contracts")).toBe("Building an API");
    expect(getSectionLabel("/agents")).toBe("Checks and coding agents");
    expect(getSectionLabel("/troubleshooting")).toBe("Reference");
    expect(getSectionLabel("/mcp")).toBe("Checks and coding agents");
    expect(getSectionLabel("/tool-mcp/")).toBe("AI and tools");
  });

  test("every registered route has an MDX page", () => {
    expect(
      docsRoutes
        .map((route) => pagePath(route.path))
        .filter((file) => !existsSync(file)),
    ).toEqual([]);
  });

  test("page headings state the task promised by navigation", () => {
    for (const route of docsRoutes) {
      const source = withoutCode(readFileSync(pagePath(route.path), "utf8"));
      expect(source.match(/^#\s+(.+)$/m)?.[1]).toBe(route.title);
    }
  });

  test("every registered route has canonical previous and next navigation", () => {
    for (const [index, route] of docsRoutes.entries()) {
      expect(getAdjacentDocsRoutes(route.path)).toEqual({
        previous: index > 0 ? docsRoutes[index - 1] : undefined,
        next: index < docsRoutes.length - 1 ? docsRoutes[index + 1] : undefined,
      });
    }

    const pageSource = readFileSync(
      path.join(docsRoot, "app/[[...slug]]/page.tsx"),
      "utf8",
    );
    expect(pageSource).toContain("<PrevNext path={path} />");
  });

  test("internal links resolve to registered pages and headings", () => {
    const liveRoutes = new Set<string>(docsRoutes.map((route) => route.path));
    const pageHeadings = new Map<string, Set<string>>(
      docsRoutes.map((route) => {
        const source = readFileSync(pagePath(route.path), "utf8");
        return [route.path, headingIds(source)] as const;
      }),
    );
    const problems: string[] = [];

    for (const route of docsRoutes) {
      const source = withoutCode(readFileSync(pagePath(route.path), "utf8"));
      for (const match of source.matchAll(/\]\(([/#][^()\s]*)\)/g)) {
        const target = match[1] ?? "";
        const [rawPath, anchor] = target.split("#", 2);
        const targetPath = rawPath === "" ? route.path : rawPath;
        if (targetPath.includes(".")) continue;
        if (!liveRoutes.has(targetPath)) {
          problems.push(`${route.path}: missing page ${targetPath}`);
        } else if (anchor && !pageHeadings.get(targetPath)?.has(anchor)) {
          problems.push(`${route.path}: missing anchor ${target}`);
        }
      }
    }

    expect(problems).toEqual([]);
  });

  test("search reaches every heading and expandable example", () => {
    for (const route of docsRoutes) {
      const source = readFileSync(pagePath(route.path), "utf8");
      const entries = parsePage(source, {
        route: route.path,
        pageTitle: route.title,
        sectionLabel: getSectionLabel(route.path) ?? "",
      });
      const ids = headingIds(source);
      expect(new Set(entries.map((entry) => entry.headingId)).size).toBe(
        entries.length,
      );
      expect(
        entries.filter((entry) => entry.headingId && !ids.has(entry.headingId)),
      ).toEqual([]);
      expect(entries.length).toBe(ids.size);
      if (route.path === "/reference") {
        expect(
          search(entries, "verify_rate_limit_store")[0]?.entry.headingId,
        ).toBe("runtime");
      }
    }
  });

  test("agent text extraction keeps prose and code", () => {
    const cleaned = cleanPage(
      `# Title\n\nText.\n\n\`\`\`python\nprint(1)\n\`\`\``,
    );
    expect(cleaned).toContain("Text.");
    expect(cleaned).toContain("print(1)");
    expect(cleaned).not.toContain("# Title");
  });

  test("agent guides preserve code blocks verbatim, including blank lines", () => {
    const fences = /```[^\n`]*\n[\s\S]*?```/g;
    for (const route of docsRoutes) {
      const source = readFileSync(pagePath(route.path), "utf8");
      expect(cleanPage(source).match(fences)).toEqual(source.match(fences));
    }
  });

  test("agents can match each feature file to its code block", () => {
    const source = readFileSync(pagePath("/new-feature"), "utf8");
    const text = cleanPage(source);
    const files = [...source.matchAll(/<summary>(.+\.py)<\/summary>/g)];
    expect(files.length).toBeGreaterThan(0);
    expect(text).not.toContain("<details");
    for (const [, filename] of files) {
      expect(text).toContain(`${filename}\n\n\`\`\`python\n# ${filename}\n`);
    }
  });

  test("shared shell keeps its mobile interaction safeguards", () => {
    const searchSource = readFileSync(
      path.join(docsRoot, "components/search.tsx"),
      "utf8",
    );
    const themeSource = readFileSync(
      path.join(docsRoot, "components/theme-toggle.tsx"),
      "utf8",
    );
    const navSource = readFileSync(
      path.join(docsRoot, "components/nav.tsx"),
      "utf8",
    );

    // iOS Safari zooms focused inputs whose computed font size is below 16px.
    expect(searchSource).toContain("text-base text-ink");
    expect(searchSource).toContain("sm:text-sm");
    expect(searchSource).toContain("overscroll-contain");

    expect(themeSource).not.toMatch(/[☼◫☾]/);
    expect(themeSource).toContain("Choose theme");
    expect(navSource).toContain("overscroll-contain");
    expect(navSource).toContain("showModal()");
    expect(navSource).toContain("aria-current");
    expect(navSource.match(/<NavLinks\b/g)?.length).toBe(2);
  });
});
