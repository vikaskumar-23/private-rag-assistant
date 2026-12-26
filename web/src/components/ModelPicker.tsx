import type { ModelInfo } from '../api'
import { plainModel } from '../lib/format'

interface Props {
  models: ModelInfo[]
  value: string
  onChange: (name: string) => void
}

export function ModelPicker({ models, value, onChange }: Props) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="text-ink-soft">Model</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={!models.length}
        className="max-w-64 rounded-md border border-rule bg-paper py-1.5 pl-2 pr-7 font-semibold disabled:text-ink-soft"
      >
        {models.length === 0 && <option value="">No models installed</option>}
        {models.map((m) => (
          <option key={m.name} value={m.name}>
            {plainModel(m.name)}
          </option>
        ))}
      </select>
    </label>
  )
}
