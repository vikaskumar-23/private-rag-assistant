import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type ChatMode, type Citation, type Message } from '../api'

export interface Outgoing {
  content: string
  kind: 'text' | 'voice'
  image?: File
  model?: string
}

export interface Draft {
  question: Outgoing
  imageUrl: string | null
  answer: string
  done: boolean
  citations: Citation[]
  refused: boolean
  mode: ChatMode | null
}

/** Message history for one chat plus the answer that is currently streaming in.
 * Use it in a component keyed by session id: state is not reset when the id changes. */
export function useConversation(sessionId: string | undefined, onSettled: () => void) {
  const [messages, setMessages] = useState<Message[]>([])
  const [loading, setLoading] = useState(Boolean(sessionId))
  const [loadError, setLoadError] = useState<string | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [sendError, setSendError] = useState<string | null>(null)
  const stopRef = useRef<(() => void) | null>(null)

  const load = useCallback(async () => {
    if (!sessionId) return
    try {
      setMessages(await api.listMessages(sessionId))
      setLoadError(null)
    } catch (e) {
      setLoadError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [sessionId])

  // The page is keyed by session id, so this runs once per chat.
  useEffect(() => {
    let cancelled = false
    if (sessionId) {
      api
        .listMessages(sessionId)
        .then(
          (list) => !cancelled && setMessages(list),
          (e: Error) => !cancelled && setLoadError(e.message),
        )
        .finally(() => !cancelled && setLoading(false))
    }
    return () => {
      cancelled = true
      stopRef.current?.()
    }
  }, [sessionId])

  const send = useCallback(
    async (target: string, outgoing: Outgoing) => {
      const controller = new AbortController()
      // The server is told first: behind a proxy it may not notice that the connection was closed.
      const stopThis = () =>
        void api
          .stopAnswer(target)
          .catch(() => {})
          .finally(() => controller.abort())
      stopRef.current = stopThis
      const imageUrl = outgoing.image ? URL.createObjectURL(outgoing.image) : null
      let notSent = true // until the server's first event
      let settled = false
      // Shows the stored messages instead of the draft. A newer question's draft is left alone.
      const settle = async () => {
        settled = true
        if (stopRef.current === stopThis) stopRef.current = null
        await load()
        // The server stored nothing of a refused question: keep it on the page with the reason.
        setDraft((d) => {
          if (d?.question !== outgoing) return d
          return notSent && !controller.signal.aborted ? { ...d, imageUrl: null, done: true } : null
        })
        if (imageUrl) URL.revokeObjectURL(imageUrl)
        onSettled()
      }
      setSendError(null)
      setDraft({
        question: outgoing,
        imageUrl,
        answer: '',
        done: false,
        citations: [],
        refused: false,
        mode: null,
      })
      try {
        for await (const event of api.sendMessage(
          { sessionId: target, ...outgoing },
          controller.signal,
        )) {
          notSent = false
          if (event.event === 'token') {
            setDraft((d) => d && { ...d, answer: d.answer + event.data.t })
          } else if (event.event === 'done') {
            const { citations, refused, mode } = event.data
            setDraft((d) => d && { ...d, done: true, citations, refused, mode })
            // Not at the end of the stream: the hosted copy keeps it open while it saves.
            await settle()
          } else if (event.event === 'error') {
            setSendError(event.data.detail)
          }
        }
      } catch (e) {
        if (!controller.signal.aborted && !settled) setSendError((e as Error).message)
      } finally {
        if (!settled) await settle()
      }
    },
    [load, onSettled],
  )

  const stop = useCallback(() => stopRef.current?.(), [])

  return { messages, loading, loadError, draft, sendError, send, stop }
}
