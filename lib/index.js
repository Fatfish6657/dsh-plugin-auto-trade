/**
 * dsh-plugin-auto-trade —— 宿主半（Cordis 服务端插件）。
 *
 * 职责：
 * 1. 通过 `ctx.webServer.register({ kind: 'prefix', path: '/api/auto-trade', ... })`
 *    把完整行情盯盘、技术面指标、真实历史回放与工作台前端直接挂载到 DSH 同源 HTTP 服务；
 * 2. 懒启动内部环回 Python 后端（127.0.0.1:0 零端口冲突），随插件卸载自动清理；
 * 3. 可选向 `ctx.get('tools')` 注册只读盯盘、触发器、审计流、自检与复盘工具（不外调券商客户端）。
 */

import crypto from 'node:crypto'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import { execFile, spawn, spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { checkAndRepairDshProfiles } from '../bin/guard-dsh.mjs'

export const name = 'auto-trade'
export const inject = ['webServer']

const API_PREFIX = '/api/auto-trade'
const __dirname = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = path.resolve(__dirname, '..')
const SRC_DIR = path.join(PLUGIN_ROOT, 'src')

function readPluginVersion() {
  try {
    return JSON.parse(fs.readFileSync(path.join(PLUGIN_ROOT, 'package.json'), 'utf8')).version || '0.7.0'
  } catch {
    return '0.7.0'
  }
}

function discoverDshRuntimePythons() {
  const found = []
  try {
    const dshHome = process.env.DSH_HOME || path.join(os.homedir(), '.dsh')
    const rtRoot = path.join(dshHome, 'dsh-runtimes')
    if (fs.existsSync(rtRoot)) {
      for (const ent of fs.readdirSync(rtRoot, { withFileTypes: true })) {
        if (!ent.isDirectory()) continue
        const pWin = path.join(rtRoot, ent.name, 'python.exe')
        const pNix = path.join(rtRoot, ent.name, 'bin', 'python3')
        if (fs.existsSync(pWin)) found.push(pWin)
        if (fs.existsSync(pNix)) found.push(pNix)
      }
    }
  } catch {
    // ignore
  }
  return found
}

function detectPython(preferred) {
  const candidates = [
    preferred,
    process.env.DSH_TRADE_PYTHON,
    process.env.PYTHON,
    ...discoverDshRuntimePythons(),
    'python',
    'python3',
  ].filter(Boolean)

  for (const bin of candidates) {
    try {
      const r = spawnSync(bin, ['--version'], { stdio: 'ignore', windowsHide: true, timeout: 3000 })
      if (r.status === 0) return { bin, prefixArgs: [] }
    } catch {
      // try next
    }
  }
  if (process.platform === 'win32') {
    try {
      const r = spawnSync('py', ['-3', '--version'], { stdio: 'ignore', windowsHide: true, timeout: 3000 })
      if (r.status === 0) return { bin: 'py', prefixArgs: ['-3'] }
    } catch {
      // fall through
    }
  }
  return { bin: 'python', prefixArgs: [] }
}

function buildPyArgs(cliArgs) {
  return [
    '-c',
    `import sys; sys.path.insert(0, ${JSON.stringify(SRC_DIR)}); from dsh_auto_trade.cli import main; raise SystemExit(main(${JSON.stringify(cliArgs)}))`,
  ]
}

function runCli(py, runtimeDir, cliArgs, timeoutMs = 25000) {
  return new Promise((resolve) => {
    const env = { ...process.env, DSH_TRADE_RUNTIME: runtimeDir, PYTHONUTF8: '1' }
    execFile(
      py.bin,
      [...py.prefixArgs, ...buildPyArgs(cliArgs)],
      { env, timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024, windowsHide: true },
      (err, stdout, stderr) => {
        const text = (stdout || '').trim()
        try {
          const data = text ? JSON.parse(text) : { ok: !err }
          resolve({ ok: !err, data, raw: text, stderr: (stderr || '').trim() })
        } catch {
          resolve({ ok: !err, data: { text: text || (stderr || '').trim() }, raw: text, stderr: (stderr || '').trim() })
        }
      },
    )
  })
}

function sendJson(res, status, obj) {
  const buf = Buffer.from(JSON.stringify(obj), 'utf8')
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': buf.length,
    'cache-control': 'no-store',
  })
  res.end(buf)
}

function readRequestBody(req, maxBytes = 25 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    if (req.method === 'GET' || req.method === 'HEAD') return resolve(Buffer.alloc(0))
    if (req.body !== undefined && req.readableEnded) {
      if (Buffer.isBuffer(req.body)) return resolve(req.body)
      if (typeof req.body === 'string') return resolve(Buffer.from(req.body, 'utf8'))
      try { return resolve(Buffer.from(JSON.stringify(req.body), 'utf8')) } catch { return resolve(Buffer.alloc(0)) }
    }
    const chunks = []
    let total = 0
    req.on('data', (chunk) => {
      total += chunk.length
      if (total > maxBytes) {
        reject(new Error('request_body_too_large'))
        req.destroy()
        return
      }
      chunks.push(chunk)
    })
    req.on('end', () => resolve(Buffer.concat(chunks)))
    req.on('error', reject)
  })
}

function resolveDefaultDataDir() {
  const dshHome = process.env.DSH_HOME || path.join(os.homedir(), '.dsh')
  return path.resolve(path.join(dshHome, 'auto-trade-data'))
}

const UPDATER_SKIP = new Set(['runtime', 'node_modules', '.git', '__pycache__', '.pytest_cache', 'dist'])

function hashFileSafe(filePath) {
  try {
    return crypto.createHash('sha256').update(fs.readFileSync(filePath)).digest('hex')
  } catch {
    return ''
  }
}

function copyTreeFiltered(src, dst) {
  fs.mkdirSync(dst, { recursive: true })
  for (const ent of fs.readdirSync(src, { withFileTypes: true })) {
    if (UPDATER_SKIP.has(ent.name)) continue
    const s = path.join(src, ent.name)
    const d = path.join(dst, ent.name)
    if (ent.isDirectory()) copyTreeFiltered(s, d)
    else fs.copyFileSync(s, d)
  }
}

function listBackups(runtimeDir) {
  const bDir = path.join(runtimeDir, 'backups')
  if (!fs.existsSync(bDir)) return []
  return fs.readdirSync(bDir, { withFileTypes: true })
    .filter((e) => e.isDirectory())
    .map((e) => e.name)
    .sort()
    .reverse()
}

function pruneBackups(runtimeDir, keep = 5) {
  const bDir = path.join(runtimeDir, 'backups')
  const all = listBackups(runtimeDir)
  for (const old of all.slice(keep)) {
    try { fs.rmSync(path.join(bDir, old), { recursive: true, force: true }) } catch { /* ignore */ }
  }
}

function probeLocalHttp(port, targetPath = '/api/state', timeoutMs = 4000) {
  return new Promise((resolve) => {
    const req = http.get({ hostname: '127.0.0.1', port, path: targetPath, timeout: timeoutMs }, (resp) => {
      resp.resume()
      resolve(resp.statusCode >= 200 && resp.statusCode < 400)
    })
    req.on('error', () => resolve(false))
    req.on('timeout', () => { req.destroy(); resolve(false) })
  })
}

export function apply(ctx, config = {}) {
  const py = detectPython(config.pythonPath)
  const runtimeDir = path.resolve(config.runtimeDir || process.env.DSH_TRADE_RUNTIME || resolveDefaultDataDir())
  const dshHomeOverride = config.dshHome || process.env.DSH_HOME

  let backendProc = null
  let backendPort = null
  let startingPromise = null

  function stopBackend() {
    if (backendProc && !backendProc.killed) {
      try { backendProc.kill() } catch { /* ignore */ }
    }
    backendProc = null
    backendPort = null
    startingPromise = null
  }

  function spawnBackendInstance() {
    return new Promise((resolve, reject) => {
      const env = { ...process.env, DSH_TRADE_RUNTIME: runtimeDir, PYTHONUTF8: '1' }
      const proc = spawn(
        py.bin,
        [...py.prefixArgs, ...buildPyArgs(['ui', '--host', '127.0.0.1', '--port', '0', '--no-open'])],
        { env, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true },
      )
      let settled = false
      let buf = ''
      let errBuf = ''
      const timer = setTimeout(() => {
        if (!settled) {
          settled = true
          try { proc.kill() } catch { /* ignore */ }
          reject(new Error(`Python backend startup timeout: ${errBuf.slice(0, 300)}`))
        }
      }, 12000)

      proc.stdout.on('data', (chunk) => {
        buf += chunk.toString('utf8')
        const m = buf.match(/READY_PORT:(\d+)/)
        if (m && !settled) {
          settled = true
          clearTimeout(timer)
          resolve({ proc, port: Number(m[1]) })
        }
      })
      proc.stderr.on('data', (chunk) => { errBuf += chunk.toString('utf8') })
      proc.on('exit', (code) => {
        if (backendProc === proc) {
          backendProc = null
          backendPort = null
        }
        if (!settled) {
          settled = true
          clearTimeout(timer)
          reject(new Error(`Python backend exited (${code}): ${errBuf.slice(0, 300)}`))
        }
      })
    })
  }

  function ensureBackend() {
    if (backendPort && backendProc && !backendProc.killed) {
      return Promise.resolve(backendPort)
    }
    if (startingPromise) return startingPromise

    startingPromise = spawnBackendInstance()
      .then(({ proc, port }) => {
        backendProc = proc
        backendPort = port
        startingPromise = null
        return port
      })
      .catch((err) => {
        startingPromise = null
        throw err
      })
    return startingPromise
  }

  async function reloadBackendBlueGreen() {
    const t0 = Date.now()
    const oldProc = backendProc
    const next = await spawnBackendInstance()
    const alive = await probeLocalHttp(next.port, '/api/state', 5000)
    if (!alive) {
      try { next.proc.kill() } catch { /* ignore */ }
      throw new Error('new_backend_health_probe_failed')
    }
    // Atomic traffic switch to healthy new backend
    backendProc = next.proc
    backendPort = next.port
    if (oldProc && oldProc !== next.proc && !oldProc.killed) {
      setTimeout(() => {
        try { oldProc.kill() } catch { /* ignore */ }
      }, 300).unref?.()
    }
    return { ok: true, port: next.port, version: readPluginVersion(), elapsed_ms: Date.now() - t0 }
  }

  async function applyHotZipBuffer(zipBuf) {
    if (!zipBuf || zipBuf.length < 100) throw new Error('empty_zip_package')
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-auto-trade-upd-'))
    const zipFile = path.join(tmpDir, 'pkg.zip')
    const extractDir = path.join(tmpDir, 'extracted')
    try {
      fs.writeFileSync(zipFile, zipBuf)
      // Safe extraction via Python stdlib zipfile with zip-slip path traversal guard
      const pyExtract = [
        'import os, sys, zipfile',
        'zf_path, out_dir = sys.argv[1], os.path.abspath(sys.argv[2])',
        'os.makedirs(out_dir, exist_ok=True)',
        'with zipfile.ZipFile(zf_path, "r") as zf:',
        '  for info in zf.infolist():',
        '    dest = os.path.abspath(os.path.join(out_dir, info.filename))',
        '    if not (dest == out_dir or dest.startswith(out_dir + os.sep)):',
        '      raise RuntimeError("zip_slip_blocked")',
        '  zf.extractall(out_dir)',
      ].join('\n')
      const r = spawnSync(py.bin, [...py.prefixArgs, '-c', pyExtract, zipFile, extractDir], { encoding: 'utf8', windowsHide: true, timeout: 15000 })
      if (r.status !== 0) throw new Error(`zip_extract_failed: ${(r.stderr || '').slice(0, 200)}`)

      // Locate package root inside archive (supports dsh-plugin-auto-trade/, package/, or flat root)
      let stageRoot = extractDir
      if (!fs.existsSync(path.join(stageRoot, 'package.json'))) {
        const subs = fs.readdirSync(extractDir, { withFileTypes: true }).filter((d) => d.isDirectory())
        const found = subs.find((d) => fs.existsSync(path.join(extractDir, d.name, 'package.json')))
        if (found) stageRoot = path.join(extractDir, found.name)
      }
      const pkgPath = path.join(stageRoot, 'package.json')
      if (!fs.existsSync(pkgPath) || !fs.existsSync(path.join(stageRoot, 'src', 'dsh_auto_trade', '__init__.py'))) {
        throw new Error('invalid_plugin_package_structure')
      }
      const newPkg = JSON.parse(fs.readFileSync(pkgPath, 'utf8'))
      if (newPkg.name !== 'dsh-plugin-auto-trade') throw new Error('unexpected_package_name')

      const oldVer = readPluginVersion()
      const oldHostHash = hashFileSafe(path.join(PLUGIN_ROOT, 'lib', 'index.js')) + ':' + hashFileSafe(path.join(PLUGIN_ROOT, 'lib', 'client.js'))
      const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
      const backupId = `v${oldVer}-${ts}`
      const backupDir = path.join(runtimeDir, 'backups', backupId)
      copyTreeFiltered(PLUGIN_ROOT, backupDir)
      pruneBackups(runtimeDir, 5)

      copyTreeFiltered(stageRoot, PLUGIN_ROOT)
      const newHostHash = hashFileSafe(path.join(PLUGIN_ROOT, 'lib', 'index.js')) + ':' + hashFileSafe(path.join(PLUGIN_ROOT, 'lib', 'client.js'))
      const reloadRes = await reloadBackendBlueGreen()
      return {
        ok: true,
        old_version: oldVer,
        new_version: newPkg.version || readPluginVersion(),
        backup_id: backupId,
        host_changed: oldHostHash !== newHostHash,
        port: reloadRes.port,
      }
    } finally {
      try { fs.rmSync(tmpDir, { recursive: true, force: true }) } catch { /* ignore */ }
    }
  }

  async function rollbackLastBackup() {
    const backups = listBackups(runtimeDir)
    if (!backups.length) throw new Error('no_backup_snapshot_available')
    const latest = backups[0]
    const bDir = path.join(runtimeDir, 'backups', latest)
    copyTreeFiltered(bDir, PLUGIN_ROOT)
    const reloadRes = await reloadBackendBlueGreen()
    return { ok: true, restored_backup: latest, version: readPluginVersion(), port: reloadRes.port }
  }

  // Non-blocking background prewarm so opening the workbench tab feels instant
  const prewarmTimer = config.prewarm === false ? null : setTimeout(() => {
    ensureBackend().catch(() => {})
  }, 800)
  if (prewarmTimer && typeof prewarmTimer.unref === 'function') prewarmTimer.unref()

  // Cleanup backend process when Cordis disposes the plugin
  const cleanup = () => {
    if (prewarmTimer) clearTimeout(prewarmTimer)
    stopBackend()
  }
  if (typeof ctx.effect === 'function') {
    ctx.effect(() => cleanup, 'auto-trade: backend lifecycle')
  } else if (typeof ctx.on === 'function') {
    ctx.on('dispose', cleanup)
  }

  // 1. Mount same-origin HTTP route & static workbench directly on DSH WebServer
  ctx.webServer.register({
    kind: 'prefix',
    path: API_PREFIX,
    handler: async (req, res) => {
      const fullUrl = req.url || '/'
      const stripped = fullUrl.slice(API_PREFIX.length) || '/'
      const pathname = stripped.split('?')[0]

      if (pathname === '/bridge-health' && req.method === 'GET') {
        return sendJson(res, 200, {
          ok: true,
          plugin: 'dsh-plugin-auto-trade',
          version: readPluginVersion(),
          backend_running: Boolean(backendPort && backendProc && !backendProc.killed),
          backend_port: backendPort,
          runtime_dir: runtimeDir,
        })
      }

      if (pathname === '/updater/status' && req.method === 'GET') {
        const guard = checkAndRepairDshProfiles({ repair: false, writeRescue: false, dshHome: dshHomeOverride, pluginDir: PLUGIN_ROOT, dataDir: runtimeDir })
        return sendJson(res, 200, {
          ok: true,
          version: readPluginVersion(),
          plugin_root: PLUGIN_ROOT,
          runtime_dir: runtimeDir,
          python_bin: py.bin,
          backend_port: backendPort,
          backups: listBackups(runtimeDir),
          guard_ok: guard.ok,
          guard_summary: guard.summary,
          rescue_bat: guard.rescue_bat,
        })
      }

      if (pathname === '/updater/reload-backend' && req.method === 'POST') {
        try {
          const out = await reloadBackendBlueGreen()
          return sendJson(res, 200, out)
        } catch (err) {
          return sendJson(res, 500, { ok: false, error: String((err && err.message) || err) })
        }
      }

      if (pathname === '/updater/apply-package' && req.method === 'POST') {
        try {
          const bodyBuf = await readRequestBody(req, 30 * 1024 * 1024)
          const out = await applyHotZipBuffer(bodyBuf)
          return sendJson(res, 200, out)
        } catch (err) {
          return sendJson(res, 400, { ok: false, error: String((err && err.message) || err) })
        }
      }

      if (pathname === '/updater/rollback' && req.method === 'POST') {
        try {
          const out = await rollbackLastBackup()
          return sendJson(res, 200, out)
        } catch (err) {
          return sendJson(res, 400, { ok: false, error: String((err && err.message) || err) })
        }
      }

      if (pathname === '/updater/guard-repair' && req.method === 'POST') {
        try {
          const raw = await readRequestBody(req)
          let parsed = {}
          try { parsed = raw.length ? JSON.parse(raw.toString('utf8')) : {} } catch { parsed = {} }
          const out = checkAndRepairDshProfiles({
            repair: parsed.repair !== false,
            dshHome: dshHomeOverride,
            pluginDir: PLUGIN_ROOT,
            dataDir: runtimeDir,
          })
          return sendJson(res, 200, out)
        } catch (err) {
          return sendJson(res, 500, { ok: false, error: String((err && err.message) || err) })
        }
      }

      // Redirect /api/auto-trade/app -> /api/auto-trade/app/ so relative ./style.css & ./app.js resolve cleanly
      if (pathname === '/app') {
        res.writeHead(302, { location: `${API_PREFIX}/app/` })
        res.end()
        return
      }

      try {
        const port = await ensureBackend()
        const targetPath = stripped.startsWith('/') ? stripped : `/${stripped}`
        const bodyBuf = await readRequestBody(req)
        const forwardHeaders = { ...req.headers, host: `127.0.0.1:${port}` }
        delete forwardHeaders['transfer-encoding']
        if (bodyBuf.length > 0 || (req.method !== 'GET' && req.method !== 'HEAD')) {
          forwardHeaders['content-length'] = String(bodyBuf.length)
        }
        await new Promise((resolve) => {
          const proxyReq = http.request(
            {
              hostname: '127.0.0.1',
              port,
              path: targetPath,
              method: req.method,
              headers: forwardHeaders,
            },
            (proxyRes) => {
              const headers = { ...proxyRes.headers }
              delete headers['x-frame-options']
              res.writeHead(proxyRes.statusCode || 200, headers)
              proxyRes.pipe(res)
              proxyRes.on('end', resolve)
            },
          )
          proxyReq.on('error', (err) => {
            if (!res.headersSent) {
              sendJson(res, 502, { ok: false, error: `backend_proxy_error: ${err.message}` })
            }
            resolve()
          })
          if (bodyBuf.length > 0) proxyReq.write(bodyBuf)
          proxyReq.end()
        })
      } catch (err) {
        sendJson(res, 500, { ok: false, error: String((err && err.message) || err) })
      }
    },
  })

  // 2. Optionally register model-callable DSH tools if `tools` service is present
  const toolsSvc = typeof ctx.get === 'function' ? ctx.get('tools') : ctx.tools
  if (toolsSvc && typeof toolsSvc.register === 'function') {
    const textRender = (_args, val) => [{ type: 'text', text: typeof val === 'string' ? val : JSON.stringify(val, null, 2) }]
    const defs = [
      {
        name: 'trade_status',
        description: '查看盯盘插件急停状态、当前模拟盘入口、待处理触发告警数与 A 股交易时段。',
        parameters: {},
        output: { schema: { type: 'object' }, render: textRender },
        execute: async () => (await runCli(py, runtimeDir, ['status'])).data,
      },
      {
        name: 'trade_brief_fast',
        description: '2-3 秒快扫观察池并按动量与技术面得分倒序排名（纯只读）。',
        parameters: { codes: { type: 'string', required: false, description: '逗号分隔6位代码，留空扫观察池' } },
        output: { schema: { type: 'object' }, render: textRender },
        execute: async (args = {}) => {
          const a = ['brief', '--fast', '--json']
          if (args.codes) a.push('--codes', String(args.codes))
          else a.push('--universe')
          return (await runCli(py, runtimeDir, a, 30000)).data
        },
      },
      {
        name: 'trade_triggers',
        description: '管理条件告警触发器与待处理事件流（list / add / remove / events / ack），只告警不自动下单。',
        parameters: {
          action: { type: 'string', required: true, description: 'list | add | remove | events | ack' },
          code: { type: 'string', required: false },
          kind: { type: 'string', required: false },
          threshold: { type: 'number', required: false },
          id: { type: 'string', required: false },
          note: { type: 'string', required: false },
        },
        output: { schema: { type: 'object' }, render: textRender },
        execute: async (args = {}) => {
          const a = ['triggers', String(args.action || 'events')]
          if (args.code) a.push('--code', String(args.code))
          if (args.kind) a.push('--kind', String(args.kind))
          if (args.threshold !== undefined) a.push('--threshold', String(args.threshold))
          if (args.id) a.push('--id', String(args.id))
          if (args.note) a.push('--note', String(args.note))
          return (await runCli(py, runtimeDir, a)).data
        },
      },
      {
        name: 'trade_audit_tail',
        description: '读取统一工具调用审计流（tool-audit.jsonl）。',
        parameters: { limit: { type: 'number', required: false } },
        output: { schema: { type: 'object' }, render: textRender },
        execute: async (args = {}) => (await runCli(py, runtimeDir, ['audit', '--limit', String(args.limit || 20)])).data,
      },
      {
        name: 'trade_doctor',
        description: '一键自检 Python 环境、日历覆盖、护栏状态与直连行情通道。',
        parameters: { network: { type: 'boolean', required: false } },
        output: { schema: { type: 'object' }, render: textRender },
        execute: async (args = {}) => (await runCli(py, runtimeDir, args.network ? ['doctor', '--network'] : ['doctor'])).data,
      },
      {
        name: 'trade_review_export',
        description: '一键导出标准化 Markdown 收盘复盘报告到 runtime/reviews/。',
        parameters: {},
        output: { schema: { type: 'object' }, render: textRender },
        execute: async () => (await runCli(py, runtimeDir, ['review'])).data,
      },
      {
        name: 'trade_emergency_stop',
        description: '触发或解除全局 TRADE_STOP 急停开关（解除需 confirm=true）。',
        parameters: {
          action: { type: 'string', required: true, description: 'stop | resume' },
          reason: { type: 'string', required: false },
          confirm: { type: 'boolean', required: false },
        },
        output: { schema: { type: 'object' }, render: textRender },
        execute: async (args = {}) => {
          if (args.action === 'resume') {
            return (await runCli(py, runtimeDir, args.confirm === true ? ['resume', '--confirm'] : ['resume'])).data
          }
          return (await runCli(py, runtimeDir, ['stop', '--reason', String(args.reason || 'dsh_stop')])).data
        },
      },
    ]
    for (const def of defs) {
      try { toolsSvc.register(def) } catch { /* ignore optional tool host differences */ }
    }
  }

  ctx.logger?.info?.(`dsh-plugin-auto-trade 已挂载同源工作台：${API_PREFIX}/app/（runtime: ${runtimeDir}）`)
}
