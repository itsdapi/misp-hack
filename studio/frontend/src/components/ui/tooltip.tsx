import * as React from "react"
import { Tooltip as TooltipPrimitive } from "radix-ui"

import { cn } from "@/lib/utils"

function TooltipProvider({
  delayDuration = 350,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Provider>) {
  return (
    <TooltipPrimitive.Provider
      data-slot="tooltip-provider"
      delayDuration={delayDuration}
      {...props}
    />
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
        className={cn(
          "z-50 w-fit max-w-64 rounded-md border border-border bg-popover px-2.5 py-1.5 text-[11px] leading-relaxed whitespace-pre-line text-popover-foreground shadow-lg wrap-anywhere animate-in fade-in-0 zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[side=bottom]:slide-in-from-top-1 data-[side=left]:slide-in-from-right-1 data-[side=right]:slide-in-from-left-1 data-[side=top]:slide-in-from-bottom-1",
          className
        )}
        {...props}
      >
        {children}
      </TooltipPrimitive.Content>
    </TooltipPrimitive.Portal>
  )
}

type TooltipContentProps = React.ComponentProps<typeof TooltipPrimitive.Content>

interface TooltipHintProps {
  content: React.ReactNode
  children: React.ReactElement<{ disabled?: boolean; loading?: boolean }>
  side?: TooltipContentProps["side"]
  align?: TooltipContentProps["align"]
  sideOffset?: number
  contentClassName?: string
  wrapperClassName?: string
  disabled?: boolean
}

/**
 * Single-element trigger with the Studio's styled tooltip. Disabled/loading
 * triggers are wrapped so hover hints still work when the control cannot
 * receive pointer events itself.
 */
function TooltipHint({
  content,
  children,
  side,
  align,
  sideOffset,
  contentClassName,
  wrapperClassName,
  disabled,
}: TooltipHintProps) {
  if (content === null || content === undefined || content === "" || content === false) {
    return children
  }
  const needsWrapper = disabled ?? Boolean(children.props.disabled || children.props.loading)
  const trigger = needsWrapper ? (
    <span className={cn("inline-flex shrink-0", wrapperClassName)}>{children}</span>
  ) : (
    children
  )
  return (
    <Tooltip>
      <TooltipTrigger asChild>{trigger}</TooltipTrigger>
      <TooltipContent
        side={side}
        align={align}
        sideOffset={sideOffset}
        className={contentClassName}
      >
        {content}
      </TooltipContent>
    </Tooltip>
  )
}

export { Tooltip, TooltipTrigger, TooltipContent, TooltipProvider, TooltipHint }
