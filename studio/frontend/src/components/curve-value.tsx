import { useRef, useState } from "react"
import { useI18n } from "@/i18n"
import { pointFields } from "@/lib/dynamics"
import { clamp } from "@/lib/utils"

type Props = {
  scale?: readonly number[]
  label: string
  value: number
  initial: number
  min: number
  max: number
  disabled: boolean
  onSelect: () => void
  onChange: (value: number, live?: boolean) => void
  onCommit: () => void
  onCancel: () => void
  dataField?: string
}

export function CurveValue({ scale, label, value, initial, min, max, disabled, onSelect, onChange, onCommit, onCancel, dataField }: Props) {
  const { t } = useI18n()
  const [draft, setDraft] = useState<string | null>(null)
  const drag = useRef<{ y: number; start: number; moved: boolean } | null>(null)
  // Use one scale across rows, even when neighboring points constrain the input.
  const [floor, ceiling, step] = scale ?? pointFields.in
  const fill = 100 * (value - floor) / (ceiling - floor)
  const snap = (v: number) => Number(clamp(v, min, max).toFixed(2))
  const cancel = () => {
    if (drag.current?.moved) onCancel()
    drag.current = null
    setDraft(null)
  }
  return <input
    type="text" inputMode="decimal" autoComplete="off" spellCheck={false}
    data-mod-field={dataField}
    aria-label={label} title={t("dyn.valueHint")} disabled={disabled}
    value={draft ?? value.toFixed(2)}
    className="h-5 w-[66px] touch-none cursor-ns-resize border border-black bg-[#1b2022] text-center font-mono text-[11px] font-semibold tabular-nums text-white caret-transparent outline-none hover:border-[#639da7] focus:border-[#8cd3dd] disabled:cursor-default disabled:opacity-70"
    style={{ backgroundImage: `linear-gradient(to right, #216a78 ${fill}%, transparent ${fill}%)` }}
    onFocus={e => { onSelect(); e.currentTarget.select() }}
    onPointerDown={e => {
      if (!e.isPrimary || e.button !== 0) return
      e.preventDefault()
      e.currentTarget.focus({ preventScroll: true })
      onSelect()
      setDraft(null)
      drag.current = { y: e.clientY, start: value, moved: false }
      e.currentTarget.setPointerCapture(e.pointerId)
    }}
    onPointerMove={e => {
      const d = drag.current
      if (!d || !e.currentTarget.hasPointerCapture(e.pointerId)) return
      const dy = d.y - e.clientY
      if (!d.moved && Math.abs(dy) < 3) return
      if (!d.moved) e.currentTarget.setSelectionRange(0, 0)
      d.moved = true
      const next = snap(d.start + dy * (e.altKey ? step : .5))
      if (next !== value) onChange(next, true)
    }}
    onPointerUp={e => {
      if (!drag.current) return
      if (drag.current.moved) onCommit()
      else e.currentTarget.select()
      drag.current = null
    }}
    onLostPointerCapture={cancel}
    onPointerCancel={cancel}
    onDoubleClick={e => {
      e.preventDefault()
      setDraft(null)
      onChange(initial)
      e.currentTarget.blur()
    }}
    onChange={e => setDraft(e.target.value)}
    onBlur={() => {
      if (draft === null) return
      const v = Number(draft.trim().replace(",", "."))
      if (draft.trim() && Number.isFinite(v)) onChange(snap(v))
      setDraft(null)
    }}
    onKeyDown={e => {
      if (e.key === "Escape") { cancel(); e.currentTarget.select() }
      if (e.key === "Enter") e.currentTarget.blur()
      if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        e.preventDefault()
        setDraft(null)
        onChange(snap(value + (e.key === "ArrowUp" ? 1 : -1) * (e.shiftKey ? 1 : step)))
      }
    }}
  />
}
