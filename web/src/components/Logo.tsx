/** A page with one highlighted line: the product in one picture. */
export function Logo({ className = 'size-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 28 28" className={className} aria-hidden>
      <path
        d="M7 3h10l5 5v17H7z"
        fill="var(--color-paper)"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <path d="M17 3v5h5" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <rect x="9.5" y="13" width="10" height="3.2" rx="1" fill="#FFE45C" />
      <path d="M10 14.6h9M10 19.5h9M10 9.5h5" stroke="currentColor" strokeWidth="1.4" />
    </svg>
  )
}
