/**
 * dsh-plugin-auto-trade —— 浏览器半侧（手写 __ModuleLoader__ bundle，无需前端构建步骤）。
 *
 * 原生挂载到 DeepSeek Harness 界面内部：
 * 1. 左侧主栏 `sidebar.panellist` 注册「盯盘工作台」入口（与「定时任务」同级）；
 * 2. 主画布 `main` (key: 'auto-trade') 渲染全屏同源内嵌终端（/api/auto-trade/app/），
 *    直接在 DSH 窗口内实时盯盘、看分时/日K/周K/MACD/RSI/KDJ/五档盘口与真实历史回放；
 * 3. 设置页 `settings.section` 附带一个极简状态与快捷跳转页。
 */

window.__ModuleLoader__.load({
  id: 'dsh-plugin-auto-trade',
  factory: function (require) {
    var module = { exports: {} }
    var exports = module.exports

    var React = require('react')
    var h = React.createElement
    var Component = React.Component
    var useEffect = React.useEffect
    var useRef = React.useRef
    var useState = React.useState

    var PANEL_ID = 'auto-trade'
    var APP_URL = '/api/auto-trade/app/'
    var HEALTH_URL = '/api/auto-trade/bridge-health'

    function CandlestickIcon(props) {
      var size = (props && props.size) || 16
      return h(
        'svg',
        {
          width: size,
          height: size,
          viewBox: '0 0 24 24',
          fill: 'none',
          stroke: 'currentColor',
          strokeWidth: 1.8,
          strokeLinecap: 'round',
          strokeLinejoin: 'round',
          style: { display: 'block' },
        },
        [
          h('path', { key: 'l1', d: 'M7 4v3m0 8v5' }),
          h('rect', { key: 'r1', x: 5, y: 7, width: 4, height: 8, rx: 1 }),
          h('path', { key: 'l2', d: 'M17 3v5m0 9v4' }),
          h('rect', { key: 'r2', x: 15, y: 8, width: 4, height: 9, rx: 1 }),
        ],
      )
    }

    function detectHostTheme() {
      try {
        var root = document.documentElement
        var attr = (root.getAttribute('data-theme') || root.className || '').toLowerCase()
        if (attr.indexOf('light') !== -1) return 'light'
        if (attr.indexOf('dark') !== -1) return 'dark'
        var bg = window.getComputedStyle(document.body).backgroundColor || ''
        var m = bg.match(/\d+/g)
        if (m && m.length >= 3) {
          var lum = 0.299 * Number(m[0]) + 0.587 * Number(m[1]) + 0.114 * Number(m[2])
          return lum > 140 ? 'light' : 'dark'
        }
      } catch (e) {
        // fallback dark
      }
      return 'dark'
    }

    class TradeErrorBoundary extends Component {
      constructor(props) {
        super(props)
        this.state = { error: null }
      }
      static getDerivedStateFromError(error) {
        return { error: error }
      }
      render() {
        if (this.state.error) {
          return h(
            'div',
            { style: { padding: 24, color: '#f23645', fontFamily: 'monospace' } },
            '盯盘工作台渲染异常：' + String(this.state.error && this.state.error.message ? this.state.error.message : this.state.error),
          )
        }
        return this.props.children
      }
    }

    function AutoTradeMainPanel() {
      var iframeRef = useRef(null)
      var _st = useState(false)
      var loaded = _st[0]
      var setLoaded = _st[1]

      useEffect(function () {
        var sendTheme = function () {
          try {
            var win = iframeRef.current && iframeRef.current.contentWindow
            if (win) win.postMessage({ type: 'dsh-theme', theme: detectHostTheme() }, '*')
          } catch (e) {
            // ignore
          }
        }
        var obs = new MutationObserver(sendTheme)
        obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'data-theme', 'style'] })
        return function () { obs.disconnect() }
      }, [])

      return h(
        'div',
        {
          style: {
            position: 'relative',
            width: '100%',
            height: '100%',
            minHeight: 'calc(100vh - 48px)',
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
            background: '#0b0c0f',
          },
        },
        [
          !loaded
            ? h(
                'div',
                {
                  key: 'loading',
                  style: {
                    position: 'absolute',
                    inset: 0,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: '#9aa2b1',
                    fontSize: 13,
                    pointerEvents: 'none',
                  },
                },
                '正在连接 DSH 盯盘工作台（首次加载拉取实时行情）…',
              )
            : null,
          h('iframe', {
            key: 'frame',
            ref: iframeRef,
            src: APP_URL,
            title: 'DSH 专业盯盘与技术分析工作台',
            onLoad: function () { setLoaded(true) },
            style: {
              width: '100%',
              height: '100%',
              flex: '1 1 auto',
              border: '0',
              display: 'block',
            },
          }),
        ],
      )
    }

    function AutoTradeSettingsSection(props) {
      var _h = useState(null)
      var health = _h[0]
      var setHealth = _h[1]
      var _msg = useState('')
      var actionMsg = _msg[0]
      var setActionMsg = _msg[1]

      var loadHealth = function () {
        fetch(HEALTH_URL, { cache: 'no-store' })
          .then(function (r) { return r.json() })
          .then(setHealth)
          .catch(function (err) { setHealth({ ok: false, error: String(err) }) })
      }
      useEffect(loadHealth, [])

      var doReload = function () {
        setActionMsg('正在执行蓝绿热重启后端…')
        fetch('/api/auto-trade/updater/reload-backend', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })
          .then(function (r) { return r.json() })
          .then(function (d) { setActionMsg(d.ok ? '✅ 后端热重启成功（端口 ' + d.port + '）' : '❌ ' + (d.error || 'failed')); loadHealth() })
          .catch(function (e) { setActionMsg('❌ ' + String(e)) })
      }
      var doGuard = function () {
        setActionMsg('正在巡检并加固 DSH profile 挂载…')
        fetch('/api/auto-trade/updater/guard-repair', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ repair: true }) })
          .then(function (r) { return r.json() })
          .then(function (d) { setActionMsg(d.ok ? '🛡️ ' + (d.summary || '挂载完好') : '⚠️ ' + (d.error || 'check_failed')) })
          .catch(function (e) { setActionMsg('❌ ' + String(e)) })
      }

      var ver = (health && health.version) ? ('v' + health.version) : 'v0.7.0'
      var btnStyle = {
        padding: '6px 12px',
        borderRadius: 6,
        border: '1px solid currentColor',
        background: 'transparent',
        color: 'inherit',
        cursor: 'pointer',
        fontWeight: 600,
        fontSize: 12,
      }

      return h(
        'div',
        { style: { padding: '8px 4px', display: 'flex', flexDirection: 'column', gap: 12, fontSize: 13 } },
        [
          h('div', { key: 't', style: { fontSize: 15, fontWeight: 700 } }, 'DSH 专业盯盘与技术分析插件（' + ver + '）'),
          h(
            'div',
            { key: 'desc', style: { opacity: 0.78, lineHeight: 1.6 } },
            '已在 DSH 左侧导航栏挂载「盯盘工作台」全屏主面板：零第三方依赖、数据独立隔离、支持全市场分页 / 分时日周月K / 放大镜 / 个股基本面 / 资金轮动与龙虎榜 / 免重启蓝绿热更新与更新防护盾。',
          ),
          h(
            'pre',
            {
              key: 'st',
              style: {
                padding: 12,
                borderRadius: 8,
                background: 'rgba(127,127,127,0.1)',
                fontSize: 12,
                overflowX: 'auto',
              },
            },
            health ? JSON.stringify(health, null, 2) : '正在探测宿主桥接状态…',
          ),
          actionMsg ? h('div', { key: 'amsg', style: { fontSize: 12, opacity: 0.9 } }, actionMsg) : null,
          h('div', { key: 'acts', style: { display: 'flex', gap: 8, flexWrap: 'wrap' } }, [
            props && typeof props.openPanel === 'function'
              ? h('button', { key: 'open', type: 'button', onClick: props.openPanel, style: btnStyle }, '打开「盯盘工作台」')
              : null,
            h('button', { key: 'rl', type: 'button', onClick: doReload, style: btnStyle }, '🔄 蓝绿热重启后端'),
            h('button', { key: 'gd', type: 'button', onClick: doGuard, style: btnStyle }, '🛡️ 检测/修复 DSH 挂载'),
          ]),
        ],
      )
    }

    function apply(ctx) {
      // 1. Mount full-screen main panel inside DSH
      ctx.slots.inject('main', function () {
        return ctx.slots.register(
          {
            name: 'main',
            key: PANEL_ID,
          },
          function () {
            return h(TradeErrorBoundary, null, h(AutoTradeMainPanel, null))
          },
        )
      })

      // 2. Register top-level sidebar entry right alongside built-in panels
      ctx.slots.inject('sidebar.panellist', function () {
        return ctx.slots.register(
          {
            name: 'sidebar.panellist',
            id: PANEL_ID,
            order: 25,
            label: function () { return '盯盘工作台' },
          },
          CandlestickIcon,
        )
      })

      // 3. Register compact diagnostics & shortcut inside Settings
      ctx.slots.inject('settings.section', function () {
        return ctx.slots.register(
          {
            name: 'settings.section',
            id: PANEL_ID,
            order: 48,
            label: function () { return '盯盘插件' },
          },
          function () {
            var openPanel = function () {
              try {
                if (ctx.layout && typeof ctx.layout.selectPanel === 'function') {
                  ctx.layout.selectPanel(PANEL_ID)
                }
              } catch (e) {
                // ignore
              }
            }
            return h(TradeErrorBoundary, null, h(AutoTradeSettingsSection, { openPanel: openPanel }))
          },
        )
      })
    }

    module.exports = {
      name: PANEL_ID,
      inject: ['slots'],
      apply: apply,
    }
    return module.exports
  },
})
