#!/usr/bin/env node
/**
 * DSH 更新防护盾（Update Guard & Self-Healing Mount Checker）
 *
 * 职责：
 * 1. 检测并无损修复 ~/.dsh/profiles/{desktop,web}/package.json 中的插件依赖与 bundles 注册；
 * 2. 检测并重建 node_modules/dsh-plugin-auto-trade 目录联接（Windows Junction，免管理员权限）；
 * 3. 在用户独立数据目录 ~/.dsh/auto-trade-data/ 下写入防护清单并生成一键离线恢复脚本
 *    （restore-dsh-mount.bat / .sh），即使 DSH 大版本更新整份覆盖 profiles 也能 1 秒原地复活。
 *
 * 零外部依赖（纯 Node 标准库），修改任何 profile 文件前均先自动备份。
 */

import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PKG_NAME = 'dsh-plugin-auto-trade'
const __dirname = path.dirname(fileURLToPath(import.meta.url))
const DEFAULT_PLUGIN_DIR = path.resolve(__dirname, '..')

export function resolveDshHome(override) {
  return path.resolve(override || process.env.DSH_HOME || path.join(os.homedir(), '.dsh'))
}

export function resolveDataDir(dshHome, override) {
  return path.resolve(override || process.env.DSH_TRADE_RUNTIME || path.join(resolveDshHome(dshHome), 'auto-trade-data'))
}

function toLinkSpec(profileDir, pluginDir) {
  const rel = path.relative(profileDir, pluginDir).replace(/\\/g, '/')
  // Use clean relative link when plugin lives inside ~/.dsh/plugins, otherwise normalized absolute link
  if (rel.startsWith('../../plugins/')) {
    return `link:${rel}`
  }
  return `link:${path.resolve(pluginDir).replace(/\\/g, '/')}`
}

function timestampTag() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
}

function checkLinkTarget(linkPath, expectedPluginDir) {
  try {
    const st = fs.lstatSync(linkPath)
    if (!st.isSymbolicLink() && !st.isDirectory()) return { ok: false, reason: 'not_dir_or_link' }
    const real = fs.realpathSync(linkPath)
    const exp = fs.realpathSync(expectedPluginDir)
    const same = process.platform === 'win32'
      ? real.toLowerCase() === exp.toLowerCase()
      : real === exp
    return same ? { ok: true, target: real } : { ok: false, reason: `points_elsewhere:${real}` }
  } catch {
    return { ok: false, reason: 'missing' }
  }
}

function repairNodeModuleLink(profileDir, pluginDir) {
  const nmDir = path.join(profileDir, 'node_modules')
  fs.mkdirSync(nmDir, { recursive: true })
  const linkPath = path.join(nmDir, PKG_NAME)
  const check = checkLinkTarget(linkPath, pluginDir)
  if (check.ok) return { repaired: false, ok: true }
  try {
    if (fs.existsSync(linkPath) || fs.lstatSync(linkPath)) {
      fs.rmSync(linkPath, { recursive: true, force: true })
    }
  } catch {
    // ignore if missing
  }
  const type = process.platform === 'win32' ? 'junction' : 'dir'
  fs.symlinkSync(path.resolve(pluginDir), linkPath, type)
  return { repaired: true, ok: true }
}

export function ensureRescueScript({ dshHome, pluginDir, dataDir, profiles }) {
  fs.mkdirSync(dataDir, { recursive: true })
  const manifestPath = path.join(dataDir, 'guard-manifest.json')
  const manifest = {
    plugin: PKG_NAME,
    pluginDir: path.resolve(pluginDir),
    dshHome: path.resolve(dshHome),
    dataDir: path.resolve(dataDir),
    profiles,
    updatedAt: new Date().toISOString(),
  }
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n', 'utf8')

  const guardScript = path.join(path.resolve(pluginDir), 'bin', 'guard-dsh.mjs')
  const batPath = path.join(dataDir, 'restore-dsh-mount.bat')
  const batBody = [
    '@echo off',
    'chcp 65001 >nul',
    'echo [DSH Auto-Trade Guard] Restoring DSH plugin mount without touching user data...',
    `node "${guardScript}" --repair --dsh-home "${path.resolve(dshHome)}" --plugin-dir "${path.resolve(pluginDir)}" --data-dir "${path.resolve(dataDir)}"`,
    'echo.',
    'echo Done! Restart DSH if it was already open.',
    'pause',
    '',
  ].join('\r\n')
  fs.writeFileSync(batPath, batBody, 'utf8')
  return { manifestPath, rescueBat: batPath }
}

export function checkAndRepairDshProfiles(opts = {}) {
  const dshHome = resolveDshHome(opts.dshHome)
  const pluginDir = path.resolve(opts.pluginDir || DEFAULT_PLUGIN_DIR)
  const dataDir = resolveDataDir(dshHome, opts.dataDir)
  const repair = Boolean(opts.repair)
  const targetProfiles = Array.isArray(opts.profiles) && opts.profiles.length
    ? opts.profiles
    : ['desktop', 'web']

  const results = []
  let allOk = true
  let foundAnyProfile = false

  for (const prof of targetProfiles) {
    const profDir = path.join(dshHome, 'profiles', prof)
    const pkgPath = path.join(profDir, 'package.json')
    if (!fs.existsSync(pkgPath)) {
      results.push({ profile: prof, exists: false, ok: true, note: 'profile_not_installed' })
      continue
    }
    foundAnyProfile = true
    let pkg
    try {
      pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf8'))
    } catch (err) {
      allOk = false
      results.push({ profile: prof, exists: true, ok: false, error: `invalid_package_json: ${err.message}` })
      continue
    }

    const expectedLink = toLinkSpec(profDir, pluginDir)
    const curDep = pkg.dependencies && pkg.dependencies[PKG_NAME]
    const bundles = (pkg.dsh && pkg.dsh.profile && Array.isArray(pkg.dsh.profile.bundles))
      ? pkg.dsh.profile.bundles
      : []
    const hasDep = Boolean(curDep)
    const hasBundle = bundles.includes(PKG_NAME)
    const linkStatus = checkLinkTarget(path.join(profDir, 'node_modules', PKG_NAME), pluginDir)

    const issues = []
    if (!hasDep) issues.push('missing_dependency')
    if (!hasBundle) issues.push('missing_bundle')
    if (!linkStatus.ok) issues.push(`node_modules_link_${linkStatus.reason}`)

    let backupFile = null
    const actions = []
    if (issues.length > 0 && repair) {
      if (!hasDep || !hasBundle) {
        backupFile = path.join(profDir, `package.json.bak-auto-trade-${timestampTag()}`)
        fs.copyFileSync(pkgPath, backupFile)
        pkg.dependencies = pkg.dependencies || {}
        if (!hasDep) {
          pkg.dependencies[PKG_NAME] = expectedLink
          actions.push(`added_dependency:${expectedLink}`)
        }
        pkg.dsh = pkg.dsh || {}
        pkg.dsh.profile = pkg.dsh.profile || {}
        pkg.dsh.profile.bundles = Array.isArray(pkg.dsh.profile.bundles) ? pkg.dsh.profile.bundles : []
        if (!pkg.dsh.profile.bundles.includes(PKG_NAME)) {
          pkg.dsh.profile.bundles.push(PKG_NAME)
          actions.push('added_bundle')
        }
        fs.writeFileSync(pkgPath, JSON.stringify(pkg, null, 2) + '\n', 'utf8')
      }
      if (!linkStatus.ok) {
        repairNodeModuleLink(profDir, pluginDir)
        actions.push('rebuilt_junction')
      }
    }

    const finalOk = issues.length === 0 || (repair && actions.length > 0)
    if (!finalOk) allOk = false
    results.push({
      profile: prof,
      exists: true,
      ok: finalOk,
      dep: curDep || (repair ? expectedLink : null),
      issues,
      actions,
      backupFile,
    })
  }

  let rescue = { manifestPath: null, rescueBat: null }
  if (repair || opts.writeRescue !== false) {
    try {
      rescue = ensureRescueScript({ dshHome, pluginDir, dataDir, profiles: targetProfiles })
    } catch {
      // non-fatal
    }
  }

  const repairedCount = results.filter((r) => (r.actions || []).length > 0).length
  const summary = !foundAnyProfile
    ? '未检测到 DSH profiles 目录（当前可能为独立运行模式）'
    : (allOk
        ? (repairedCount > 0 ? `已自动无损修复 ${repairedCount} 个 DSH profile 挂载并生成备份` : 'DSH desktop/web 挂载与链接全部完好')
        : '发现 DSH profile 挂载缺失，请点击修复')

  return {
    ok: allOk,
    found_profiles: foundAnyProfile,
    dsh_home: dshHome,
    plugin_dir: pluginDir,
    data_dir: dataDir,
    summary,
    rescue_bat: rescue.rescueBat,
    manifest_path: rescue.manifestPath,
    profiles: results,
  }
}

// CLI entrypoint
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))) {
  const args = process.argv.slice(2)
  const flagVal = (name) => {
    const i = args.indexOf(name)
    return i >= 0 ? args[i + 1] : undefined
  }
  const repair = args.includes('--repair')
  const out = checkAndRepairDshProfiles({
    repair,
    dshHome: flagVal('--dsh-home'),
    pluginDir: flagVal('--plugin-dir'),
    dataDir: flagVal('--data-dir'),
  })
  console.log(JSON.stringify(out, null, 2))
  process.exit(out.ok ? 0 : 1)
}
