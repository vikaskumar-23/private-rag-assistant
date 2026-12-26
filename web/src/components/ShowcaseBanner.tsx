import { repoUrl as configuredRepoUrl } from '../config'

export function ShowcaseBanner({ repoUrl = configuredRepoUrl }: { repoUrl?: string }) {
  return (
    <aside
      aria-label="About this demo"
      className="keyboard-open:hidden flex flex-wrap items-center justify-center gap-x-3 gap-y-1 bg-mark px-4 py-1 text-center md:py-2 text-sm font-semibold text-on-mark"
    >
      <p>
        PrivateRAG runs fully offline on your machine — this is a recorded demo
        {repoUrl ? '; clone the repo to run it.' : '.'}
      </p>
      <a href="https://privaterag-app.vercel.app" className="underline underline-offset-2">
        Try the live copy
      </a>
      {repoUrl && (
        <a href={repoUrl} className="underline underline-offset-2">
          Source on GitHub
        </a>
      )}
    </aside>
  )
}

/** The hosted copy says plainly where files go. */
export function HostedBanner() {
  return (
    <aside
      aria-label="About this copy"
      className="keyboard-open:hidden bg-mark px-4 py-1 text-center md:py-2 text-sm font-semibold text-on-mark"
    >
      This copy runs on a rented server: use sample or public files. The fully private version runs
      on your own computer.
    </aside>
  )
}
