import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ChatBar } from './ChatBar'

function setup(overrides: Partial<Parameters<typeof ChatBar>[0]> = {}) {
  const props = {
    streaming: false,
    onSend: vi.fn(),
    onStop: vi.fn(),
    onAddPdfs: vi.fn(async () => {}),
    transcribe: vi.fn(async () => 'what is the notice period'),
    ...overrides,
  }
  render(<ChatBar {...props} />)
  return { props, box: screen.getByRole('textbox', { name: /ask about your documents/i }) }
}

test('Enter sends the trimmed question and clears the box', async () => {
  const { props, box } = setup()
  await userEvent.type(box, '  How long is notice?  {Enter}')
  expect(props.onSend).toHaveBeenCalledWith({ content: 'How long is notice?', kind: 'text' })
  expect(box).toHaveValue('')
})

test('Shift+Enter adds a new line instead of sending', async () => {
  const { props, box } = setup()
  await userEvent.type(box, 'line one{Shift>}{Enter}{/Shift}line two')
  expect(props.onSend).not.toHaveBeenCalled()
  expect(box).toHaveValue('line one\nline two')
})

test('a blank question is never sent', async () => {
  const { props, box } = setup()
  await userEvent.type(box, '   {Enter}')
  expect(props.onSend).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
})

test('while an answer streams the send button becomes stop', async () => {
  const { props } = setup({ streaming: true })
  await userEvent.click(screen.getByRole('button', { name: 'Stop answer' }))
  expect(props.onStop).toHaveBeenCalled()
})

// If React reused the element, the click on Stop would turn it into the submit button before the
// browser acts on the click, and the question would be sent again.
test('stop and send are separate buttons', () => {
  const props = {
    onSend: vi.fn(),
    onStop: vi.fn(),
    onAddPdfs: vi.fn(),
    transcribe: vi.fn(),
  }
  const { rerender } = render(<ChatBar {...props} streaming />)
  const stop = screen.getByRole('button', { name: 'Stop answer' })
  rerender(<ChatBar {...props} streaming={false} />)
  expect(stop).not.toBeInTheDocument()
})

test('an uploaded audio file is transcribed into the box as a voice question', async () => {
  const { props, box } = setup()
  const input = screen.getByLabelText('Attach a file')
  await userEvent.upload(input, new File(['RIFF'], 'note.wav', { type: 'audio/wav' }))
  expect(await screen.findByDisplayValue('what is the notice period')).toBe(box)
  await userEvent.type(box, '{Enter}')
  expect(props.onSend).toHaveBeenCalledWith({ content: 'what is the notice period', kind: 'voice' })
})

test('PDFs are handed to the document upload', async () => {
  const { props } = setup()
  const pdf = new File(['%PDF-1.7'], 'policy.pdf', { type: 'application/pdf' })
  await userEvent.upload(screen.getByLabelText('Attach a file'), pdf)
  expect(props.onAddPdfs).toHaveBeenCalledWith([pdf])
})

test('when disabled the reason is shown and nothing can be typed', () => {
  setup({ disabledReason: 'This is a recorded demo.' })
  expect(screen.getByText('This is a recorded demo.')).toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: /ask about your documents/i })).toBeDisabled()
})

test('if sending fails the question is put back in the box', async () => {
  const { box } = setup({ onSend: vi.fn(async () => Promise.reject(new Error('API down'))) })
  await userEvent.type(box, 'Keep me{Enter}')
  expect(await screen.findByDisplayValue('Keep me')).toBe(box)
})
