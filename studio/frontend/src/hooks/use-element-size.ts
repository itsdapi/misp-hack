import { useCallback, useEffect, useRef, useState } from "react"

export function useElementSize<T extends HTMLElement>() {
  const [size, setSize] = useState({ width: 0, height: 0 })
  const observerRef = useRef<ResizeObserver | null>(null)

  const ref = useCallback((node: T | null) => {
    observerRef.current?.disconnect()
    observerRef.current = null
    if (!node) return

    const update = () => {
      const rect = node.getBoundingClientRect()
      setSize((previous) => {
        if (
          Math.abs(previous.width - rect.width) < 0.5 &&
          Math.abs(previous.height - rect.height) < 0.5
        ) {
          return previous
        }
        return { width: rect.width, height: rect.height }
      })
    }

    update()
    observerRef.current = new ResizeObserver(update)
    observerRef.current.observe(node)
  }, [])

  useEffect(() => {
    return () => observerRef.current?.disconnect()
  }, [])

  return [ref, size] as const
}
