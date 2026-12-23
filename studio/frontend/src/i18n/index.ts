import { useMemo, useSyncExternalStore } from "react"

import { en } from "./messages/en.ts"
import { zh } from "./messages/zh.ts"

export type Locale = "zh" | "en"
export type MessageKey = keyof typeof zh
export type MessageParams = Record<string, string | number>

export interface LocalizedMessage {
  key: MessageKey
  params?: MessageParams
}

export const LOCALE_STORAGE_KEY = "misp-studio.locale"

export const LOCALES: ReadonlyArray<{ value: Locale; label: string; short: string }> = [
  { value: "zh", label: "简体中文", short: "中" },
  { value: "en", label: "English", short: "EN" },
]

const MESSAGES: Record<Locale, Record<MessageKey, string>> = { zh, en }

const listeners = new Set<() => void>()

function isLocale(value: unknown): value is Locale {
  return value === "zh" || value === "en"
}

export function detectLocale(): Locale {
  try {
    const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY)
    if (isLocale(saved)) return saved
  } catch {
    // Storage can be unavailable (private mode, restricted webview).
  }
  if (typeof navigator !== "undefined") {
    const languages = navigator.languages?.length ? navigator.languages : [navigator.language]
    const first = (languages[0] ?? "").toLowerCase()
    if (first.startsWith("zh")) return "zh"
    if (first) return "en"
  }
  return "zh"
}

function syncDocumentLanguage(locale: Locale) {
  if (typeof document === "undefined") return
  document.documentElement.lang = locale === "zh" ? "zh-CN" : "en"
}

let currentLocale: Locale = detectLocale()
syncDocumentLanguage(currentLocale)

function emitChange() {
  for (const listener of listeners) listener()
}

export function getLocale(): Locale {
  return currentLocale
}

export function setLocale(locale: Locale) {
  if (locale === currentLocale) return
  currentLocale = locale
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale)
  } catch {
    // Persisting the preference is best-effort.
  }
  syncDocumentLanguage(locale)
  emitChange()
}

export function subscribeLocale(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

if (typeof window !== "undefined") {
  // Keep multiple windows/webviews in sync when another one switches language.
  window.addEventListener("storage", (event) => {
    if (event.key !== LOCALE_STORAGE_KEY || !isLocale(event.newValue)) return
    if (event.newValue === currentLocale) return
    currentLocale = event.newValue
    syncDocumentLanguage(currentLocale)
    emitChange()
  })
}

export function translate(key: MessageKey, params?: MessageParams, locale: Locale = currentLocale): string {
  const template = MESSAGES[locale][key] ?? MESSAGES.zh[key] ?? key
  if (!params) return template
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = params[name]
    return value === undefined ? match : String(value)
  })
}

/** Translate a message key in the active locale. Reactivity comes from useI18n listeners. */
export function t(key: MessageKey, params?: MessageParams): string {
  return translate(key, params)
}

export function formatMessage(message: LocalizedMessage, locale: Locale = currentLocale): string {
  return translate(message.key, message.params, locale)
}

export function formatList(items: string[], locale: Locale = currentLocale): string {
  return items.join(locale === "zh" ? "、" : ", ")
}

export function useI18n() {
  const locale = useSyncExternalStore(subscribeLocale, getLocale, getLocale)
  return useMemo(
    () => ({
      locale,
      setLocale,
      t: (key: MessageKey, params?: MessageParams) => translate(key, params, locale),
      formatList: (items: string[]) => formatList(items, locale),
    }),
    [locale]
  )
}
