import { useCallback, useEffect, useRef } from 'react'

/** Keeps the end of a conversation in view while it grows, but only while the reader is there:
 * after scrolling up, nothing moves until they return to the end. Moves only its own region,
 * never the page around it. */
export function useFollowEnd() {
  const regionRef = useRef<HTMLDivElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const following = useRef(true)
  const lastTop = useRef(0)

  /** How far the end lies below the visible part. */
  const hidden = useCallback(() => {
    if (!regionRef.current || !endRef.current) return 0
    const end = endRef.current.getBoundingClientRect().bottom
    return end - regionRef.current.getBoundingClientRect().bottom
  }, [])

  const moveBy = useCallback((px: number) => {
    if (!regionRef.current) return
    regionRef.current.scrollTop += px
    lastTop.current = regionRef.current.scrollTop
  }, [])

  // Runs when text arrives and when the region itself shrinks (a phone's keyboard opens).
  useEffect(() => {
    const observer = new ResizeObserver(() => {
      if (following.current && hidden() > 0) moveBy(hidden())
    })
    if (regionRef.current) observer.observe(regionRef.current)
    if (contentRef.current) observer.observe(contentRef.current)
    return () => observer.disconnect()
  }, [hidden, moveBy])

  const onScroll = useCallback(() => {
    const top = regionRef.current?.scrollTop ?? 0
    const up = top < lastTop.current
    lastTop.current = top
    if (hidden() <= 1) following.current = true
    // Only a move up is the reader's: text that has just arrived also leaves the end hidden.
    else if (up) following.current = false
  }, [hidden])

  /** Puts a new question at the top of the view, or as near as the text under it allows. */
  const showQuestion = useCallback(
    (question: HTMLElement) => {
      const region = regionRef.current
      if (!region) return
      moveBy(question.getBoundingClientRect().top - region.getBoundingClientRect().top - 16)
      following.current = hidden() <= 1
    },
    [hidden, moveBy],
  )

  return { regionRef, contentRef, endRef, onScroll, showQuestion }
}
