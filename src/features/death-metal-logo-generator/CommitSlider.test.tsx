// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CommitSlider } from './CommitSlider'

let host: HTMLDivElement
let root: Root
let value: number
const onCommit = vi.fn((next: number) => { value = next })

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
  value = 0.5
  onCommit.mockClear()
})

afterEach(() => {
  act(() => root.unmount())
  host.remove()
})

const render = () => act(() => root.render(<CommitSlider label="Brutality" value={value} onCommit={onCommit} disabled={false} />))
const slider = () => host.querySelector<HTMLInputElement>('input[type=range]')!
const shown = () => host.querySelector('output')!.textContent

// Set the value the way the browser does while the thumb moves, then fire the event.
function move(to: number) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => {
    setter.call(slider(), String(to))
    slider().dispatchEvent(new Event('input', { bubbles: true }))
  })
}
const release = () => act(() => { slider().dispatchEvent(new Event('change', { bubbles: true })) })

it('shows the value while moving and commits once on release', () => {
  render()
  move(0.6)
  move(0.7)
  move(0.8)
  expect(shown()).toBe('0.80')
  expect(onCommit).not.toHaveBeenCalled()
  release()
  expect(onCommit).toHaveBeenCalledTimes(1)
  expect(onCommit).toHaveBeenCalledWith(0.8)
  render()
  expect(shown()).toBe('0.80')
})

it('commits each keyboard step (the browser fires change for each key)', () => {
  render()
  move(0.51)
  release()
  render()
  move(0.52)
  release()
  expect(onCommit.mock.calls).toEqual([[0.51], [0.52]])
})

it('does not commit when the value ends where it started', () => {
  render()
  move(0.7)
  move(0.5)
  release()
  expect(onCommit).not.toHaveBeenCalled()
})

it('keeps a moved value if the drag ends without a change event', () => {
  render()
  move(0.9)
  act(() => slider().dispatchEvent(new FocusEvent('focusout', { bubbles: true })))
  expect(onCommit).toHaveBeenCalledWith(0.9)
})
