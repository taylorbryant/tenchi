import { withBasePath } from "@/lib/base-path";
export function Footer() {
  return (
    <footer className="flex flex-wrap items-center gap-x-5 gap-y-2 pb-10 pt-14 text-sm text-ink-muted">
      <a className="grow hover:text-ink" href="https://taylor.page">
        Taylor Bryant
      </a>
      <a className="hover:text-ink" href="https://pypi.org/project/tenchi/">
        PyPI
      </a>
      <a className="hover:text-ink" href={withBasePath("/llms.txt")}>
        llms.txt
      </a>
    </footer>
  );
}
