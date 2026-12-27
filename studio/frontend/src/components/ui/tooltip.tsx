import * as React from "react"
import { createPortal } from "react-dom"
import { Tooltip as TooltipPrimitive } from "radix-ui"

import { cn } from "@/lib/utils"

const tooltipContentClassName =
  "z-50 w-fit max-w-64 rounded-md border border-border bg-popover px-2.5 py-1.5 text-[11px] leading-relaxed whitespace-pre-line text-popover-foreground shadow-lg wrap-anywhere animate-in fade-in-0 zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[side=bottom]:slide-in-from-top-1 data-[side=left]:slide-in-from-right-1 data-[side=right]:slide-in-from-left-1 data-[side=top]:slide-in-from-bottom-1"

type TooltipSide = "top" | "right" | "bottom" | "left"
type TooltipAlign = "start" | "center" | "end"

interface ActiveHint {
  content: string
  rect: DOMRect
  side?: TooltipSide
  align?: TooltipAlign
  sideOffset?: number
}

function isTooltipSide(value: string | null): value is TooltipSide {
  return value === "top" || value === "right" || value === "bottom" || value === "left"
}

function isTooltipAlign(value: string | null): value is TooltipAlign {
  return value === "start" || value === "center" || value === "end"
}

function HintBubble({ hint }: { hint: ActiveHint }) {
  const ref = React.useRef<HTMLDivElement>(null)

  React.useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const rect = hint.rect
    const gap = hint.sideOffset ?? 6
    const viewportW = window.innerWidth
    const viewportH = window.innerHeight
    const { width, height } = el.getBoundingClientRect()
    const preferred = hint.side ?? "top"
    let side = preferred
    if (preferred === "top" && rect.top - gap - height < 8 && rect.bottom + gap + height <= viewportH - 8) {
      side = "bottom"
    } else if (preferred === "bottom" && rect.bottom + gap + height > viewportH - 8 && rect.top - gap - height >= 8) {
      side = "top"
    } else if (preferred === "left" && rect.left - gap - width < 8 && rect.right + gap + width <= viewportW - 8) {
      side = "right"
    } else if (preferred === "right" && rect.right + gap + width > viewportW - 8 && rect.left - gap - width >= 8) {
      side = "left"
    }
    const align = hint.align ?? "center"
    let x = 0
    let y = 0
    if (side === "top" || side === "bottom") {
      y = side === "top" ? rect.top - gap - height : rect.bottom + gap
      x =
        align === "start"
          ? rect.left
          : align === "end"
            ? rect.right - width
            : rect.left + rect.width / 2 - width / 2
    } else {
      x = side === "left" ? rect.left - gap - width : rect.right + gap
      y =
        align === "start"
          ? rect.top
          : align === "end"
            ? rect.bottom - height
            : rect.top + rect.height / 2 - height / 2
    }
    x = Math.min(Math.max(8, x), Math.max(8, viewportW - width - 8))
    y = Math.min(Math.max(8, y), Math.max(8, viewportH - height - 8))
    el.dataset.side = side
    el.style.left = `${Math.round(x)}px`
    el.style.top = `${Math.round(y)}px`
    el.style.visibility = "visible"
  }, [hint])

  return createPortal(
    <div
      ref={ref}
      data-slot="tooltip-content"
      data-side={hint.side ?? "top"}
      role="tooltip"
      className={cn(tooltipContentClassName, "pointer-events-none fixed")}
      style={{ visibility: "hidden" }}
    >
      {hint.content}
    </div>,
    document.body
  )
}

function HintLayer({ delayDuration }: { delayDuration: number }) {
  const [hint, setHint] = React.useState<ActiveHint | null>(null)

  React.useEffect(() => {
    let timer: number | null = null
    let pendingTrigger: HTMLElement | null = null
    let activeTrigger: HTMLElement | null = null
    let pointerDown = false

    const findTrigger = (target: EventTarget | null) =>
      target instanceof Element ? target.closest<HTMLElement>("[data-tooltip-content]") : null

    const clearPending = () => {
      if (timer !== null) {
        window.clearTimeout(timer)
        timer = null
      }
      pendingTrigger = null
    }

    const hide = () => {
      clearPending()
      activeTrigger = null
      setHint(null)
    }

    const reveal = (trigger: HTMLElement) => {
      const content = trigger.getAttribute("data-tooltip-content")
      if (!content) return
      const sideAttr = trigger.getAttribute("data-tooltip-side")
      const alignAttr = trigger.getAttribute("data-tooltip-align")
      const offsetAttr = trigger.getAttribute("data-tooltip-offset")
      const offset = offsetAttr === null ? undefined : Number(offsetAttr)
      activeTrigger = trigger
      setHint({
        content,
        rect: trigger.getBoundingClientRect(),
        side: isTooltipSide(sideAttr) ? sideAttr : undefined,
        align: isTooltipAlign(alignAttr) ? alignAttr : undefined,
        sideOffset: offset !== undefined && Number.isFinite(offset) ? offset : undefined,
      })
    }

    const show = (trigger: HTMLElement, delayed: boolean) => {
      if (activeTrigger === trigger && pendingTrigger === null) return
      clearPending()
      if (!delayed || delayDuration <= 0) {
        reveal(trigger)
        return
      }
      pendingTrigger = trigger
      timer = window.setTimeout(() => {
        timer = null
        pendingTrigger = null
        reveal(trigger)
      }, delayDuration)
    }

    const hideFor = (trigger: HTMLElement) => {
      if (activeTrigger === trigger || pendingTrigger === trigger) hide()
    }

    const onPointerOver = (event: PointerEvent) => {
      if (event.pointerType === "touch") return
      const trigger = findTrigger(event.target)
      if (!trigger) return
      const related = event.relatedTarget
      if (related instanceof Node && trigger.contains(related)) return
      show(trigger, true)
    }

    const onPointerOut = (event: PointerEvent) => {
      const trigger = findTrigger(event.target)
      if (!trigger) return
      const related = event.relatedTarget
      if (related instanceof Node && trigger.contains(related)) return
      hideFor(trigger)
    }

    const onPointerDown = () => {
      pointerDown = true
      hide()
    }

    const onPointerUp = () => {
      pointerDown = false
    }

    const onPointerCancel = () => {
      pointerDown = false
    }

    const onFocusIn = (event: FocusEvent) => {
      if (pointerDown) return
      const trigger = findTrigger(event.target)
      if (trigger) show(trigger, false)
    }

    const onFocusOut = (event: FocusEvent) => {
      const trigger = findTrigger(event.target)
      if (trigger) hideFor(trigger)
    }

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") hide()
    }

    document.addEventListener("pointerover", onPointerOver)
    document.addEventListener("pointerout", onPointerOut)
    document.addEventListener("pointerdown", onPointerDown)
    document.addEventListener("pointerup", onPointerUp)
    document.addEventListener("pointercancel", onPointerCancel)
    document.addEventListener("focusin", onFocusIn)
    document.addEventListener("focusout", onFocusOut)
    document.addEventListener("keydown", onKeyDown)
    document.addEventListener("scroll", hide, true)
    window.addEventListener("resize", hide)

    return () => {
      clearPending()
      document.removeEventListener("pointerover", onPointerOver)
      document.removeEventListener("pointerout", onPointerOut)
      document.removeEventListener("pointerdown", onPointerDown)
      document.removeEventListener("pointerup", onPointerUp)
      document.removeEventListener("pointercancel", onPointerCancel)
      document.removeEventListener("focusin", onFocusIn)
      document.removeEventListener("focusout", onFocusOut)
      document.removeEventListener("keydown", onKeyDown)
      document.removeEventListener("scroll", hide, true)
      window.removeEventListener("resize", hide)
    }
  }, [delayDuration])

  return hint ? <HintBubble hint={hint} /> : null
}

function TooltipProvider({
  delayDuration = 350,
  children,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Provider>) {
  return (
    <TooltipPrimitive.Provider
      data-slot="tooltip-provider"
      delayDuration={delayDuration}
      {...props}
    >
      {children}
      <HintLayer delayDuration={delayDuration} />
    </TooltipPrimitive.Provider>
  )
}

function Tooltip({ ...props }: React.ComponentProps<typeof TooltipPrimitive.Root>) {
  return <TooltipPrimitive.Root data-slot="tooltip" {...props} />
}

function TooltipTrigger({ ...props }: React.ComponentProps<typeof TooltipPrimitive.Trigger>) {
  return <TooltipPrimitive.Trigger data-slot="tooltip-trigger" {...props} />
}

function TooltipContent({
  className,
  sideOffset = 6,
  children,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Content>) {
  return (
    <TooltipPrimitive.Portal>
      <TooltipPrimitive.Content
        data-slot="tooltip-content"
        sideOffset={sideOffset}
        className={cn(tooltipContentClassName, className)}
        {...props}
      >
        {children}
      </TooltipPrimitive.Content>
    </TooltipPrimitive.Portal>
  )
}

interface TooltipHintProps {
  content: string | number | null | undefined | false
  children: React.ReactElement<{ disabled?: boolean; loading?: boolean }>
  side?: TooltipSide
  align?: TooltipAlign
  sideOffset?: number
  wrapperClassName?: string
  disabled?: boolean
}

/**
 * Lightweight hover hint for static/dense controls. It uses one delegated
 * tooltip layer instead of mounting a Radix tooltip root per control, which
 * keeps rapid re-renders (EQ dragging, signal-flow updates) cheap.
 * Disabled/loading triggers are wrapped so hover hints still work when the
 * control cannot receive pointer events itself.
 */
function TooltipHint({
  content,
  children,
  side,
  align,
  sideOffset,
  wrapperClassName,
  disabled,
}: TooltipHintProps) {
  const text = typeof content === "number" ? String(content) : content
  if (text === null || text === undefined || text === "" || text === false) {
    return children
  }
  const attrs: Record<string, string> = {
    "data-tooltip-content": text,
  }
  if (side) attrs["data-tooltip-side"] = side
  if (align) attrs["data-tooltip-align"] = align
  if (sideOffset !== undefined) attrs["data-tooltip-offset"] = String(sideOffset)
  const needsWrapper = disabled ?? Boolean(children.props.disabled || children.props.loading)
  if (needsWrapper) {
    return (
      <span {...attrs} className={cn("inline-flex shrink-0", wrapperClassName)}>
        {children}
      </span>
    )
  }
  return React.cloneElement(children as React.ReactElement<Record<string, unknown>>, attrs)
}

export { Tooltip, TooltipTrigger, TooltipContent, TooltipProvider, TooltipHint }
