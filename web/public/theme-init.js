// Same rule as src/lib/theme.ts, run before the first paint so the page never flashes. A file,
// not an inline script, so the Content-Security-Policy can allow scripts from this site only.
try {
  var saved = localStorage.getItem('privaterag-theme')
  var dark =
    saved === 'light' || saved === 'dark'
      ? saved === 'dark'
      : matchMedia('(prefers-color-scheme: dark)').matches
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
} catch (e) {}
