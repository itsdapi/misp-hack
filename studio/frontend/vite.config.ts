import { execFileSync } from "node:child_process"
import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

function resolveCommit() {
  const given = (process.env.MISP_STUDIO_COMMIT ?? process.env.GITHUB_SHA ?? "").trim()
  if (given) return given.slice(0, 7)
  try {
    return execFileSync("git", ["rev-parse", "--short=7", "HEAD"], {
      cwd: __dirname,
      encoding: "utf8",
    }).trim()
  } catch {
    return "unknown"
  }
}

const appVersion = (process.env.MISP_STUDIO_VERSION ?? "").trim() || "0.0.1"
const appCommit = resolveCommit()

export default defineConfig({
  plugins: [react(), tailwindcss()],
  define: {
    __APP_VERSION__: JSON.stringify(appVersion),
    __APP_COMMIT__: JSON.stringify(appCommit),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  clearScreen: false,
  server: {
    port: 5173,
    strictPort: true,
    host: "localhost",
  },
  preview: {
    port: 4173,
    strictPort: true,
  },
  build: {
    outDir: "../../builds/frontend",
    emptyOutDir: true,
    target: "es2022",
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        manualChunks: {
          flow: ["@xyflow/react"],
          ui: ["radix-ui", "lucide-react", "sonner"],
        },
      },
    },
  },
})
