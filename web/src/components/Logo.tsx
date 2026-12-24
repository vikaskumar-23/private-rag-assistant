/** A page with one highlighted line: the product in one picture. Same mark as the favicon. */
export function Logo({ className = 'size-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <path
        d="M7 2.5h12.5L26 9v20.5H7z"
        fill="var(--color-paper)"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinejoin="round"
      />
      <path
        d="M19 3v6.5h6.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinejoin="round"
      />
      <rect x="9.5" y="14" width="14" height="6" rx="1.2" fill="#ffd60a" />
      <path d="M11 11h6M11 24.5h11" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
      <path d="M11 17h11" stroke="#18212f" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  )
}
