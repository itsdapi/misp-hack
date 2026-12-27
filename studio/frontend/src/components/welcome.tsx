import { useState, type ComponentType } from "react"
import {
  ArrowRightIcon,
  FileJsonIcon,
  FileUpIcon,
  HistoryIcon,
  SparklesIcon,
  UsbIcon,
} from "lucide-react"
import { toast } from "sonner"

import { SnapshotStartDialog } from "@/components/snapshot-start-dialog"
import { useProjectActions } from "@/hooks/use-project-actions"
import { useStudioTasks } from "@/hooks/use-studio-tasks"
import { LoadingIcon } from "@/components/ui/button"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

const CURVE_PATH =
  "M 14 80 C 40 79 54 66 80 64 S 116 78 142 70 S 180 34 204 40 S 238 76 260 62 S 296 34 326 44"
const BASE_PATH =
  "M 14 74 C 52 72 84 68 118 68 S 176 58 210 56 S 270 50 326 48"

function HeroVisual() {
  const verticals = [30, 80, 118, 152, 182, 210, 236, 260, 284, 306]
  const horizontals = [25, 47, 69, 91, 113]
  return (
    <div
      className="relative hidden h-[164px] w-[340px] shrink-0 overflow-hidden border border-border bg-card/70 lg:block"
      aria-hidden="true"
    >
      <div className="flex h-8 items-center justify-between border-b border-border/70 px-3">
        <div className="flex items-center gap-1.5">
          <span className="size-1.5 rounded-full bg-primary" />
          <span className="text-[10px] font-medium tracking-wide text-foreground/85">
            EQ · 44.1 kHz
          </span>
        </div>
        <span className="font-mono text-[9px] text-muted-foreground">±24 dB · LOG</span>
      </div>
      <svg viewBox="0 0 340 128" className="absolute bottom-0 left-0 h-[142px] w-full">
        <defs>
          <linearGradient id="welcome-curve-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--primary)" stopOpacity="0.34" />
            <stop offset="100%" stopColor="var(--primary)" stopOpacity="0.02" />
          </linearGradient>
          <linearGradient id="welcome-curve-stroke" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="var(--chart-2)" />
            <stop offset="100%" stopColor="var(--primary)" />
          </linearGradient>
        </defs>
        {verticals.map((x) => (
          <line key={`v-${x}`} x1={x} y1="0" x2={x} y2="128" stroke="var(--border)" strokeOpacity="0.55" />
        ))}
        {horizontals.map((y) => (
          <line key={`h-${y}`} x1="0" y1={y} x2="340" y2={y} stroke="var(--border)" strokeOpacity="0.5" />
        ))}
        <line x1="0" y1="69" x2="340" y2="69" stroke="var(--muted-foreground)" strokeOpacity="0.45" strokeDasharray="3 4" />
        <path d={`${BASE_PATH} L 326 90 L 14 90 Z`} fill="url(#welcome-curve-fill)" />
        <path d={CURVE_PATH} fill="none" stroke="url(#welcome-curve-stroke)" strokeWidth="2.4" strokeLinecap="round" />
        <path d={BASE_PATH} fill="none" stroke="var(--muted-foreground)" strokeOpacity="0.6" strokeWidth="1.2" strokeDasharray="4 4" />
        {[
          [80, 64],
          [142, 70],
          [204, 40],
          [260, 62],
          [300, 43],
        ].map(([x, y], index) => (
          <g key={index}>
            {index === 2 ? (
              <circle cx={x} cy={y} r="10.5" fill="none" stroke="var(--primary)" strokeOpacity="0.35" />
            ) : null}
            <circle
              cx={x}
              cy={y}
              r={index === 2 ? 6 : 4.2}
              fill={index === 2 ? "var(--primary)" : "var(--background)"}
              stroke="var(--primary)"
              strokeWidth={index === 2 ? 0 : 1.8}
            />
            {index === 2 ? (
              <text x={x} y={y + 3} textAnchor="middle" fontSize="8" fontWeight="800" fill="var(--primary-foreground)">
                3
              </text>
            ) : null}
          </g>
        ))}
        <text x="14" y="122" fontSize="8.5" fill="var(--muted-foreground)">20</text>
        <text x="142" y="122" fontSize="8.5" textAnchor="middle" fill="var(--muted-foreground)">1k</text>
        <text x="326" y="122" fontSize="8.5" textAnchor="end" fill="var(--muted-foreground)">20k Hz</text>
      </svg>
      <div className="absolute top-10 right-3 rounded-md border border-primary/30 bg-background/80 px-2 py-1 text-[9.5px] font-medium text-primary backdrop-blur-sm">
        B3 · +3.2 dB
      </div>
    </div>
  )
}

interface EntryCardProps {
  icon: ComponentType<{ className?: string }>
  title: string
  recommended?: boolean
  loading?: boolean
  disabled?: boolean
  onClick: () => void
}

function EntryCard({ icon: Icon, title, recommended, loading, disabled, onClick }: EntryCardProps) {
  const { t } = useI18n()
  return (
    <button
      type="button"
      disabled={disabled || loading}
      aria-busy={loading}
      onClick={onClick}
      className={cn(
        "group welcome-card flex min-h-[148px] w-full flex-col items-start gap-2.5 border bg-[#111313] p-4 text-left transition-colors outline-none",
        "hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring/60",
        recommended
          ? "border-primary/35 hover:border-primary/60"
          : "border-border/80 hover:border-muted-foreground/40"
      )}
    >
      <div className="flex w-full items-start justify-between">
        <span
          className={cn(
            "flex size-9 items-center justify-center border",
            recommended
              ? "border-primary/30 bg-primary/12 text-primary"
              : "border-border bg-secondary text-foreground/85 group-hover:text-primary"
          )}
        >
          {loading ? <LoadingIcon className="size-4.5" /> : <Icon className="size-4.5" />}
        </span>
      </div>
      <div className="flex flex-col gap-1">
        <span className="text-[13px] font-semibold tracking-tight text-foreground">{title}</span>
      </div>
      <span
        className={cn(
          "mt-auto inline-flex items-center gap-1 text-[10.5px] font-medium",
          recommended ? "text-primary" : "text-muted-foreground group-hover:text-foreground"
        )}
      >
        {t(loading ? "ui.loading" : "welcome.enter")}
        {!loading && <ArrowRightIcon className="size-3 transition-transform group-hover:translate-x-0.5" />}
      </span>
    </button>
  )
}

export function Welcome() {
  const { t } = useI18n()
  const actions = useProjectActions()
  const openHardwareDialog = useStudioStore((state) => state.openHardwareDialog)
  const importing = useStudioTasks((state) => Boolean(state.importFirmware))
  const opening = useStudioTasks((state) => Boolean(state.openProject))
  const [snapshotDialogOpen, setSnapshotDialogOpen] = useState(false)

  const openSnapshotStart = () => {
    if (getBackend().runtime !== "tauri") {
      toast.info(t("snap.browserOnly"))
      return
    }
    setSnapshotDialogOpen(true)
  }

  return (
    <div className="welcome-surface studio-scroll relative min-h-0 flex-1 overflow-y-auto">
      <div className="welcome-shell relative mx-auto flex min-h-full w-full max-w-5xl flex-col justify-center gap-5 px-6 py-6 lg:px-8">
        <div className="flex items-center justify-between gap-6 border-b border-border pb-5">
          <div className="flex max-w-xl min-w-0 flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2 text-[10px] font-medium tracking-[0.18em] text-muted-foreground uppercase">
              <span className="inline-flex items-center gap-1.5 text-primary">
                <span className="size-1.5 bg-primary" />
                {t("welcome.localWorkbench")}
              </span>
              <span className="text-border">/</span>
              <span>Xiaomi Sound Party · MDZ-39-DB</span>
            </div>
            <h1 className="welcome-hero-title text-3xl leading-[1.1] font-semibold tracking-tight text-foreground lg:text-[38px]">
              MISP Studio
              <span className="text-primary">.</span>
            </h1>
            <p className="text-sm leading-relaxed text-muted-foreground">{t("welcome.subtitle")}</p>
          </div>
          <HeroVisual />
        </div>

        {/* Entry points */}
        <div className="grid grid-cols-2 gap-px border border-border bg-border lg:grid-cols-5">
          <EntryCard
            icon={UsbIcon}
            title={t("welcome.extractFirmware")}
            onClick={() => openHardwareDialog("extract")}
          />
          <EntryCard
            icon={FileUpIcon}
            title={t("welcome.importFirmware")}
            loading={importing}
            disabled={opening}
            onClick={() => void actions.importFirmware()}
          />
          <EntryCard
            icon={FileJsonIcon}
            title={t("welcome.openStudioConfig")}
            loading={opening}
            disabled={importing}
            onClick={() => actions.openJsonPicker()}
          />
          <EntryCard
            icon={HistoryIcon}
            title={t("welcome.startFromSnapshot")}
            disabled={importing || opening}
            onClick={openSnapshotStart}
          />
          <EntryCard
            icon={SparklesIcon}
            title={t("welcome.loadDemo")}
            recommended
            onClick={() => actions.loadDemo()}
          />
        </div>

      </div>
      <SnapshotStartDialog open={snapshotDialogOpen} onOpenChange={setSnapshotDialogOpen} />
    </div>
  )
}
