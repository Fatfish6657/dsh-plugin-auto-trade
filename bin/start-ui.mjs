#!/usr/bin/env node
/**
 * 一键启动 DSH 自动交易插件可视化工作台（跨平台 Node 启动器，免手动配置 PYTHONPATH）。
 */
import { spawn, spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const SRC = path.join(ROOT, 'src')
const RUNTIME = process.env.DSH_TRADE_RUNTIME || path.join(ROOT, 'runtime')

function findPy() {
  for (const bin of [process.env.DSH_TRADE_PYTHON, process.env.PYTHON, 'python', 'python3'].filter(Boolean)) {
    const r = spawnSync(bin, ['--version'], { stdio: 'ignore', windowsHide: true })
    if (r.status === 0) return { bin, prefix: [] }
  }
  if (process.platform === 'win32') {
    const r = spawnSync('py', ['-3', '--version'], { stdio: 'ignore', windowsHide: true })
    if (r.status === 0) return { bin: 'py', prefix: ['-3'] }
  }
  console.error('未找到 Python 3.10+，请安装 Python 或设置环境变量 DSH_TRADE_PYTHON。')
  process.exit(1)
}

const py = findPy()
const cliArgs = ['ui', ...process.argv.slice(2)]
const code = `import sys; sys.path.insert(0, ${JSON.stringify(SRC)}); from dsh_auto_trade.cli import main; raise SystemExit(main(${JSON.stringify(cliArgs)}))`
const child = spawn(py.bin, [...py.prefix, '-c', code], {
  stdio: 'inherit',
  env: { ...process.env, DSH_TRADE_RUNTIME: RUNTIME, PYTHONUTF8: '1' },
})
child.on('exit', (c) => process.exit(c ?? 0))
