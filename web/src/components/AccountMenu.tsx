import { LogIn, LogOut, X } from 'lucide-react'
import {
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type FormEvent,
  type ReactNode,
} from 'react'
import {
  currentUser,
  deleteAccount,
  hasPassword,
  LinkRequired,
  signIn,
  signInWithGoogle,
  signOut,
  subscribe,
} from '../api/session'
import { GoogleButton } from './GoogleButton'

/** Sign in, create an account, sign out or delete it: the hosted copy only. */
export function AccountMenu({ onChange }: { onChange: () => void }) {
  const user = useSyncExternalStore(subscribe, currentUser)
  const [open, setOpen] = useState(false)
  const signedIn = useRef(user !== null)

  // A session can also end elsewhere (signed out everywhere, account deleted): the documents and
  // chats on the page belong to it. Never for a visitor who was not signed in.
  useEffect(() => {
    if (signedIn.current && user === null) onChange()
    signedIn.current = user !== null
  }, [user, onChange])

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
        <LogIn aria-hidden className="size-4.5 max-[359px]:hidden" />
        Sign in
      </button>
      {open && <SignInDialog onClose={() => setOpen(false)} onDone={onChange} />}
    </>
  )
}

function Dialog({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog || dialog.open) return
    if (typeof dialog.showModal === 'function') dialog.showModal()
    else dialog.open = true // test environments without <dialog> support
  }, [])

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby="dialog-title"
      className="m-auto w-[min(26rem,calc(100vw-2rem))] rounded-xl border border-rule bg-paper p-6 text-ink backdrop:bg-black/40"
    >
      <div className="flex items-start justify-between">
        <h2 id="dialog-title" className="text-lg font-semibold">
          {title}
        </h2>
        <button type="button" onClick={onClose} className="rounded p-1.5 hover:bg-mist">
          <X aria-hidden className="size-4.5" />
          <span className="sr-only">Close</span>
        </button>
      </div>
      {children}
    </dialog>
  )
}

const TEXT = {
  login: {
    title: 'Sign in',
    submit: 'Sign in to your account',
    other: 'New here? Create an account',
  },
  signup: {
    title: 'Create an account',
    submit: 'Create the account',
    other: 'Already have an account? Sign in',
  },
  link: { title: 'Link your Google account', submit: 'Link and sign in', other: '' },
}

function SignInDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [mode, setMode] = useState<keyof typeof TEXT>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [google, setGoogle] = useState('') // Google's answer, while linking
  const [canReplace, setCanReplace] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const passwordField = useRef<HTMLInputElement>(null)
  const text = TEXT[mode]

  // Google's button had the focus and is gone now.
  useEffect(() => {
    if (mode === 'link') passwordField.current?.focus()
  }, [mode])

  async function attempt(signingIn: Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await signingIn
      onClose()
      onDone()
    } catch (err) {
      if (err instanceof LinkRequired) {
        setPassword('')
        setCanReplace(err.canReplace)
        setMode('link')
      } else setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    void attempt(
      mode === 'link'
        ? signInWithGoogle(google, { link_password: password })
        : signIn(mode, email, password),
    )
  }

  return (
    <Dialog title={text.title} onClose={onClose}>
      <p className="mt-2 text-sm text-ink-soft">
        {mode === 'link'
          ? 'This email already has an account. Type its password once; after that, Google signs you in.'
          : "Your files are stored on a rented server, apart from other people's: use sample or public files only. There is no email check, and a lost password cannot be recovered."}
      </p>
      <form onSubmit={submit} className="mt-4 grid gap-3">
        {mode !== 'link' && (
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
        )}
        <label className="grid gap-1 text-sm">
          Password
          <input
            ref={passwordField}
            type="password"
            required
            minLength={8}
            autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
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
        {busy && (
          <p role="status" className="text-sm text-ink-soft">
            Signing you in
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-ink px-3 py-2.5 font-semibold text-paper disabled:opacity-60"
        >
          {text.submit}
        </button>
      </form>
      {mode === 'link' && canReplace && (
        <>
          <p className="mt-4 border-t border-rule pb-3 pt-4 text-sm text-ink-soft">
            Not your password? Google confirms that this email is yours, so you can remove the
            password. Everyone who signed in with it is signed out. Files and chats already in the
            account stay.
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => void attempt(signInWithGoogle(google, { replace_password: true }))}
            className="w-full rounded-lg border border-rule px-3 py-2.5 font-semibold hover:bg-mist disabled:opacity-60"
          >
            Remove password and sign in
          </button>
        </>
      )}
      {mode !== 'link' && (
        <>
          <button
            type="button"
            onClick={() => setMode(mode === 'login' ? 'signup' : 'login')}
            className="mt-3 text-sm underline underline-offset-2"
          >
            {text.other}
          </button>
          <GoogleButton
            onCredential={(credential) => {
              setGoogle(credential)
              void attempt(signInWithGoogle(credential))
            }}
          >
            <p className="mt-4 border-t border-rule pb-3 pt-4 text-sm text-ink-soft">
              Google only signs you in. We store your Google account id and email. A lost Google
              account cannot be recovered.
            </p>
          </GoogleButton>
        </>
      )}
    </Dialog>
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
  const [open, setOpen] = useState(false)

  async function remove() {
    if (!hasPassword()) return setOpen(true)
    const password = window.prompt(
      'Delete your account, documents and chats? Type your password to confirm.',
    )
    if (!password) return
    try {
      await deleteAccount({ password })
      onDone()
    } catch (err) {
      window.alert((err as Error).message)
    }
  }
  return (
    <>
      <button
        type="button"
        onClick={() => void remove()}
        className="whitespace-nowrap rounded-md px-2 py-2 text-sm text-ink-soft hover:bg-mist hover:text-danger"
      >
        Delete account
      </button>
      {open && <DeleteWithGoogle onClose={() => setOpen(false)} onDone={onDone} />}
    </>
  )
}

/** An account without a password is deleted with a new answer from the same Google account. */
function DeleteWithGoogle({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function remove(credential: string) {
    setBusy(true)
    setError(null)
    try {
      await deleteAccount({ credential })
      onDone()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog title="Delete your account" onClose={onClose}>
      <p className="mb-4 mt-2 text-sm text-ink-soft">
        Choose the Google account you sign in with. Your account, documents and chats are deleted at
        once.
      </p>
      <GoogleButton
        onCredential={(credential) => void remove(credential)}
        fallback={
          <p className="text-sm">Google sign-in did not load. Check your connection and reopen.</p>
        }
      />
      {busy && (
        <p role="status" className="mt-3 text-sm text-ink-soft">
          Deleting your account
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
    </Dialog>
  )
}
