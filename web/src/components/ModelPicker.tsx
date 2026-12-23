import type { ModelInfo } from '../api'

interface Props {
  /** null while the list is loading */
  models: ModelInfo[] | null
  value: string
  onChange: (name: string) => void
  disabled?: boolean
}

export function ModelPicker({ models, value, onChange, disabled }: Props) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="text-ink-soft">Model</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled || !models?.length}
        className="max-w-64 rounded-md border border-rule bg-paper py-1.5 pl-2 pr-7 font-semibold disabled:text-ink-soft"
      >
        {models === null && <option value="">Loading models…</option>}
        {models?.length === 0 && <option value="">No models installed</option>}
        {models?.map((m) => (
          <option key={m.name} value={m.name}>
            {m.name}
            {m.parameter_size ? ` (${m.parameter_size})` : ''}
          </option>
        ))}
      </select>
    </label>
  )
}
