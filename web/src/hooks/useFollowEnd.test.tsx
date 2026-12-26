import { act, fireEvent, render } from '@testing-library/react'
import { useFollowEnd } from './useFollowEnd'

const HEIGHT = 300
let contentHeight = 0
let resized = () => {}

vi.stubGlobal(
  'ResizeObserver',
  class {
    constructor(callback: () => void) {
      resized = callback
    }
    observe() {}
    disconnect() {}
  },
)

const rect = (top: number, bottom: number) => ({ top, bottom }) as DOMRect

/** jsdom has no layout: the content is `contentHeight` px long, in a region 300 px high, and the
 * question starts at 700 px. */
function setup() {
  let follow!: ReturnType<typeof useFollowEnd>
  function Harness() {
    follow = useFollowEnd()
    const { regionRef, contentRef, endRef, onScroll } = follow
    return (
      <div ref={regionRef} onScroll={onScroll} data-testid="region">
        <div ref={contentRef}>
          <p />
          <div ref={endRef} data-testid="end" />
        </div>
      </div>
    )
  }
  const { getByTestId, container } = render(<Harness />)
  const region = getByTestId('region')
  const question = container.querySelector('p')!
  let top = 0
  Object.defineProperty(region, 'scrollTop', {
    get: () => top,
    set: (value: number) => {
      top = Math.max(0, Math.min(value, contentHeight - HEIGHT))
    },
  })
  region.getBoundingClientRect = () => rect(0, HEIGHT)
  getByTestId('end').getBoundingClientRect = () => rect(0, contentHeight - top)
  question.getBoundingClientRect = () => rect(700 - top, 730 - top)
  const grow = (px: number) => {
    contentHeight += px
    act(() => resized())
  }
  const scrollTo = (px: number) => {
    region.scrollTop = px
    fireEvent.scroll(region)
  }
  return { region, question, grow, scrollTo, showQuestion: () => follow.showQuestion(question) }
}

beforeEach(() => {
  contentHeight = 0
})

test('new text is followed while the reader is at the end', () => {
  const { region, grow } = setup()
  grow(1000)
  expect(region.scrollTop).toBe(700)
  fireEvent.scroll(region)
  grow(50)
  expect(region.scrollTop).toBe(750)
})

test('scrolling up, even a little, is never undone by new text', () => {
  const { region, grow, scrollTo } = setup()
  grow(1000)
  scrollTo(695)
  grow(50)
  expect(region.scrollTop).toBe(695)
})

test('text that arrives before the scroll event does not stop the following', () => {
  const { region, grow } = setup()
  grow(1000)
  contentHeight += 50 // rendered, not measured yet
  fireEvent.scroll(region)
  grow(0)
  expect(region.scrollTop).toBe(750)
})

test('going back to the end follows again', () => {
  const { region, grow, scrollTo } = setup()
  grow(1000)
  scrollTo(400)
  scrollTo(700)
  grow(50)
  expect(region.scrollTop).toBe(750)
})

test('a new question goes to the top of the view, and long text under it does not push it out', () => {
  const { region, grow, scrollTo, showQuestion } = setup()
  grow(1500)
  scrollTo(100)
  act(showQuestion)
  expect(region.scrollTop).toBe(684)
  grow(200)
  expect(region.scrollTop).toBe(684)
})
