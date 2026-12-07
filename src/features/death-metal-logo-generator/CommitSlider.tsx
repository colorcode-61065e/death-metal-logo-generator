import { useEffect, useRef, useState } from 'react'

/**
 * A 0..1 range input that shows the value while it moves and reports it only when the change is
 * committed: the native `change` event, which fires when the pointer (finger or mouse) is released
 * and on each keyboard step (arrow keys, Home / End, Page Up / Down). React's onChange follows the
 * `input` event instead, which fires on every move.
 */
export function CommitSlider({ label, value, onCommit, disabled }: {
  label: string, value: number, onCommit: (value: number) => void, disabled: boolean,
}) {
  const [draft, setDraft] = useState<number | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const latest = useRef({ value, onCommit })
  useEffect(() => { latest.current = { value, onCommit } })

  useEffect(() => {
    const element = input.current
    if (element === null) return
    const commit = () => {
      const next = Number(element.value)
      setDraft(null)
      if (next !== latest.current.value) latest.current.onCommit(next)
    }
    element.addEventListener('change', commit)
    return () => element.removeEventListener('change', commit)
  }, [])

  const shown = draft ?? value
  return <label className="dml-field">
    <span className="dml-label">{label} <output>{shown.toFixed(2)}</output></span>
    <input ref={input} type="range" min={0} max={1} step={0.01} value={shown} disabled={disabled}
      onChange={event => setDraft(Number(event.target.value))}
      // A drag the browser cancels may end without a change event; keep the moved value then.
      onBlur={() => { if (draft !== null && draft !== value) onCommit(draft); setDraft(null) }} />
  </label>
}
