export function ShowcaseBanner() {
  return (
    <aside
      aria-label="About this demo"
      className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 bg-mark px-4 py-2 text-center text-sm font-semibold text-ink"
    >
      <p>
        PrivateRAG runs fully offline on your machine — this is a recorded demo; clone the repo to
        run it.
      </p>
      <a
        href="https://github.com/vikaskumar-23/private-rag-assistant"
        className="underline underline-offset-2"
      >
        Source on GitHub
      </a>
    </aside>
  )
}
