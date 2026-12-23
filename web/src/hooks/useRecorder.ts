import { useCallback, useEffect, useRef, useState } from 'react'

const MIME = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']

export interface Recorder {
  supported: boolean
  recording: boolean
  seconds: number
  error: string | null
  start: () => Promise<void>
  stop: () => Promise<Blob | null>
}

/** Records microphone audio with the browser's MediaRecorder API. */
export function useRecorder(): Recorder {
  const supported = typeof window !== 'undefined' && 'MediaRecorder' in window
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const [recording, setRecording] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!recording) return
    const started = Date.now()
    const timer = window.setInterval(
      () => setSeconds(Math.floor((Date.now() - started) / 1000)),
      250,
    )
    return () => window.clearInterval(timer)
  }, [recording])

  useEffect(() => () => recorderRef.current?.stream.getTracks().forEach((t) => t.stop()), [])

  const start = useCallback(async () => {
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = MIME.find((m) => MediaRecorder.isTypeSupported(m))
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      chunksRef.current = []
      recorder.ondataavailable = (e) => e.data.size && chunksRef.current.push(e.data)
      recorder.start()
      recorderRef.current = recorder
      setSeconds(0)
      setRecording(true)
    } catch {
      setError('Microphone access was blocked. Allow it in the browser to record a question.')
    }
  }, [])

  const stop = useCallback(
    () =>
      new Promise<Blob | null>((resolve) => {
        const recorder = recorderRef.current
        if (!recorder) return resolve(null)
        recorder.onstop = () => {
          recorder.stream.getTracks().forEach((t) => t.stop())
          recorderRef.current = null
          setRecording(false)
          resolve(new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' }))
        }
        recorder.stop()
      }),
    [],
  )

  return { supported, recording, seconds, error, start, stop }
}
