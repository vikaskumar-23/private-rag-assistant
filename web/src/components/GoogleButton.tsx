import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from 'react'
import { googleClientId } from '../api/session'

const SCRIPT = 'https://accounts.google.com/gsi/client'
const MAX_WIDTH = 400 // the widest button Google draws

interface GoogleId {
  initialize: (config: { client_id: string; callback: (r: { credential: string }) => void }) => void
  renderButton: (slot: HTMLElement, options: Record<string, string | number | (() => void)>) => void
}
declare global {
  interface Window {
    google?: { accounts: { id: GoogleId } }
  }
}

function loadGoogle(): Promise<GoogleId> {
  return new Promise((resolve, reject) => {
    if (window.google?.accounts?.id) return resolve(window.google.accounts.id)
    let tag = document.querySelector<HTMLScriptElement>(`script[src="${SCRIPT}"]`)
    const isNew = !tag
    tag ??= document.createElement('script')
    tag.addEventListener('load', () => {
      if (window.google?.accounts?.id) resolve(window.google.accounts.id)
      else reject(new Error('Google did not load'))
    })
    tag.addEventListener('error', () => {
      tag.remove() // so that opening the dialog again tries again
      reject(new Error('Google did not load'))
    })
    if (isNew) {
      tag.src = SCRIPT
      tag.async = true
      document.head.append(tag)
    }
  })
}

// Google wants initialize() once per page, while the button comes and goes with its dialog.
let initialized: GoogleId | null = null
let receive: ((credential: string) => void) | null = null

/** Google's own button, drawn by Google's script, which is loaded only where this is shown.
 * `children` introduce the button and appear together with it; without Google, `fallback` does. */
export function GoogleButton({
  onCredential,
  children,
  fallback = null,
}: {
  onCredential: (credential: string) => void
  children?: ReactNode
  fallback?: ReactNode
}) {
  const slot = useRef<HTMLDivElement>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'off'>('loading')
  const [popupHint, setPopupHint] = useState(false)
  const answered = useEffectEvent((credential: string) => {
    setPopupHint(false)
    onCredential(credential)
  })

  useEffect(() => {
    let stopped = false
    let observer: ResizeObserver | undefined
    let popupTimer: number | undefined
    const answer = (credential: string) => {
      window.clearTimeout(popupTimer)
      answered(credential)
    }

    function clicked() {
      setPopupHint(false)
      window.clearTimeout(popupTimer)
      // An opened pop-up takes the focus; a blocked one leaves it on this page.
      popupTimer = window.setTimeout(() => setPopupHint(document.hasFocus()), 4000)
    }

    async function start() {
      const clientId = await googleClientId()
      if (!clientId) throw new Error('Google sign-in is off')
      const google = await loadGoogle()
      if (stopped || !slot.current) return
      if (initialized !== google) {
        google.initialize({ client_id: clientId, callback: (r) => receive?.(r.credential) })
        initialized = google
      }
      receive = answer
      const box = slot.current
      let drawn = 0
      observer = new ResizeObserver(() => {
        const width = Math.min(MAX_WIDTH, box.clientWidth)
        if (!width || width === drawn) return
        drawn = width
        box.replaceChildren()
        google.renderButton(box, {
          theme: document.documentElement.dataset.theme === 'dark' ? 'filled_black' : 'outline',
          size: 'large',
          text: 'continue_with',
          width,
          click_listener: clicked,
        })
      })
      observer.observe(box)
      setState('ready')
    }

    start().catch(() => !stopped && setState('off'))
    return () => {
      stopped = true
      observer?.disconnect()
      window.clearTimeout(popupTimer)
      if (receive === answer) receive = null
    }
  }, [])

  if (state === 'off') return fallback
  return (
    <>
      {state === 'ready' && children}
      {/* Google draws in a light frame; without scheme-light it is a white box in the dark theme. */}
      <div ref={slot} className="google-button flex justify-center scheme-light" />
      {popupHint && (
        <p role="status" className="mt-2 text-sm">
          Nothing opened? Allow pop-ups for this site, then try again.
        </p>
      )}
    </>
  )
}
