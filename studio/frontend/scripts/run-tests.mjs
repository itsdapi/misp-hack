// Run all src/**/*.test.ts files under Node (works on Node 20 without type stripping).
// Bundles test entry points with esbuild into an OS temp directory and removes it on exit.
import { spawnSync } from "node:child_process"
import { createRequire } from "node:module"
import { existsSync, mkdtempSync, readdirSync, rmSync, statSync } from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"

const scriptDir = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(scriptDir, "..")
const srcRoot = path.join(frontendRoot, "src")
const require = createRequire(path.join(frontendRoot, "package.json"))

let esbuild
try {
  esbuild = require("esbuild")
} catch {
  esbuild = require(path.join(frontendRoot, "node_modules/vite/node_modules/esbuild"))
}

function collectTests(dir) {
  const out = []
  for (const entry of readdirSync(dir)) {
    const full = path.join(dir, entry)
    if (statSync(full).isDirectory()) out.push(...collectTests(full))
    else if (entry.endsWith(".test.ts")) out.push(full)
  }
  return out.sort()
}

const entries = collectTests(srcRoot)
if (entries.length === 0) {
  console.error("No *.test.ts files found under src/")
  process.exit(1)
}

const tmpDir = mkdtempSync(path.join(os.tmpdir(), "misp-studio-tests-"))
try {
  esbuild.buildSync({
    entryPoints: entries,
    outdir: tmpDir,
    outbase: srcRoot,
    outExtension: { ".js": ".mjs" },
    bundle: true,
    platform: "node",
    format: "esm",
    alias: { "@": srcRoot },
    logLevel: "warning",
  })
  const bundles = entries.map((entry) =>
    path.join(tmpDir, path.relative(srcRoot, entry).replace(/\.ts$/, ".mjs"))
  )
  for (const bundle of bundles) {
    if (!existsSync(bundle)) throw new Error(`Missing bundled test: ${bundle}`)
  }
  const result = spawnSync(process.execPath, ["--test", ...bundles], {
    cwd: frontendRoot,
    env: { ...process.env, MISP_FRONTEND_SRC: srcRoot },
    stdio: "inherit",
  })
  process.exit(result.status ?? 1)
} finally {
  rmSync(tmpDir, { recursive: true, force: true })
}
