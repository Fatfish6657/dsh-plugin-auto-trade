---
name: dsh-auto-trade
description: DSH 专业盯盘与技术分析插件（原生内嵌 DSH 左侧栏主面板 + 标准 MCP + 纯端口契约）。提供同花顺/东方财富风格实时盯盘、分时/日K/周K + MA/BOLL/MACD/RSI/KDJ、五档盘口、真实前复权历史回放、条件告警与审计闭环。
---

# DSH 专业盯盘与技术分析插件 · 操作规范（SKILL）

本插件（`dsh-plugin-auto-trade` v0.3.0）原生内嵌在 **DeepSeek Harness (DSH)** 内部：不调用外部券商客户端，也不依赖另开外部浏览器弹窗。

## 零、装进 DSH 后怎么直接打开

1. **推荐（原生内嵌进 DSH 界面）**：
   - 将本插件目录放入 `~/.dsh/plugins/dsh-plugin-auto-trade`（或使用 `dsh plugin add <本地目录或.tgz>`）；
   - 重载 DSH 后，左侧导航栏会出现与「定时任务」同级的 **「盯盘工作台」**，点击即可在 DSH 窗口内全屏打开同源实时盯盘终端（`/api/auto-trade/app/`）。
2. **临时免安装直接试跑**：
   - Node：`node bin/start-ui.mjs --port 8765`
   - Windows PowerShell：`.\start-ui.ps1 -Port 8765`（或双击 `start-ui.bat`）

## 一、核心能力与安全底线

- **实时盯盘与技术面优先**：三大指数全景、行业热力与 G1 宽度、全 A 股代码/拼音搜索、分时（含 VWAP 均价线）/ 日K / 周K + MA/BOLL + VOL/MACD/RSI/KDJ 副图 + 十字光标悬浮读数 + 五档实时盘口 + 结构化技术诊断。
- **真实历史回放与 A/B 对比**：直连腾讯拉取真实 A 股前复权历史日线 + 真实上证指数基准（自动缓存至 `runtime/history-cache/`），支持自定义起止日期、自动播放、`B/S` 买卖点打点与全流派 A/B 同场对比。
- **不调用外部软件、守住硬护栏**：所有工具调用写入 `runtime/tool-audit.jsonl`；条件触发器只告警不偷下单；`TRADE_STOP` 一键锁定（解除需显式确认）；如需对接外部模拟盘仅通过 `docs/BROKER_PORT_SPEC.md` 环回端口契约。
