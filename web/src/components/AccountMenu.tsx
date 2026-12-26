import { LogIn, LogOut, X } from 'lucide-react'
import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react'
import { currentUser, deleteAccount, signIn, signOut, subscribe } from '../api/session'

/** Sign in, create an account, sign out or delete it: the hosted copy only. */
export function AccountMenu({ onChange }: { onChange: () => void }) {
  const user = useSyncExternalStore(subscribe, currentUser)
  const [open, setOpen] = useState(false)

  if (user)
    return (
      <div className="flex items-center gap-2 text-sm">
        {/* Narrower screens have no room here: the sidebar shows these instead. */}
        <div className="hidden items-center gap-2 lg:flex">
          <AccountDetails onDone={onChange} />
        </div>
        <button
          type="button"
          onClick={() => void signOut().then(onChange)}
          title="Sign out"
          className="inline-flex size-11 items-center justify-center gap-1.5 whitespace-nowrap rounded-md hover:bg-mist sm:size-auto sm:px-2 sm:py-2"
        >
          <LogOut aria-hidden className="size-4.5" />
          <span className="sr-only sm:not-sr-only">Sign out</span>
        </button>
      </div>
    )

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-2 text-sm font-semibold hover:bg-mist"
      >
        <LogIn aria-hidden className="size-4.5" />
        Sign in
      </button>
      {open && <SignInDialog onClose={() => setOpen(false)} onDone={onChange} />}
    </>
  )
}

function SignInDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog || dialog.open) return
    if (typeof dialog.showModal === 'function') dialog.showModal()
    else dialog.open = true // test environments without <dialog> support
  }, [])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await signIn(mode, email, password)
      onClose()
      onDone()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby="signin-title"
      className="w-[min(26rem,calc(100vw-2rem))] rounded-xl border border-rule bg-paper p-6 text-ink backdrop:bg-black/40"
    >
      <div className="flex items-start justify-between">
        <h2 id="signin-title" className="text-lg font-semibold">
          {mode === 'login' ? 'Sign in' : 'Create an account'}
        </h2>
        <button type="button" onClick={onClose} className="rounded p-1.5 hover:bg-mist">
          <X aria-hidden className="size-4.5" />
          <span className="sr-only">Close</span>
        </button>
      </div>
      <p className="mt-2 text-sm text-ink-soft">
        An account keeps your files apart from other people&apos;s, but they are stored on a rented
        server. There is no email check and a lost password cannot be recovered.
      </p>
      <form onSubmit={submit} className="mt-4 grid gap-3">
        <label className="grid gap-1 text-sm">
          Email
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="rounded-md border border-rule bg-paper px-3 py-2"
          />
        </label>
        <label className="grid gap-1 text-sm">
          Password
          <input
            type="password"
            required
            minLength={8}
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="rounded-md border border-rule bg-paper px-3 py-2"
          />
        </label>
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-ink px-3 py-2.5 font-semibold text-paper disabled:opacity-60"
        >
          {mode === 'login' ? 'Sign in to your account' : 'Create the account'}
        </button>
      </form>
      <button
        type="button"
        onClick={() => setMode(mode === 'login' ? 'signup' : 'login')}
        className="mt-3 text-sm underline underline-offset-2"
      >
        {mode === 'login' ? 'New here? Create an account' : 'Already have an account? Sign in'}
      </button>
    </dialog>
  )
}

/** Whose account this is, and the way to delete it. */
export function AccountDetails({ onDone }: { onDone: () => void }) {
  const user = useSyncExternalStore(subscribe, currentUser)
  return (
    <>
      <span className="min-w-0 max-w-48 truncate text-ink-soft">{user}</span>
      <DeleteAccount onDone={onDone} />
    </>
  )
}

function DeleteAccount({ onDone }: { onDone: () => void }) {
  async function remove() {
    const password = window.prompt(
      'Delete your account with every document and chat in it? Type your password to confirm.',
    )
    if (!password) return
    try {
      await deleteAccount(password)
      onDone()
    } catch (err) {
      window.alert((err as Error).message)
    }
  }
  return (
    <button
      type="button"
      onClick={() => void remove()}
      className="whitespace-nowrap rounded-md px-2 py-2 text-sm text-ink-soft hover:bg-mist hover:text-danger"
    >
      Delete account
    </button>
  )
}
