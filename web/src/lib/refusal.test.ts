import { isRefusal } from './refusal'

test('matches the fixed reply regardless of case, punctuation and apostrophe style', () => {
  expect(isRefusal("I couldn't find this in your documents.")).toBe(true)
  expect(isRefusal('i couldn\u2019t find this in your documents')).toBe(true)
  expect(isRefusal("I couldn't find this in your documents. They cover leave only.")).toBe(true)
  expect(isRefusal('The notice period is 30 days [1].')).toBe(false)
})

test('the sentence later in an answer counts only without citations, as on the server', () => {
  const later = "Based on the provided passages, I couldn't find this in your documents."
  expect(isRefusal(later)).toBe(true)
  expect(isRefusal(`Leave is 20 days [1]. For the rest: ${later}`)).toBe(false)
})
