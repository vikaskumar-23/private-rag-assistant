/** The product mark: a page with one highlighted line, on a dark tile. Same as the favicon. */
export function Logo({ className = 'size-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="7" fill="#18212f" />
      <path d="M9 4.5h10.5L25 10v17.5H9z" fill="#ffffff" />
      <path d="M19.5 4.5V10H25z" fill="#aab2bd" />
      <rect x="6" y="14" width="20" height="7" rx="1.5" fill="#ffd60a" />
    </svg>
  )
}
