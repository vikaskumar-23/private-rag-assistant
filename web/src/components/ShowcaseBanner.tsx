/** The hosted copy says plainly where files go. */
export function HostedBanner() {
  return (
    <aside
      aria-label="About this copy"
      className="bg-mark px-4 py-2 text-center text-sm font-semibold text-on-mark"
    >
      This copy runs on a rented server: use sample or public files. The fully private version runs
      on your own computer.
    </aside>
  )
}
