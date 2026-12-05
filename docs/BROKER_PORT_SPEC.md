# 模拟盘外部端口接入规范（Broker Port Contract）

> **原则声明**：`dsh-auto-trade` **只提供策略控制面、安全护栏、历史回测、本地纸面仓与标准 HTTP 端口契约**；不内置、不绑定、也不提供任何第三方券商客户端或网页自动化脚本。

---

## 一、标准端口接入方式

在 `runtime/entry-config.local.json`（或可视化控制台「入口配置」页）中选择 **`port_http`**，仅填写环回监听端口（默认 `127.0.0.1:9000`）：

```json
{
  "mode": "port_http",
  "host": "127.0.0.1",
  "port": 9000,
  "timeout_s": 8.0
}
```

你的任意外部模拟盘适配服务只需按下方 6 个 JSON 接口暴露在同一环回端口，即可无缝接入本插件的 CLI、MCP Server、风控急停与可视化控制台：

| 接口 | 方法 | 返回 JSON 示例 |
|---|---|---|
| `/health` | `GET` | `{"ok": true, "simulated": true, "session_alive": true, "account": "sim-01"}` |
| `/account` | `GET` | `{"ok": true, "simulated": true, "account": {"total_assets": 1000000, "cash": 500000, "market_value": 500000}, "positions": [...]}` |
| `/orders` | `GET` | `{"ok": true, "orders": [...]}` |
| `/deals` | `GET` | `{"ok": true, "deals": [...]}` |
| `/order` | `POST` | 请求：`{"side":"buy","code":"588000","quantity":1000,"note":"...","dry_run":true}`<br>返回：`{"ok": true, "order_id": "SIM123456"}` 或 `{"ok": false, "not_dispatched": true, "error": "..."}` |
| `/cancel` | `POST` | 请求：`{"order_id":"SIM123456","dry_run":true}`<br>返回：`{"ok": true, "order_id": "SIM123456"}` |

---

## 二、常见外部接入路线推荐（仅方向建议，需自行部署）

1. **轻量本地模拟撮合服务**：用 FastAPI / Flask 起一个监听 `127.0.0.1:9000` 的本地撮合器，对接你偏好的历史/实时行情源或自有模拟盘数据库。
2. **第三方开源模拟盘 MCP 包装层**：如果你本机已有自己部署的开源模拟盘 MCP / 浏览器自动化工具（例如社区 MIT 模拟盘项目），只需在其外侧套一层 50 行的本地 HTTP 转发器映射到上述 6 个端点，并在服务端自行实现账户固定 Pin 与会话验活即可。
3. **零外部接入（推荐直接用内置）**：直接选用本插件自带的 **`builtin_history`（历史模拟回测盘）** 或 **`local_paper`（本地实时纸面仓）**，无需部署任何外部服务即可体验完整闭环。

---

## 三、端口安全约束

- `PortBroker` 强制要求 `host` 必须为本机环回地址（`127.0.0.1` / `localhost`），禁止将交易控制端口直接暴露到公网。
- 当 `/order` 返回超时或缺少 `not_dispatched: true` 证明时，上层控制面一律记为 `unknown` 冻结后续派发，绝不自动重放。
