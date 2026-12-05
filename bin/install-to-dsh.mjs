#!/usr/bin/env node
/**
 * 即插即用安装器（Plug-and-Play DSH Installer）
 *
 * 用法：
 *   node bin/install-to-dsh.mjs                # 默认 link 模式，直接挂载当前插件目录并生成防护盾
 *   node bin/install-to-dsh.mjs --mode managed # 复制到 ~/.dsh/plugins/dsh-plugin-auto-trade 托管运行
 */

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { checkAndRepairDshProfiles, resolveDshHome, resolveDataDir } from './guard-dsh.mjs'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const SRC_ROOT = path.resolve(__dirname, '..')
const SKIP = new Set(['runtime', 'node_modules', '.git', '__pycache__', '.pytest_cache', 'dist'])

function copyPluginTree(src, dst) {
  fs.mkdirSync(dst, { recursive: true })
  for (const ent of fs.readdirSync(src, { withFileTypes: true })) {
    if (SKIP.has(ent.name)) continue
    const s = path.join(src, ent.name)
    const d = path.join(dst, ent.name)
    if (ent.isDirectory()) copyPluginTree(s, d)
    else fs.copyFileSync(s, d)
  }
}

const args = process.argv.slice(2)
const flagVal = (name) => {
  const i = args.indexOf(name)
  return i >= 0 ? args[i + 1] : undefined
}
const mode = flagVal('--mode') || 'link'
const dshHome = resolveDshHome(flagVal('--dsh-home'))
const dataDir = resolveDataDir(dshHome, flagVal('--data-dir'))

let targetPluginDir = SRC_ROOT
if (mode === 'managed') {
  targetPluginDir = path.join(dshHome, 'plugins', 'dsh-plugin-auto-trade')
  copyPluginTree(SRC_ROOT, targetPluginDir)
}

const report = checkAndRepairDshProfiles({
  repair: true,
  dshHome,
  pluginDir: targetPluginDir,
  dataDir,
})

console.log(JSON.stringify({ ok: report.ok, mode, ...report }, null, 2))
process.exit(report.ok ? 0 : 1)
