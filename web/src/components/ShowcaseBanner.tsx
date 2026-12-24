import { repoUrl as configuredRepoUrl } from '../config'

export function ShowcaseBanner({ repoUrl = configuredRepoUrl }: { repoUrl?: string }) {
  return (
    <aside
      aria-label="About this demo"
      className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 bg-mark px-4 py-2 text-center text-sm font-semibold text-on-mark"
    >
      <p>
        PrivateRAG runs fully offline on your machine — this is a recorded demo
        {repoUrl ? '; clone the repo to run it.' : '.'}
      </p>
      {repoUrl && (
        <a href={repoUrl} className="underline underline-offset-2">
          Source on GitHub
        </a>
      )}
    </aside>
  )
}
