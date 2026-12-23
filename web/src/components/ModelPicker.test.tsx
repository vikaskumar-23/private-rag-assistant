import { render, screen } from '@testing-library/react'
import { ModelPicker } from './ModelPicker'

const model = {
  name: 'qwen3.5:4b-q4_K_M',
  parameter_size: '4.7B',
  quantization: 'Q4_K_M',
  size_bytes: 1,
  vision: true,
  default: true,
}

test('says it is loading until the list arrives, not that nothing is installed', () => {
  const { rerender } = render(<ModelPicker models={null} value="" onChange={() => {}} />)
  expect(screen.getByRole('combobox', { name: 'Model' })).toHaveDisplayValue('Loading models…')
  rerender(<ModelPicker models={[]} value="" onChange={() => {}} />)
  expect(screen.getByRole('combobox', { name: 'Model' })).toHaveDisplayValue('No models installed')
  rerender(<ModelPicker models={[model]} value={model.name} onChange={() => {}} />)
  expect(screen.getByRole('combobox', { name: 'Model' })).toHaveDisplayValue(
    'qwen3.5:4b-q4_K_M (4.7B)',
  )
})
