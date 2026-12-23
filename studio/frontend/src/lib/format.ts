import { t } from "@/i18n"

export function formatSigned(value: number, digits = 1) {
  const rounded = Number(value.toFixed(digits))
  const sign = rounded > 0 ? "+" : rounded < 0 ? "−" : ""
  return `${sign}${Math.abs(rounded).toFixed(digits)}`
}

export function formatGain(value: number, digits = 1) {
  return `${formatSigned(value, digits)} dB`
}

export function formatFreq(hz: number) {
  return `${Math.round(hz).toLocaleString("en-US")} Hz`
}

export function formatFreqShort(hz: number) {
  if (hz >= 10000) return `${(hz / 1000).toFixed(1)}k`
  if (hz >= 1000) return `${(hz / 1000).toFixed(2)}k`
  return `${Math.round(hz)}`
}

export function formatFreqAxis(hz: number) {
  if (hz >= 1000) {
    const k = hz / 1000
    return `${Number.isInteger(k) ? k : k.toFixed(1)}k`
  }
  return `${hz}`
}

export function formatQ(q: number) {
  if (!Number.isFinite(q)) return "—"
  if (q >= 10) return q.toFixed(1)
  return String(Number(q.toFixed(2)))
}

export function formatClock(ts: number) {
  const d = new Date(ts)
  const pad = (n: number) => String(n).padStart(2, "0")
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

export function shortHash(hash: string, kind?: string) {
  if (kind === "demo") return t("format.demoSource")
  if (!hash) return "—"
  if (hash.length <= 16) return hash
  return `${hash.slice(0, 10)}…${hash.slice(-6)}`
}

export function sanitizeFilename(name: string) {
  const cleaned = name
    .trim()
    .replace(/[\\/:*?"<>|]+/g, "_")
    .replace(/\s+/g, " ")
    .slice(0, 64)
  return cleaned || "studio-project"
}
