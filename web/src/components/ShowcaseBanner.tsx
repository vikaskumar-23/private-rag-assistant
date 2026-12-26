import { repoUrl as configuredRepoUrl } from '../config'

export function ShowcaseBanner({ repoUrl = configuredRepoUrl }: { repoUrl?: string }) {
  return (
    <aside
      aria-label="About this demo"
      className="keyboard-open:hidden flex items-center justify-center gap-x-3 bg-mark px-4 py-1 text-center text-sm font-semibold text-on-mark"
    >
      <p>
        Recorded demo
        <span className="max-md:hidden">: the real app runs offline on your own computer</span>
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
