import { dayLabel, formatBytes, groupByDay, percent } from './format'

const now = new Date('2026-12-23T15:00:00')

test('dayLabel names today and yesterday, otherwise a short date', () => {
  expect(dayLabel('2026-12-23T09:00:00', now)).toBe('Today')
  expect(dayLabel('2026-12-22T23:00:00', now)).toBe('Yesterday')
  expect(dayLabel('2026-11-02T10:00:00', now)).toBe('2 Nov 2026')
})

test('groupByDay keeps order and groups consecutive days', () => {
  const groups = groupByDay(
    [
      { id: 'a', created_at: '2026-12-23T10:00:00' },
      { id: 'b', created_at: '2026-12-23T08:00:00' },
      { id: 'c', created_at: '2026-12-20T08:00:00' },
    ],
    now,
  )
  expect(groups.map((g) => [g.label, g.items.map((i) => i.id)])).toEqual([
    ['Today', ['a', 'b']],
    ['20 Dec 2026', ['c']],
  ])
})

test('formatBytes and percent', () => {
  expect(formatBytes(3_400_000_000)).toBe('3.4 GB')
  expect(formatBytes(512_000)).toBe('512 KB')
  expect(percent(0.8571)).toBe('85.7%')
  expect(percent(1)).toBe('100%')
})
