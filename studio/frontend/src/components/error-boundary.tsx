import { Component, type ErrorInfo, type ReactNode } from "react"
import { AlertTriangleIcon, RotateCcwIcon } from "lucide-react"

import { t } from "@/i18n"

interface ErrorBoundaryState {
  error: Error | null
}

/**
 * Last-resort UI boundary: keeps the app shell readable in Chinese if a
 * render error occurs, with a local reload action. No data is sent anywhere.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("[MISP Studio] render error", error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    const message = this.state.error.message || String(this.state.error)
    return (
      <div className="flex h-screen items-center justify-center bg-background p-6 text-foreground">
        <div className="flex w-full max-w-md flex-col gap-3 rounded-xl border border-border bg-card p-5 shadow-2xl">
          <div className="flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-lg border border-warning/40 bg-warning/10 text-warning">
              <AlertTriangleIcon className="size-4" />
            </span>
            <h1 className="text-sm font-semibold tracking-tight">{t("errorBoundary.title")}</h1>
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            {t("errorBoundary.description")}
          </p>
          <pre className="max-h-32 overflow-auto rounded-md border border-border/70 bg-background/60 p-2 font-mono text-[10.5px] whitespace-pre-wrap text-muted-foreground">
            {message}
          </pre>
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground outline-none hover:bg-primary/90 focus-visible:ring-2 focus-visible:ring-ring/60"
            >
              <RotateCcwIcon className="size-3.5" />
              {t("errorBoundary.reload")}
            </button>
          </div>
        </div>
      </div>
    )
  }
}
