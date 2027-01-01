declare const __APP_VERSION__: string | undefined
declare const __APP_COMMIT__: string | undefined

export const APP_VERSION = typeof __APP_VERSION__ === "string" ? __APP_VERSION__ : "0.0.1"
export const APP_COMMIT = typeof __APP_COMMIT__ === "string" ? __APP_COMMIT__ : "unknown"
