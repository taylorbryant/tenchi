import type { Metadata } from "next";
import { Footer } from "@/components/footer";
import { Header, Sidebar } from "@/components/nav";
import "@fontsource-variable/inter";
import { withBasePath } from "@/lib/base-path";
import { getSiteUrl, siteDescription, siteName } from "@/lib/seo";
import "./globals.css";

const themeBootstrap = `(function(){try{var t=localStorage.getItem("tenchi-docs-theme");var d=t==="dark"||(t!=="light"&&matchMedia("(prefers-color-scheme: dark)").matches);if(d)document.documentElement.classList.add("dark")}catch(e){}})()`;

export const metadata: Metadata = {
  metadataBase: new URL(getSiteUrl()),
  applicationName: siteName,
  title: { default: siteName, template: `%s — ${siteName}` },
  description: siteDescription,
  keywords: [
    "Tenchi",
    "Python",
    "ASGI",
    "REST API",
    "contract-first",
    "OpenAPI",
    "Pydantic",
    "Starlette",
    "agents",
    "AI tools",
    "MCP",
  ],
  authors: [{ name: "Taylor Bryant", url: "https://taylor.page" }],
  creator: "Taylor Bryant",
  icons: { icon: withBasePath("/icon.svg") },
  manifest: withBasePath("/manifest.webmanifest"),
  robots: { index: true, follow: true },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" suppressHydrationWarning data-scroll-behavior="smooth">
      <body className="bg-bg font-sans text-ink antialiased">
        <script
          // biome-ignore lint/security/noDangerouslySetInnerHtml: static pre-paint theme bootstrap
          dangerouslySetInnerHTML={{ __html: themeBootstrap }}
        />
        <a
          href="#content"
          className="sr-only z-[200] rounded bg-bg px-3 py-2 text-accent focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
        >
          Skip to content
        </a>
        <div className="isolate">
          <Header />
          <div className="frame grid items-start gap-4 pt-9 sm:pt-12 lg:grid-cols-[13.25rem_minmax(0,1fr)] lg:gap-20 xl:gap-28">
            <Sidebar />
            <div className="min-w-0">
              <main id="content" tabIndex={-1}>
                {children}
              </main>
              <Footer />
            </div>
          </div>
        </div>
      </body>
    </html>
  );
}
