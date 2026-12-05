param(
    [int]$Port = 8765,
    [switch]$NoOpen
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Src = Join-Path $Root 'src'
if (-not $env:DSH_TRADE_RUNTIME) {
    $env:DSH_TRADE_RUNTIME = Join-Path $Root 'runtime'
}
$env:PYTHONUTF8 = '1'

$py = $null
foreach ($cand in @($env:DSH_TRADE_PYTHON, 'python', 'python3')) {
    if ($cand -and (Get-Command $cand -ErrorAction SilentlyContinue)) {
        $py = $cand
        break
    }
}
if (-not $py -and (Get-Command 'py' -ErrorAction SilentlyContinue)) {
    $py = 'py'
}
if (-not $py) {
    Write-Error '未检测到 Python 3.10+，请设置 $env:DSH_TRADE_PYTHON 或安装 Python。'
    exit 1
}

$extra = if ($NoOpen) { ", '--no-open'" } else { '' }
$srcLit = $Src.Replace('\', '\\')
$code = "import sys; sys.path.insert(0, '$srcLit'); from dsh_auto_trade.cli import main; raise SystemExit(main(['ui', '--port', '$Port'$extra]))"

Write-Host "正在启动 DSH 自动交易插件工作台 -> http://127.0.0.1:$Port/" -ForegroundColor Cyan
if ($py -eq 'py') {
    & py -3 -c $code
} else {
    & $py -c $code
}
