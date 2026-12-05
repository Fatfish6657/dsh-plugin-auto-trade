# dsh-plugin-auto-trade · DeepSeek (DSH) A 股专业盯盘与模拟盘插件

<p align="left">
  <a href="https://github.com/Fatfish6657/dsh-plugin-auto-trade"><img src="https://img.shields.io/badge/DeepSeek_Plugin-DSH_Native-1a73e8?style=flat-square" alt="DeepSeek Plugin"></a>
  <a href="https://github.com/Fatfish6657/dsh-plugin-auto-trade/actions/workflows/ci.yml"><img src="https://github.com/Fatfish6657/dsh-plugin-auto-trade/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/Fatfish6657/dsh-plugin-auto-trade/releases/latest"><img src="https://img.shields.io/github/v/release/Fatfish6657/dsh-plugin-auto-trade?style=flat-square&color=2ea44f" alt="Release"></a>
  <img src="https://img.shields.io/badge/Dependencies-Zero_(Stdlib_Only)-22c55e?style=flat-square" alt="Zero Dependencies">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-eab308?style=flat-square" alt="MIT License"></a>
</p>

> **一句话定位**：专为 **DeepSeek / DeepSeek Harness (DSH)** 生态打造的**零第三方依赖 A 股专业盯盘、技术分析与模拟盘插件**（原生支持 DSH 插件嵌入、MCP Server 与独立浏览器运行）。  
> **核心理念**：纯 Python 3.10+ / Node.js 20+ 标准库即插即用；用户配置与模拟持仓独立存于 `~/.dsh/auto-trade-data/`，不绑定任何券商客户端；内置硬风控护栏、蓝绿热更新与 DSH 更新防护盾。

> [!WARNING]
> **免责声明**：本项目**仅限 A 股公开行情学习、历史回测、本地纸面模拟盘与 AI Agent 安全护栏实验使用**，不构成任何投资建议，也不内置、不提供任何第三方券商客户端或网页自动化脚本。请遵守各公开行情接口的使用条款，切勿用于实盘资金或自动化违规操作。

---

## 实拍界面预览

### 1. 专业暗色盯盘终端 · 全市场分页 & 图形化技术体检
![专业暗色盯盘终端](docs/screenshots/01_market_pro.png)

### 2. 日 / 周 / 月 K 线 · 2.2× 放大镜十字标 & 个股基本面全景
![月K放大镜与个股基本面](docs/screenshots/02_monthly_magnifier.png)

### 3. A 股情绪周期温度计 · 连板天梯 · 主力资金轮动 & 龙虎榜
![情绪周期资金轮动与龙虎榜](docs/screenshots/03_sentiment_rotation.png)

### 4. 五大 RPG 交易职业转职 · 六维属性加点 & 实时风控推导
![五大RPG交易职业流派](docs/screenshots/04_rpg_classes.png)

---

## v0.7.0 核心亮点

1. **DeepSeek (DSH) 原生插件 · 零第三方依赖即插即用**
   - 后端与前端插件全部基于 Python 3.10+ / Node.js 20+ 原生标准库，无需 `pip install` 第三方包或 `npm install`；
   - **独立数据目录隔离**：所有持仓、风格、触发器与日志保存在 `~/.dsh/auto-trade-data/`，升级插件不丢数据；
   - **蓝绿热更新 + 本地 ZIP 升级/一键回滚 + DSH 更新防护盾**（`install-to-dsh.bat` / `dsh-auto-trade-guard`），防止 DSH 本体升级时误清插件注册。
2. **全市场分页行情 + 日/周/月 K 线 + 放大镜十字光标**
   - 支持全 A 股（主板 / 科创 / 创业 / 北交所 30cm / ST / ETF）实时分页、搜索与板块筛选；
   - 支持 **分时 / 日 K / 周 K / 月 K** 一键切换，自带 **2.2× 放大镜、X/Y 轴日期与价格浮标、滚轮缩放与拖拽**，设置面板可自由开关 **MA5 / MA10 / MA20 / MA60** 均线。
3. **个股基本面 + A 股情绪周期 / 资金轮动 / 龙虎榜**
   - 个股区域集成核心基本面指标（PE / PB / ROE / 营收与净利同比 / 资产负债率等），专有名词带 `?` 通俗释义（双语 ELI5）；
   - 「**资金与情绪**」独立面板实时呈现全市场涨停/炸板/跌停情绪周期、连板天梯、行业/概念资金净流入轮动、股吧人气热榜与龙虎榜净买席位。
4. **五大 RPG 交易职业流派 + 同区间 A/B 历史回测**
   - 内置 **狂战士 / 狙击手 / 圣骑士 / 铁卫士 / 大魔导** 五套预设流派一键丝滑切换与六维属性自由加点（`ATK / SPD / DEF / CRIT / AGI / WIS`），在同一历史区间横向 PK 收益、回撤、胜率与超额 Alpha。
5. **标准 MCP Server + 硬风控护栏 + 白天/暗色双主题**
   - 一行启动 **`dsh-trade mcp`**（标准 JSON-RPC 2.0 over stdio），向 DeepSeek / DSH / Claude / Cursor 暴露强类型交易分析工具与统一审计流；
   - 全局 `TRADE_STOP` 急停与显式确认恢复、SQLite 单意图单次派发（`unknown` 永不重放）、外置休市日历、标准环回模拟盘端口契约（[`docs/BROKER_PORT_SPEC.md`](docs/BROKER_PORT_SPEC.md)）。

---

## 整体架构

```mermaid
flowchart TD
    DSH["DeepSeek / DSH Agent (读取 SKILL.md)"] -->|Stdio JSON-RPC 2.0| MCP["dsh-trade mcp"]
    User["人工盯盘 / 复盘"] --> UI["双主题可视化工作台 (v0.7.0 Web UI)"]
    User --> CLI["统一命令行 (dsh-trade CLI)"]

    MCP --> Bridge["可观测闭环 (dsh_bridge.py)<br/>tool-audit · triggers · Markdown 复盘"]
    UI --> Bridge
    CLI --> Bridge

    MCP --> Exec["硬护栏执行控制面 (execution.py + guardrails.py + store.py)"]
    CLI --> Exec
    UI --> Market["全市场行情 / 月K放大镜 / 基本面 / 情绪轮动与龙虎榜"]
    UI --> Sim["历史回测 / 五流派 A/B 对比 (history_sim.py + style_rpg.py)"]

    Exec --> B1["builtin_history / local_paper"]
    Exec --> B2["port_http (仅环回 127.0.0.1:PORT 契约)"]
```

---

## 快速上手

### 方式 A：下载 Release ZIP 一键装入 DeepSeek Harness (DSH)（推荐）

1. 前往 [Releases](https://github.com/Fatfish6657/dsh-plugin-auto-trade/releases/latest) 下载 `dsh-plugin-auto-trade-0.7.0.zip` 并解压。
2. Windows 直接双击 **`install-to-dsh.bat`**，或在终端运行：
   ```powershell
   node bin/install-to-dsh.mjs
   ```
3. 重启 DSH 即可在左侧看到插件入口；也可直接双击 **`start-ui.bat`** 独立浏览器打开。

### 方式 B：源码克隆本地开发（Python 3.10+）

```powershell
git clone https://github.com/Fatfish6657/dsh-plugin-auto-trade.git
cd dsh-plugin-auto-trade
pip install -e . --no-deps
dsh-trade ui --port 8765
```

### 方式 C：接入 MCP 客户端（DeepSeek / DSH / Claude / Cursor）

将 [`configs/mcp.example.json`](configs/mcp.example.json) 中的片段填入你的 MCP 客户端配置，并把根目录的 [`SKILL.md`](SKILL.md) 放入工作区技能目录：

```json
{
  "mcpServers": {
    "dsh-auto-trade": {
      "command": "dsh-trade",
      "args": ["mcp"]
    }
  }
}
```

---

## 常用命令速查

| 命令 | 作用 | 是否涉及下单 |
|---|---|---|
| `dsh-trade ui --port 8765` | 启动本地可视化工作台（行情 / 月K放大镜 / 情绪轮动 / A/B 回测 / RPG职业） | 否 |
| `dsh-trade mcp` | 启动零依赖标准 MCP Server（自动写入审计流） | 按工具权限 |
| `dsh-trade doctor [--network]` | 一键诊断 Python、权限、急停、授权书、日历、端口与公开行情连通性 | 否 |
| `dsh-trade brief --universe --fast` | 快扫观察池并按动量得分倒序排名 | 否（只读） |
| `dsh-trade triggers list / add / events / ack` | 管理条件告警触发器与待处理告警事件流 | 否 |
| `dsh-trade audit --limit 30` | 查看 CLI / MCP / UI 统一工具调用审计流 | 否 |
| `dsh-trade review` | 一键导出标准化 Markdown 收盘复盘报告 | 否 |
| `dsh-trade stop --reason "manual"` | 一键写 `TRADE_STOP` 急停，阻断 CLI/MCP/UI 所有派单 | 否 |
| `dsh-trade resume --confirm` | 显式确认解除急停 | 否 |

---

## 运行离线回归测试

```powershell
python -m unittest discover -s tests -v
```

全部 **118 项** 离线单测（护栏、MCP JSON-RPC 2.0、触发器、审计流、环回端口适配器、五流派 A/B 回测、日/周/月 K 线、基本面与情绪解析及本地 HTTP 工作台）均为**纯 Python 标准库离线运行**，无需任何第三方依赖，也不发任何外部真实委托。

---

## 开源许可与致谢

- 本项目采用 **MIT License** 开源（见 [`LICENSE`](LICENSE)）。
- 公开数据合规说明与第三方致谢详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
