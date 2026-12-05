/* ==========================================================================
   DSH Pro Terminal v0.6.0 — Frontend Controller (Zero Dependencies)
   Features:
   - Sharp Tonghuashun/Eastmoney Pro Dark & Day Dual Theme
   - Bilingual Terms (Professional Term + 5-Year-Old ELI5 Plain Translation)
   - Risk Alert Banners + 3-Second ELI5 Summary + Beginner Chart Overlays
   - Interactive Glossary Modal + 4-Step Beginner Spotlight Tour
   - Performance: AbortController race-guard, rAF crosshair, smooth sliders, off-market power save
   ========================================================================== */

(() => {
  "use strict";

  const BASE = window.location.pathname.replace(/\/(app\/?)?$/, "");
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[m]));

  const MOOD_IMG = {
    idle: "./assets/mascot_idle.jpg",
    profit: "./assets/mascot_profit.jpg",
    panic: "./assets/mascot_panic.jpg",
    scan: "./assets/mascot_scan.jpg",
    stop: "./assets/mascot_stop.jpg",
  };

  /* -------------------- DaFeiYu ELI5 Beginner Dictionary -------------------- */
  const ELI5 = {
    g1: {
      title: "G1 市场宽度（大盘水温表）",
      img: "./assets/mascot_scan.jpg",
      body: "肥鱼教你一秒看大盘天气！它把全市场上涨家数除以大跌家数：比值 ≥ 0.60 是『FULL_ATTACK 晴天顺风』；0.35~0.60 是『精选模式』只看前排；小于 0.35 就是『DEFENSIVE 冰点风暴』，先缩回海里躲避，别硬冲！",
    },
    breadth: {
      title: "全市场个股涨跌家数 & 涨跌停对比",
      img: "./assets/mascot_scan.jpg",
      body: "看大盘不能光看指数，有时权重股撑着指数红了，底下 4000 家小票却在普跌！这里直接统计沪+深+北全部 5000 多只 A 股的真实上涨家数 vs 下跌家数，还有涨停板和跌停板数量对比，一眼看穿今天到底是真普涨还是冰点杀跌。",
    },
    buzz: {
      title: "股吧纯话题讨论度热榜（日/周/月/年）",
      img: "./assets/mascot_profit.jpg",
      body: "大肥鱼帮你去东方财富股吧吃瓜统计啦！日榜看今天此刻谁刷屏最猛；周榜/月榜/年榜把过去 7 天、30 天、120 天每天的真实股吧排名全算一遍，看清谁是真正的『霸榜人气王』！友情提醒：讨论度极高代表散户情绪最嗨，往往波动巨大，别因为热闹就无脑追高哦～",
    },
    rank: {
      title: "Rank 排名 & 综合分（0–100）",
      img: "./assets/ind_bull.jpg",
      body: "这是大肥鱼按你选的『职业风格』给每只股票打的体检总分！综合看了站没站稳均线、离20天高点远不远、有没有放量、有没有发烧过热。分数越高、Rank越靠前（金银铜牌 #1 #2 #3），说明它当下越符合你的职业口味～注意：高分只是参考，不保证稳赚哦！",
    },
    ma: {
      title: "MA 均线（大家的平均成本线）",
      img: "./assets/ind_bull.jpg",
      body: "MA5 就是最近 5 天买这只票的人平均花多少钱，MA20 就是最近 20 天的平均成本。股价在均线上方 = 最近买的人都在赚钱，大家开心不容易砸盘（顺水冲浪）；股价掉到均线下方 = 上面全是亏钱想解套的人，每次涨上去都可能挨砸。",
    },
    boll: {
      title: "BOLL 布林带（股价的河道护栏）",
      img: "./assets/ind_range.jpg",
      body: "把它想象成一条河道：中间虚线是河中心（20日均线），上下两条虚线是河堤。95% 的时间股价都在河道里游；撞到上堤说明游太猛可能要歇口气，跌到下堤说明游太偏随时可能弹回河心。",
    },
    macd: {
      title: "MACD（股票的油门发动机）",
      img: "./assets/ind_bull.jpg",
      body: "不用背公式！你就看下面那些红柱子和绿柱子：黄线(DIF)从下往上穿过蓝线(DEA)叫『金叉』、冒红柱子，就像发动机猛踩油门往上冲；反过来掉绿柱子叫『死叉』，说明松油门泄劲了，多看少动。",
    },
    rsi: {
      title: "RSI（冷热温度计 0–100°）",
      img: "./assets/ind_overheat.jpg",
      body: "给股票量体温的小工具！75°以上说明最近涨太急『发烧过热』了，随时可能冷水降温，新手最容易在这时候追高挨套；30°以下说明跌太狠『冻成冰块』，可能有反抽；40°–70° 是最舒服的水温！",
    },
    kdj: {
      title: "KDJ（超灵敏短线转向灯）",
      img: "./assets/ind_overheat.jpg",
      body: "比 RSI 反应更快的短线转向灯！重点看紫色 J 线：J 线飙到 95 以上说明短线情绪太亢奋要防回踩；K 线低位上穿 D 线是短线拐头向上的小信号，但震荡市容易来回打脸，要配均线一起看。",
    },
    vr: {
      title: "量比（今天抢鱼的人多了几倍）",
      img: "./assets/mascot_profit.jpg",
      body: "拿『今天每分钟的成交量』除以『过去 5 天平均水平』。量比 = 1.0 表示平平淡淡；大于 1.5~2.0 说明鱼塘突然冲进一大堆大资金在抢筹（或激烈换手）；小于 0.7 说明大家都在岸边喝茶摸鱼观望。",
    },
    turnover: {
      title: "换手率（筹码换了多少手）",
      img: "./assets/ind_range.jpg",
      body: "今天全天买卖过一遍的股票占总流通盘的比例。低于 1% 说明很冷清；3%–12% 通常说明资金活跃、流动性好；如果突然飙到 25% 以上，说明筹码正在剧烈大换血，波动会非常刺激！",
    },
    pe: {
      title: "PE 市盈率（几年能回本）",
      img: "./assets/mascot_idle.jpg",
      body: "把公司当成一家奶茶店：市盈率 20 倍就是按它现在的赚钱速度，20 年赚回今天的买店钱。传统稳健行业 PE 通常偏低（10–25），高成长科技/芯片股大家看重未来爆发，PE 往往偏高甚至为负，不能单凭高低一刀切。",
    },
    orderbook: {
      title: "五档盘口（排队买鱼和卖鱼的人）",
      img: "./assets/mascot_scan.jpg",
      body: "上面绿色『卖1~卖5』是现在排队想卖出的报价和手数（1手=100股），下面红色『买1~买5』是排队想接盘的买家。如果买一买二挂着厚厚的红柱子托底，说明当下承接力强；卖盘压着大山就比较难一口气冲过去。",
    },
    rpg: {
      title: "MMORPG 职业与六维属性",
      img: "./assets/class_paladin.jpg",
      body: "不用去啃一堆枯燥参数表啦！选一个契合你性格的肥鱼职业（比如新手先选『圣骑士』攻守均衡，怕亏选『铁卫士』），系统会自动把 6 维属性翻译成具体的仓位上限、追高红线和止损纪律，并同步给 DSH 遵守。",
    },
    alpha: {
      title: "超额 Alpha（跑赢大盘多少）",
      img: "./assets/mascot_profit.jpg",
      body: "用来检验你是真厉害还是光靠大盘喝汤！比如大盘涨了 +2%，你的策略涨了 +6%，那超额 Alpha 就是 +4%（真本事）；反过来大盘跌 -5% 你只跌 -1%，Alpha 也是 +4%（很抗跌）。",
    },
    mdd: {
      title: "最大回撤（最痛的那一次腰斩/回吐）",
      img: "./assets/mascot_panic.jpg",
      body: "从你账户历史最高点跌到后面最低点，最多一共亏掉了百分之几。这个数越小说明心脏越舒服；别光看收益率高，如果最大回撤动不动 -30%，普通人半路早就扛不住割肉啦！",
    },
    stop: {
      title: "距硬止损余量（离逃生门还有多远）",
      img: "./assets/mascot_stop.jpg",
      body: "每笔持仓都有一条不可妥协的保命止损线（比如 -7%）。如果当前浮亏 -5%，那『距止损 +2pp』意思就是再跌 2 个百分点就会触发强制逃生，绝不死扛摊平把小亏拖成深套！",
    },
    t1: {
      title: "A 股 T+1 与 100 股整数倍",
      img: "./assets/mascot_idle.jpg",
      body: "A 股两条铁规矩：1）买入必须是 100 股（1手）的整数倍；2）今天刚买进来的股票当天不能卖，必须等到下一个交易日才能卖（T+1），所以冲动追高当天反悔是跑不掉的哦！",
    },
    board: {
      title: "板块前缀标签 & ST 风险警示（全 A 股均可搜可看）",
      img: "./assets/mascot_scan.jpg",
      body: "本终端不藏任何板块，全 A 股都能搜能看，并用彩色前缀帮你一眼区分规则：【沪/深主板】每天涨跌停 ±10%；【科创(688)/创(300)】涨跌停 ±20%（俗称20cm，波动翻倍）；【北(北交所 92/8/4开头)】涨跌停高达 ±30%（30cm最刺激）；【ST / *ST】代表公司触发财务或退市风险警示，主板涨跌停收窄为 ±5%，新手看热闹可以，碰之前一定要搞清基本面风险！",
    },
    trigger: {
      title: "条件告警触发器（DSH 哨兵）",
      img: "./assets/mascot_scan.jpg",
      body: "大肥鱼帮你盯梢的小铃铛！设好比如『中芯国际突破 135 元』或『综合分 ≥ 80』，行情一到立刻亮红点提醒你和 DSH 来复核。重点：它只响铃不替你偷下单，最终拍板权永远在你手里。",
    },
    intraday: {
      title: "分时图（Intraday · 今天一分钟一跳的心电图）",
      img: "./assets/mascot_scan.jpg",
      body: "记录今天上午 9:30 到下午 15:00 每分钟的价格变化！记住两条线：【蓝线】是此时此刻的最新成交价；【黄线（VWAP 均价）】是今天所有买这只票的人平均花多少钱。蓝线一直在黄线上方，说明今天买的人都在赚钱、多头占上风！",
    },
    kline: {
      title: "日K / 周K（K-Line · 红绿蜡烛图）",
      img: "./assets/ind_bull.jpg",
      body: "一根『蜡烛』代表一天（日K）或一周（周K）的战况！在 A 股记住【红涨绿跌】：红蜡烛 = 收盘比开盘贵（涨了）；绿蜡烛 = 收盘比开盘便宜（跌了）。蜡烛上下伸出来的细针叫『影线』，代表当天最高冲到过哪、最低掉到过哪。",
    },
    vol: {
      title: "VOL 成交量（今天买卖了多少手股票）",
      img: "./assets/mascot_profit.jpg",
      body: "下面的竖柱子越高，说明那天来市场抢货或逃跑的人越多！记住大肥鱼口诀：『上涨放量=真金白银推着涨；无量干涨=虚胖容易掉；高位放巨量收绿=大资金可能正在偷偷撤退』。",
    },
    amount: {
      title: "成交额（Turnover · 今天一共交易了多少钱）",
      img: "./assets/mascot_idle.jpg",
      body: "这只股票今天全天买卖一共花掉了多少亿人民币。成交额太小（比如全天只有几千万）说明很冷清，想卖时可能半天卖不掉；大资金主线票通常成交额在几亿到几十亿以上，流动性好进出顺畅。",
    },
    mv: {
      title: "总市值（Market Cap · 整家公司值多少钱）",
      img: "./assets/mascot_idle.jpg",
      body: "把整家公司所有股票全部买下来一共要花多少钱。1000 亿以上叫『大盘股/大象』（稳重但跑得慢）；50 亿以下叫『小盘股/小鱼』（灵活但颠簸大、容易暴涨暴跌）。",
    },
    sector_etf: {
      title: "行业 ETF（一篮子打包好的主题基金）",
      img: "./assets/mascot_scan.jpg",
      body: "比如『半导体 ETF』就是把几十家芯片龙头打包成一个菜篮子，免得你挑中个股踩雷。用 15 大行业 ETF 的涨跌一眼就能看清今天资金都在抱团炒哪个赛道！而且 ETF 没印花税，新手拿来练手比买冷门股稳得多。",
    },
    qfq: {
      title: "前复权（Forward Adjusted · 消除分红送股断层）",
      img: "./assets/mascot_idle.jpg",
      body: "公司分红或送股后股价会突然掉一截，如果不复权，K 线图会像断崖一样没法看均线。『前复权』是保持今天的真实价格不变，把历史旧价格按比例平滑对齐，这样回测和看技术指标才准确！",
    },
    calmar: {
      title: "收益回撤比（Calmar · 性价比打分）",
      img: "./assets/mascot_profit.jpg",
      body: "用『赚到的收益率』除以『最痛的最大回撤』。打个比方：甲赚 10% 但中途最惨亏过 20%（性价比 0.5）；乙赚 10% 中途最多只回撤 4%（性价比 2.5）。这个数越大，说明策略赚得越安稳、不吓人！",
    },
    winrate: {
      title: "卖单胜率（Win Rate · 卖出去赚钱的次数占比）",
      img: "./assets/mascot_profit.jpg",
      body: "所有已经卖掉平仓的交易里，有百分之多少是赚钱出来的。注意：高胜率不等于一定赚大钱（如果赚 10 次每次赚 1%，亏 1 次亏 20% 照样倒贴），所以要结合『盈亏比』和『硬止损』一起看！",
    },
    port_http: {
      title: "环回端口接入（port_http · 纯端口契约）",
      img: "./assets/mascot_scan.jpg",
      body: "本插件坚持干净中立，不内置、不绑定任何第三方券商客户端！如果你自己有合规的本地模拟盘服务，只要按 docs/BROKER_PORT_SPEC.md 在本机 127.0.0.1 开放一个 HTTP 端口，就能安全对接。",
    },
    audit: {
      title: "统一工具审计流（tool-audit.jsonl · 行车记录仪）",
      img: "./assets/mascot_scan.jpg",
      body: "就像汽车的行车记录仪！不管是你在界面（UI）点按钮、用命令行（CLI），还是 DSH 大模型调用工具（MCP），每一次操作、耗时和护栏是否拦截都会原原本本记在这里，绝不黑箱乱动。",
    },
    kill_switch: {
      title: "TRADE_STOP 全局急停开关（红色大闸）",
      img: "./assets/mascot_stop.jpg",
      body: "最高优先级的物理安全大闸！只要按下它，所有模拟下单、历史自动推进和 AI 策略执行都会立刻冻结拦截，直到你手动二次确认解除。遇到行情剧烈失控或想暂停实验时，一拍即停！",
    },
    pb: {
      title: "PB 市净率（股价是公司家底的几倍）",
      img: "./assets/mascot_idle.jpg",
      body: "把公司所有厂房设备现金减去欠款叫『净资产（家底）』。PB = 1.0 表示按家底原价买；PB < 1 叫『破净』（打折买资产，常见于银行/地产）；高科技/芯片股靠技术和品牌赚钱，PB 通常偏高（3~10倍）。",
    },
    roe: {
      title: "ROE 净资产收益率（本钱的生钱效率）",
      img: "./assets/mascot_profit.jpg",
      body: "巴菲特最爱的指标！老板投入 100 块净资产，一年能净赚回多少块？ROE 常年 ≥ 15% 说明公司像印钞机一样能打；低于 5% 说明赚钱比较费劲，甚至不如存理财。",
    },
    gross_margin: {
      title: "销售毛利率（卖一杯奶茶扣原料剩多少）",
      img: "./assets/ind_bull.jpg",
      body: "卖 100 块钱商品，扣除直接原材料和生产成本后剩下的利润比例。毛利率越高（如高端白酒 >75%、软件 >60%），说明产品有护城河、不怕打价格战；毛利率低于 15% 通常竞争很激烈。",
    },
    rev_yoy: {
      title: "营收同比增速（生意规模扩大了多少）",
      img: "./assets/ind_bull.jpg",
      body: "今年这一期卖出去的总收入，比去年同期涨了或跌了百分之几。正数越高说明公司越卖越火、抢占市场份额；连续负增长说明行业遇冷或产品不好卖了。",
    },
    profit_yoy: {
      title: "归母净利润同比增速（真正落袋的赚头变化）",
      img: "./assets/mascot_profit.jpg",
      body: "刨除所有成本、税费和少数股东之后，真正归上市公司股东的净利润比去年同期涨跌了多少。记住：『营收和利润一起正增长』最扎实，只靠卖房补贴出来的利润不可持续。",
    },
    debt_ratio: {
      title: "资产负债率（家里资产有多少是借来的）",
      img: "./assets/mascot_scan.jpg",
      body: "总负债 ÷ 总资产。普通制造业低于 60% 比较安全稳健；超过 75% 说明杠杆较高、一旦经济下行还债压力大（银行/保险/券商天生高负债，不适用这个标尺）。",
    },
    eps_bps: {
      title: "EPS 每股收益 & BPS 每股净资产",
      img: "./assets/mascot_idle.jpg",
      body: "EPS = 平均每一股股票今年替你赚了多少钱（负数代表公司在亏钱）；BPS = 平均每一股背后对应多少家底（净资产）。",
    },
    emotion_cycle: {
      title: "A 股情绪周期（冰点 → 修复 → 发酵 → 高潮 → 退潮）",
      img: "./assets/mascot_scan.jpg",
      body: "A 股短线资金是有情绪冷暖循环的！大肥鱼综合涨停数、跌停数、炸板率和昨涨停溢价帮你判断今天处于哪一格：【冰点】别伸手接刀；【修复/发酵】最舒服；【高潮】别追后排杂毛；【退潮】保护利润第一！",
    },
    zt_dt: {
      title: "涨停家数 vs 跌停家数",
      img: "./assets/ind_bull.jpg",
      body: "涨停越多代表短线资金越亢奋（通常 >60 家偏暖，>100 家火热）；跌停越多代表恐慌踩踏越重（跌停 >25 家时要高度防雷）。",
    },
    zb_rate: {
      title: "炸板率（封板失败被砸开的比例）",
      img: "./assets/ind_overheat.jpg",
      body: "今天盘中一度冲到涨停、但收盘前又被砸开没封住的股票占总冲击涨停数的比例。炸板率 < 25% 说明合力强；超过 35%~40% 说明资金分歧极大、打板容易当天吃大面！",
    },
    ladder: {
      title: "连板天梯（市场最高空间板）",
      img: "./assets/mascot_profit.jpg",
      body: "记录连续 2 天、3 天、4 天以上涨停的领涨龙头梯队。最高连板数（空间板）代表短线游资敢打多高：空间板越顺畅说明赚钱效应越好，若高标集体核按钮跌停则是退潮信号。",
    },
    yz_premium: {
      title: "昨涨停今日溢价（打板接力赚不赚钱）",
      img: "./assets/mascot_profit.jpg",
      body: "昨天涨停的所有股票，今天平均是涨还是跌？如果是正数（如 +2.5%），说明昨天买进去的人今天普遍吃肉，资金愿意继续接力；如果大负（如 -3%），说明接力就挨打，短线要防守！",
    },
    capital_rotation: {
      title: "主力资金轮动（行业 / 概念净流入排行）",
      img: "./assets/mascot_scan.jpg",
      body: "A 股常说『电风扇行情』——大资金每天在不同行业和概念之间来回切换。左侧红柱是大资金今天净买入最多的方向，右侧绿柱是撤退最多的方向，点龙头股可以直接跳去 K 线看走势！",
    },
    lhb: {
      title: "龙虎榜（交易所盘后揭秘谁在买、谁在卖）",
      img: "./assets/mascot_scan.jpg",
      body: "当某只股票当天涨跌幅偏离、换手率或振幅特别剧烈时，交易所盘后会公开买入前五和卖出前五的营业部席位：【机构专用】是公募/私募基金；【沪/深股通】是北向资金；【拉萨天团】多为散户集散地；其余知名营业部多为短线游资。",
    },
    hot_update: {
      title: "即插即用热更新 & DSH 更新防护盾",
      img: "./assets/class_guardian.jpg",
      body: "1）你的自选/职业/备忘/账本已独立存放在 ~/.dsh/auto-trade-data，升级插件代码永不丢数据；2）导入新版 .zip 会自动备份旧版并『蓝绿无中断热重启』后端，无需重启 DSH；3）若 DSH 升级覆盖了 profile 依赖，点『检测/修复』或双击独立恢复脚本 1 秒原地复活！",
    },
  };

  /* -------------------- Bilingual Label Formatters (Term + ELI5) -------------------- */
  const VERDICT_MAP = {
    STRONG_BUY: "STRONG_BUY · 强势看好",
    ALLOW: "ALLOW · 可以观察",
    WATCH: "WATCH · 先看看",
    BLOCK: "BLOCK · 红灯禁追",
  };
  const G1_MAP = {
    FULL_ATTACK: "FULL_ATTACK · ☀️晴天顺风",
    SELECTIVE_ATTACK: "SELECTIVE_ATTACK · ⛅多云精选",
    DEFENSIVE_BLOCK: "DEFENSIVE_BLOCK · 🌧️暴雨防雷",
    UNKNOWN: "UNKNOWN · 待检测",
  };
  const MOOD_MAP = {
    idle: "IDLE · 待命",
    profit: "PROFIT · 顺风",
    panic: "PANIC · 防雷",
    scan: "SCAN · 扫描中",
    stop: "STOP · 急停锁定",
  };
  const ERR_MAP = {
    stock_code_invalid: "请输入 6 位数字股票代码（如 688981 / 920002）",
    stock_code_unsupported_board: "暂不支持该号段代码（支持沪深主板/科创/创业/北交所/ETF）",
    trade_stop_present: "全局急停开关（TRADE_STOP）已锁住，请先点右上角红色按钮解锁",
    explicit_confirm_required: "解除急停需要明确确认",
    invalid_json: "返回数据格式异常，请稍后重试",
    insufficient_cash: "模拟账户可用现金不足，请减少股数",
    insufficient_shares: "可卖股数不足（注意 A 股 T+1：今天刚买的要明天才能卖）",
    t_plus_1_locked: "A 股 T+1 限制：今天买入的筹码明天才能卖出",
    shares_must_be_lot_100: "A 股买入必须是 100 股（1手）的整数倍",
    offline_only: "当前处于离线演示模式",
  };
  function friendlyError(msg) {
    const raw = String(msg || "未知错误");
    for (const [k, v] of Object.entries(ERR_MAP)) {
      if (raw.includes(k)) return `${v}（${k}）`;
    }
    return raw;
  }

  /* -------------------- Beginner Glossary (📖 肥鱼小词典) -------------------- */
  const GLOSSARY_ITEMS = [
    { term: "红涨绿跌", en: "A-Share Color Rule", img: "./assets/ind_bull.jpg", body: "中国 A 股用红色代表上涨赚钱、绿色代表下跌亏钱（和欧美股市正好相反）。", rule: "口诀：见红笑开心，见绿深呼吸！" },
    { term: "一手 = 100 股", en: "Lot Size", img: "./assets/mascot_idle.jpg", body: "买股票不能只买 1 股，最少买 1 手 = 100 股，而且必须是 100 的整数倍。比如 10 元的股票，买 1 手要 1000 元。", rule: "口诀：买单逢百凑整，量力先试 100 股。" },
    { term: "T+1 交易制度", en: "T+1 Settlement", img: "./assets/mascot_stop.jpg", body: "今天（T日）买进来的股票，今天不能反悔卖掉，必须等到下一个交易日（T+1）才能卖出。", rule: "口诀：买之前想三秒，冲动追高当天跑不掉！" },
    { term: "涨跌停板 ±10/20/30/5%", en: "Price Limit", img: "./assets/mascot_scan.jpg", body: "为了防止股价一天飞上天或归零，交易所设了每日涨跌天花板：沪深主板 ±10%、科创(688)/创业(300) ±20%、北交所(92/8/4) ±30%、主板 ST ±5%。", rule: "口诀：看前缀彩色标签，紫牌北交最刺激！" },
    { term: "K 线（蜡烛图）与影线", en: "OHLC Candlestick", img: "./assets/ind_bull.jpg", body: "一根蜡烛记录 4 个价：开盘价(O)、最高价(H)、最低价(L)、收盘价(C)。上下细线叫影线，长上影说明冲高被砸回，长下影说明跌下去被拉起。", rule: "口诀：实心大红柱最强，长上影要防冲高回落。" },
    { term: "MA 均线（平均成本）", en: "Moving Average", img: "./assets/ind_bull.jpg", body: "MA5/MA10/MA20 分别是最近 5/10/20 天买这只票的人的平均成本价。", rule: "口诀：股价站均线上顺水冲浪，掉水下逆流别硬刚。" },
    { term: "MACD（动量发动机）", en: "MACD (12,26,9)", img: "./assets/ind_bull.jpg", body: "看黄线(DIF)、蓝线(DEA)和红绿柱：黄线上穿蓝线冒红柱叫『金叉』加速；下穿变绿柱叫『死叉』泄劲。", rule: "口诀：红柱变长踩油门，绿柱拉长先刹车。" },
    { term: "RSI & KDJ（冷热温度计）", en: "Overbought / Oversold", img: "./assets/ind_overheat.jpg", body: "给股票量体温！RSI ≥ 75° 或 J ≥ 95 叫『超买发烧』容易降温；RSI ≤ 30° 或 J ≤ 10 叫『超卖冰点』跌过头了。", rule: "口诀：发烧不追山顶，冰点等止跌再看。" },
    { term: "量比 & 换手率", en: "Volume Ratio & Turnover", img: "./assets/mascot_profit.jpg", body: "量比看今天抢筹热度是平时几倍（>1.5 放量活跃）；换手率看全天筹码换了多少手（3%~12% 较健康，>25% 剧烈博弈）。", rule: "口诀：放量突破有底气，缩量阴跌没人理。" },
    { term: "五档盘口（买卖排队）", en: "5-Level Order Book", img: "./assets/mascot_scan.jpg", body: "卖1~卖5 是排队等卖的人，买1~买5 是排队等买的人，后面的数字单位是『手』（1手=100股）。", rule: "口诀：下方买单厚托底稳，上方卖单压山难冲。" },
    { term: "ST / *ST 风险警示", en: "Special Treatment", img: "./assets/mascot_panic.jpg", body: "公司连续亏损或经营触发异常会被戴帽：ST 代表其他风险警示，*ST 代表退市风险警示。", rule: "口诀：看到红底 ST 警徽，小白只围观不重仓！" },
    { term: "G1 市场宽度 & 股吧热榜", en: "Market Breadth & Buzz", img: "./assets/mascot_scan.jpg", body: "G1 看全市场 5000 多家股票是普涨还是普跌；股吧热榜看全网股民在聊谁。大盘下雨时，再牛的票也容易被带沟里。", rule: "口诀：先看大盘天气，再看个股体检，热点防见顶。" },
  ];

  /* -------------------- Interactive 4-Step Spotlight Tour -------------------- */
  const TOUR_STEPS = [
    {
      selector: ".panorama-grid",
      img: "./assets/mascot_scan.jpg",
      title: "第 1 步：先看大盘天气（晴天还是下雨）",
      body: "这里实时统计沪+深+北全部 5000 多只股票的涨跌家数和涨跌停对比！红色越多说明今天大盘顺风；如果绿油油一大片（暴雨防雷），大肥鱼会提醒你先缩回海里看戏～",
    },
    {
      selector: ".search-wrap",
      img: "./assets/mascot_idle.jpg",
      title: "第 2 步：搜全 A 股（北交所 / 科创 / ST 全都能搜）",
      body: "直接输入 6 位代码、中文简称或拼音（比如 688981、920002、ST），系统会自动贴上彩色板块前缀（紫牌北交 ±30%、金牌科创 ±20%、红牌 ST 警示），一眼分清波动风险！",
    },
    {
      selector: ".tech-panel",
      img: "./assets/ind_bull.jpg",
      title: "第 3 步：3 秒看懂 K 线与 4 张肥鱼体检卡",
      body: "看不懂专业图没关系！顶部有『肥鱼一句话体检结论』，图上默认帮你画好『近期天花板/地板』，下面 4 张 Q 版肥鱼卡片把均线/MACD/量比/温度全翻成了大白话！遇到任何不懂的字，点住小 ? 就能固定慢慢读。",
    },
    {
      selector: '[data-tab="classes"]',
      img: "./assets/class_paladin.jpg",
      title: "第 4 步：挑一只像你性格的大肥鱼职业！",
      body: "点『职业与风格』可以像玩 MMORPG 一样在 5 大肥鱼职业（狂战士/狙击手/圣骑士/铁卫士/大魔导）之间转职，还能去『真实历史回放』让 5 个职业用真历史数据同场 PK，零成本先练手！",
    },
  ];

  let S = null;
  let overview = null;
  let fullBoard = null;
  let fullSort = "score";
  let boardFilter = "all";      // all | main | kc | cyb | bj | st | etf | hi
  let marketPage = 1;
  let marketPageSize = 50;
  let buzzData = null;
  let buzzCache = {};           // period -> response payload
  let buzzPeriod = "day";       // day | week | month | year
  let sentimentData = null;
  let rotationKind = "industry";
  let fundCache = {};           // code -> fundamentals payload
  let liveQuotesMap = {};
  let selectedCode = "588000";
  let techPeriod = "daily";     // intraday | daily | weekly | monthly
  let techSource = "live";
  let techData = null;
  let techReqSeq = 0;
  let techAbortCtrl = null;
  let chartCfg = (() => {
    try {
      const raw = JSON.parse(localStorage.getItem("dsh_v7_chart_cfg") || "{}");
      return {
        showMa: raw.showMa !== false,
        ma5: raw.ma5 !== false,
        ma10: raw.ma10 !== false,
        ma20: raw.ma20 !== false,
        ma60: raw.ma60 !== false,
        showBoll: Boolean(raw.showBoll),
        showBeginnerLines: raw.showBeginnerLines !== false,
        showPosLines: raw.showPosLines !== false,
        magnifier: Boolean(raw.magnifier),
      };
    } catch {
      return { showMa: true, ma5: true, ma10: true, ma20: true, ma60: true, showBoll: false, showBeginnerLines: true, showPosLines: true, magnifier: false };
    }
  })();
  function saveChartCfg() {
    try { localStorage.setItem("dsh_v7_chart_cfg", JSON.stringify(chartCfg)); } catch { /* ignore */ }
  }
  let klineBarsCount = 60;
  let klineOffset = 0;          // Bars panned backward from right edge
  let subChart = "vol";
  let qlistMode = "full";       // full | watchlist | positions | universe
  let screenerBoard = "full";   // full | universe
  let activeTab = "monitor";
  let auditFilter = "ALL";
  let draftStats = null;
  let draftPreset = "paladin";
  let draftName = "圣骑士 · 攻守均衡流";
  let bootVersion = null;
  let refreshTimer = null;
  let playTimer = null;
  let eli5Pinned = false;
  let eli5HideTimer = null;
  let tourIdx = -1;
  let tourHighlightEl = null;

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 2800);
  }

  async function api(path, opts = {}) {
    const res = await fetch(BASE + path, {
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      ...opts,
    });
    const data = await res.json().catch(() => ({ ok: false, error: "invalid_json" }));
    if (!res.ok && data.ok !== true) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function fmt(n, d = 2) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "--";
    return Number(n).toLocaleString("zh-CN", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function signCls(v) {
    const n = Number(v || 0);
    return n > 0 ? "up" : (n < 0 ? "down" : "");
  }

  function applyTheme(t) {
    const theme = t === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("dsh_pro_theme", theme);
    $("btnDayNight").textContent = theme === "dark" ? "☀️ 白天" : "🌙 黑夜";
    if (techData) renderChart();
  }

  function setAssistant(mood, text) {
    const key = S?.stopped ? "stop" : (MOOD_IMG[mood] ? mood : "idle");
    const src = MOOD_IMG[key];
    $("topMascotImg").src = src;
    $("assistantImg").src = src;
    $("assistantMoodPill").textContent = MOOD_MAP[key] || key.toUpperCase();
    if (text) $("assistantSpeech").textContent = text;
  }

  /* -------------------- Floating ELI5 Popover (Hover with grace + Click to Pin) -------------------- */
  function showEli5(key, anchorEl, pin = false) {
    const item = ELI5[key];
    if (!item) return;
    clearTimeout(eli5HideTimer);
    if (pin) eli5Pinned = true;
    const pop = $("eli5Popover");
    $("eli5Img").src = item.img || "./assets/mascot_idle.jpg";
    $("eli5Title").textContent = item.title;
    $("eli5Body").textContent = item.body;
    $("eli5Sub").textContent = eli5Pinned ? "已固定阅读 · 点 ✕ 或按 Esc 关闭" : "专业术语 + 零基础大白话 · 点击 ? 可固定";
    $("eli5CloseBtn").classList.toggle("hidden", !eli5Pinned);
    pop.classList.toggle("is-pinned", eli5Pinned);
    pop.classList.remove("hidden");

    const r = anchorEl.getBoundingClientRect();
    const pw = 332, ph = pop.offsetHeight || 160;
    let left = r.left + r.width / 2 - pw / 2;
    let top = r.bottom + 8;
    if (left + pw > window.innerWidth - 10) left = window.innerWidth - pw - 10;
    if (left < 10) left = 10;
    if (top + ph > window.innerHeight - 10) top = Math.max(10, r.top - ph - 8);
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  function hideEli5(force = false) {
    clearTimeout(eli5HideTimer);
    if (eli5Pinned && !force) return;
    eli5Pinned = false;
    $("eli5Popover").classList.remove("is-pinned");
    $("eli5Popover").classList.add("hidden");
  }

  function scheduleHideEli5() {
    if (eli5Pinned) return;
    clearTimeout(eli5HideTimer);
    eli5HideTimer = setTimeout(() => hideEli5(false), 220);
  }

  /* -------------------- Glossary Modal & 4-Step Spotlight Tour -------------------- */
  function renderGlossary(q = "") {
    const kw = q.trim().toLowerCase();
    const rows = GLOSSARY_ITEMS.filter((g) => !kw || `${g.term} ${g.en} ${g.body} ${g.rule}`.toLowerCase().includes(kw));
    $("glossaryGrid").innerHTML = rows.length
      ? rows.map((g) => `
          <div class="gl-card">
            <div class="gl-head">
              <img src="${esc(g.img)}" loading="lazy" alt="${esc(g.term)}" />
              <div>
                <div class="gl-term">${esc(g.term)}</div>
                <div class="gl-sub">${esc(g.en)}</div>
              </div>
            </div>
            <div class="gl-body">${esc(g.body)}</div>
            <div class="gl-rule">${esc(g.rule)}</div>
          </div>
        `).join("")
      : `<div class="muted small" style="padding:16px">没有找到匹配的词条，换个关键词试试～</div>`;
  }

  function openGlossary() {
    $("glossaryModal").classList.remove("hidden");
    $("glossarySearch").value = "";
    renderGlossary("");
    $("glossarySearch").focus();
  }

  function clearTourHighlight() {
    if (tourHighlightEl) {
      tourHighlightEl.classList.remove("tour-highlight");
      tourHighlightEl = null;
    }
  }

  function endTour() {
    clearTourHighlight();
    tourIdx = -1;
    $("tourOverlay").classList.add("hidden");
    localStorage.setItem("dsh_v6_tour_done", "1");
  }

  function renderTourStep(idx) {
    clearTourHighlight();
    if (idx < 0 || idx >= TOUR_STEPS.length) { endTour(); return; }
    tourIdx = idx;
    switchTab("monitor");
    const step = TOUR_STEPS[idx];
    const target = document.querySelector(step.selector);
    if (target) {
      target.classList.add("tour-highlight");
      tourHighlightEl = target;
      try { target.scrollIntoView({ behavior: "smooth", block: "nearest" }); } catch { /* ignore */ }
    }
    $("tourImg").src = step.img;
    $("tourStepPill").textContent = `第 ${idx + 1} / ${TOUR_STEPS.length} 步`;
    $("tourTitle").textContent = step.title;
    $("tourBody").textContent = step.body;
    $("tourPrev").classList.toggle("hidden", idx === 0);
    $("tourNext").textContent = idx === TOUR_STEPS.length - 1 ? "🎉 开始盯盘！" : "下一步 →";
    $("tourOverlay").classList.remove("hidden");
  }

  /* -------------------- Client-Side Live RPG Risk Params Derivation -------------------- */
  function deriveParamsLocal(stats) {
    const s = stats || {};
    const g = (k, d = 6) => Math.max(1, Math.min(10, Number(s[k] ?? d)));
    const atk = g("aggression"), spd = g("momentum"), def = g("discipline"), crit = g("focus"), agi = g("agility"), wis = g("filter");
    const eqMin = Math.round((0.25 + atk * 0.06) * 100) / 100;
    const eqMax = Math.round(Math.min(0.98, eqMin + 0.14) * 100) / 100;
    const maxSingle = Math.min(0.38, Math.round((0.08 + atk * 0.015 + crit * 0.012) * 100) / 100);
    const maxEtf = Math.min(0.45, Math.round((maxSingle + 0.05) * 100) / 100);
    const maxHoldings = Math.max(2, Math.min(9, 10 - Math.round(crit * 0.65)));
    const chase10 = Math.round((3.5 + spd * 0.5) * 10) / 10;
    const chase20 = Math.round((6.0 + spd * 0.75) * 10) / 10;
    const stopStock = Math.round(-(11.5 - def * 0.75) * 10) / 10;
    const stop20 = Math.round(stopStock * 1.35 * 10) / 10;
    const stopEtf = Math.round(stopStock * 0.85 * 10) / 10;
    const g1Full = Math.round((0.42 + wis * 0.045) * 100) / 100;
    const g1Block = Math.round((0.18 + wis * 0.028) * 100) / 100;
    const maxOrders = Math.max(3, Math.min(12, 2 + agi));
    return {
      target_equity_band: [eqMin, eqMax],
      hard_stop_stock_pct: stopStock,
      hard_stop_20cm_pct: stop20,
      hard_stop_etf_pct: stopEtf,
      max_single_position: maxSingle,
      max_etf_position: maxEtf,
      chase_cap_10cm: chase10,
      chase_cap_20cm: chase20,
      g1_block_ratio: g1Block,
      g1_full_ratio: g1Full,
      max_holdings: maxHoldings,
      max_orders_per_day: maxOrders,
    };
  }

  function renderDerivedParams(stats) {
    const p = deriveParamsLocal(stats || S?.profile?.stats);
    $("derivedParamsBox").innerHTML = [
      ["目标仓位带", `${Math.round(p.target_equity_band[0] * 100)}% ~ ${Math.round(p.target_equity_band[1] * 100)}%`],
      ["主板 / 20cm / ETF 止损", `${p.hard_stop_stock_pct}% / ${p.hard_stop_20cm_pct}% / ${p.hard_stop_etf_pct}%`],
      ["单票 / 宽基上限", `${Math.round(p.max_single_position * 100)}% / ${Math.round(p.max_etf_position * 100)}%`],
      ["追高硬线 (10cm/20cm)", `+${p.chase_cap_10cm}% / +${p.chase_cap_20cm}%`],
      ["G1 宽度门控", `禁买<${p.g1_block_ratio} · 满仓≥${p.g1_full_ratio}`],
      ["持仓上限 / 日单上限", `${p.max_holdings} 只 · ${p.max_orders_per_day} 笔/日`],
    ].map(([k, v]) => `<div class="pbox"><span class="muted">${k}</span><b>${v}</b></div>`).join("");
  }

  /* -------------------- Data Loading (with Race-Guard & Force Cache Bypass) -------------------- */
  async function loadAll(refreshMarket = true, force = false) {
    try {
      S = await api("/api/state");
      if (!selectedCode && S.watchlist?.length) selectedCode = S.watchlist[0].code;
      renderState();
      if (refreshMarket) {
        await Promise.allSettled([
          loadOverview(force),
          loadFullBoard(force),
          loadQuotes(force),
          loadTech(selectedCode),
        ]);
      }
      setupAutoRefresh();
    } catch (err) {
      toast(`加载失败：${friendlyError(err.message)}`);
    }
  }

  async function loadOverview(force = false) {
    try {
      const ov = await api(`/api/market/overview${force ? "?force=1" : ""}`);
      if (ov && ov.ok) {
        overview = ov;
        renderPanorama();
        renderSectors();
      }
    } catch { /* ignore */ }
  }

  async function loadFullBoard(force = false) {
    try {
      const fb = await api(
        `/api/market/board?sort=${encodeURIComponent(fullSort)}&board=${encodeURIComponent(boardFilter)}&page=${marketPage}&page_size=${marketPageSize}${force ? "&force=1" : ""}`,
      );
      if (fb && fb.ok) {
        fullBoard = fb;
        (fb.items || []).forEach((it) => { liveQuotesMap[it.code] = { ...(liveQuotesMap[it.code] || {}), ...it }; });
        renderQuoteList();
        renderScreenerTable();
        updateSelectedRankPill();
      }
    } catch { /* ignore */ }
  }

  async function loadFundamentals(code, force = false) {
    if (!code) return;
    if (!force && fundCache[code]) {
      renderFundamentals(fundCache[code]);
      return;
    }
    $("fundPeriodBadge").textContent = "加载财报中…";
    try {
      const res = await api(`/api/fundamentals?code=${encodeURIComponent(code)}${force ? "&force=1" : ""}`);
      if (res && res.ok) {
        fundCache[code] = res;
        if (selectedCode === code) renderFundamentals(res);
      } else {
        $("fundPeriodBadge").textContent = "暂无公开财报";
      }
    } catch {
      if (selectedCode === code) $("fundPeriodBadge").textContent = "财报暂不可用";
    }
  }

  function renderFundamentals(f) {
    if (!f || !f.ok) return;
    const m = f.metrics || {};
    $("fundPeriodBadge").textContent = `${f.industry || "--"} · ${m.report_period || "--"}`;
    const v = f.verdict || {};
    const fmtPct = (x) => (x === null || x === undefined ? "--" : `${Number(x) >= 0 ? "+" : ""}${fmt(x, 2)}%`);
    const fmtVal = (x, suf = "") => (x === null || x === undefined ? "--" : `${fmt(x, 2)}${suf}`);
    $("fundamentalsBox").innerHTML = `
      <div class="fund-top">
        <div>
          <b>${esc(f.org_name || f.name || f.code)}</b>
          <span class="chip-pill">${esc(f.industry || "A股")}</span>
          <span class="muted small">${esc(f.province || "")}</span>
        </div>
        <span class="fund-verdict tone-${esc(v.tone || "flat")}">${esc(v.tag || "体检")}</span>
      </div>
      <div class="fund-profile">${esc(f.profile || "")} ${v.text ? `<b style="color:var(--ink)">｜🐟 肥鱼点评：${esc(v.text)}</b>` : ""}</div>
      ${f.is_etf ? "" : `
        <div class="fund-grid">
          <div class="fkpi"><span>市盈率 PE<button type="button" class="qmark" data-eli5="pe">?</button></span><b>${fmtVal(m.pe, "x")}</b></div>
          <div class="fkpi"><span>市净率 PB<button type="button" class="qmark" data-eli5="pb">?</button></span><b>${fmtVal(m.pb, "x")}</b></div>
          <div class="fkpi"><span>净资产收益率 ROE<button type="button" class="qmark" data-eli5="roe">?</button></span><b class="${Number(m.roe || 0) >= 10 ? "up" : ""}">${fmtVal(m.roe, "%")}</b></div>
          <div class="fkpi"><span>销售毛利率<button type="button" class="qmark" data-eli5="gross_margin">?</button></span><b>${fmtVal(m.gross_margin, "%")}</b></div>
          <div class="fkpi"><span>营收同比增速<button type="button" class="qmark" data-eli5="rev_yoy">?</button></span><b class="${signCls(m.rev_yoy)}">${fmtPct(m.rev_yoy)}</b></div>
          <div class="fkpi"><span>净利润同比<button type="button" class="qmark" data-eli5="profit_yoy">?</button></span><b class="${signCls(m.profit_yoy)}">${fmtPct(m.profit_yoy)}</b></div>
          <div class="fkpi"><span>资产负债率<button type="button" class="qmark" data-eli5="debt_ratio">?</button></span><b class="${Number(m.debt_ratio || 0) >= 75 ? "down" : ""}">${fmtVal(m.debt_ratio, "%")}</b></div>
          <div class="fkpi"><span>EPS / 每股净资产<button type="button" class="qmark" data-eli5="eps_bps">?</button></span><b>${m.eps ?? "--"} / ${m.bps ?? "--"}</b></div>
        </div>
      `}
    `;
  }

  async function loadSentiment(kind = rotationKind, force = false) {
    rotationKind = kind;
    $("sentDateBadge").textContent = "拉取真实情绪与龙虎榜…";
    try {
      const res = await api(`/api/sentiment?kind=${encodeURIComponent(rotationKind)}${force ? "&force=1" : ""}`);
      if (res && res.ok) {
        sentimentData = res;
        renderSentimentTab();
      } else {
        $("sentDateBadge").textContent = "情绪数据暂不可用";
      }
    } catch (err) {
      $("sentDateBadge").textContent = `加载失败：${friendlyError(err.message)}`;
    }
  }

  function renderSentimentTab() {
    const d = sentimentData;
    if (!d) return;
    const s = d.sentiment || {};
    const st = s.stats || {};
    const stage = s.stage || {};
    $("sentDateBadge").textContent = `交易日 ${s.trade_date || "--"} · 更新 ${d.as_of || "--"} (${d.elapsed_s ?? 0}s)`;
    $("sentStageImg").src = stage.sprite || "./assets/ind_range.jpg";
    $("sentStageLabel").textContent = stage.label || "情绪评估中";
    $("sentScorePill").textContent = `温度 ${s.emotion_score ?? "--"} 分`;
    $("sentStageAdvice").textContent = stage.advice || "";

    $("skZt").textContent = st.zt_count ?? "--";
    $("skDt").textContent = st.dt_count ?? "--";
    $("skZbRate").textContent = st.zb_rate_pct !== undefined ? `${st.zb_rate_pct}% (${st.zb_count ?? 0}家)` : "--";
    $("skZbRate").className = `mono ${Number(st.zb_rate_pct || 0) >= 35 ? "down" : ""}`;
    $("skSealRate").textContent = st.seal_rate_pct !== undefined ? `${st.seal_rate_pct}%` : "--";
    $("skMaxBoards").textContent = st.max_boards ? `${st.max_boards} 连板` : "--";
    $("skYzPrem").textContent = st.yz_avg_pct !== null && st.yz_avg_pct !== undefined
      ? `${st.yz_avg_pct >= 0 ? "+" : ""}${st.yz_avg_pct}% (红${st.yz_up_rate_pct ?? "--"}%)`
      : "--";
    $("skYzPrem").className = `mono ${signCls(st.yz_avg_pct)}`;

    // Consecutive board ladder
    const ladder = s.ladder || [];
    $("ladderBox").innerHTML = ladder.length
      ? ladder.map((lv) => `
          <div class="ladder-row">
            <span class="ladder-lv">${lv.boards}连板 (${lv.count})</span>
            ${(lv.stocks || []).map((x) => `
              <button type="button" class="ladder-chip" data-pick-code="${esc(x.code)}">
                ${badgesHtml(x)} <b>${esc(x.name)}</b> <span class="muted small">${esc(x.sector || "")}</span>
              </button>
            `).join("")}
          </div>
        `).join("")
      : `<div class="muted small">暂无连板梯队数据（或处于离线模式）。</div>`;

    // Capital Rotation
    const rot = d.rotation || {};
    const renderRot = (rows, dir) => {
      if (!rows || !rows.length) return `<div class="muted small">暂无板块资金流数据。</div>`;
      const maxAbs = Math.max(0.1, ...rows.map((r) => Math.abs(Number(r.net_yi || 0))));
      return rows.map((r) => {
        const w = Math.max(8, Math.round((Math.abs(Number(r.net_yi || 0)) / maxAbs) * 100));
        return `
          <div class="rot-row">
            <b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</b>
            <div class="rot-bar-wrap"><div class="rot-bar-fill ${dir}" style="width:${w}%"></div></div>
            <span class="r mono ${dir}">${r.net_yi >= 0 ? "+" : ""}${fmt(r.net_yi, 2)}亿</span>
            <span class="r mono ${signCls(r.pct)}">${r.pct >= 0 ? "+" : ""}${fmt(r.pct, 2)}%</span>
            ${r.leader_code ? `<button type="button" class="btn btn-xs" data-pick-code="${esc(r.leader_code)}" title="查看龙头 K 线">${esc((r.leader_name || r.leader_code).slice(0, 4))}</button>` : `<span></span>`}
          </div>
        `;
      }).join("");
    };
    $("rotInflowBox").innerHTML = renderRot(rot.inflow, "up");
    $("rotOutflowBox").innerHTML = renderRot(rot.outflow, "down");

    // Dragon-Tiger List (LHB)
    const lhb = d.lhb || {};
    $("lhbMetaBadge").textContent = lhb.ok ? `榜单日期 ${lhb.trade_date} · 共 ${lhb.count} 只` : "龙虎榜暂不可用";
    $("lhbTableBody").innerHTML = (lhb.items || []).length
      ? lhb.items.map((it) => `
          <tr>
            <td>${badgesHtml(it)} <b>${esc(it.name)}</b> <span class="mono muted">${esc(it.code)}</span></td>
            <td class="r mono">${it.price}</td>
            <td class="r mono ${signCls(it.pct)}">${it.pct >= 0 ? "+" : ""}${fmt(it.pct, 2)}%</td>
            <td class="r mono muted">${fmt(it.turnover_pct, 1)}%</td>
            <td class="r mono ${signCls(it.net_wan)}"><b>${it.net_wan >= 0 ? "+" : ""}${fmt(it.net_wan, 0)}</b></td>
            <td class="muted small">${esc(it.reason.slice(0, 26))}</td>
            <td>
              <button class="btn btn-xs btn-primary" data-pick-code="${esc(it.code)}">看K线</button>
              <button class="btn btn-xs" data-lhb-seats="${esc(it.code)}" data-lhb-date="${esc(it.trade_date)}" data-lhb-name="${esc(it.name)}">看席位</button>
            </td>
          </tr>
        `).join("")
      : `<tr><td colspan="7" class="muted">暂无龙虎榜上榜记录。</td></tr>`;
  }

  async function loadLhbSeats(code, tradeDate, name) {
    const box = $("lhbSeatsDrawer");
    box.classList.remove("hidden");
    $("lhbSeatsTitle").textContent = `🐉 ${name}（${code}）· ${tradeDate} 买卖前五营业部席位`;
    $("lhbBuySeats").innerHTML = `<div class="muted small">加载买方席位…</div>`;
    $("lhbSellSeats").innerHTML = `<div class="muted small">加载卖方席位…</div>`;
    try {
      const res = await api(`/api/lhb/seats?code=${encodeURIComponent(code)}&date=${encodeURIComponent(tradeDate)}`);
      const mk = (rows, side) => (rows && rows.length)
        ? rows.map((r) => {
            const rCls = r.role === "机构" ? "inst" : (r.role === "北向" ? "north" : "");
            return `
              <div class="seat-row">
                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"><span class="seat-role ${rCls}">${esc(r.role)}</span> ${esc(r.dept)}</span>
                <b class="mono ${side}">${side === "up" ? "+" : "-"}${fmt(side === "up" ? r.buy_wan : r.sell_wan, 0)}万</b>
              </div>
            `;
          }).join("")
        : `<div class="muted small">暂无公开席位明细</div>`;
      $("lhbBuySeats").innerHTML = mk(res.buys, "up");
      $("lhbSellSeats").innerHTML = mk(res.sells, "down");
    } catch (err) {
      $("lhbBuySeats").innerHTML = `<div class="muted small">加载失败：${esc(friendlyError(err.message))}</div>`;
      $("lhbSellSeats").innerHTML = "";
    }
  }

  async function loadBuzz(period = buzzPeriod, force = false) {
    buzzPeriod = period;
    if (!force && buzzCache[period]) {
      buzzData = buzzCache[period];
      renderBuzzTab();
      return;
    }
    $("buzzMetaTitle").textContent = "正在聚合真实东方财富股吧人气排名（周/月/年首次加载约 2 秒）…";
    try {
      const res = await api(`/api/buzz?period=${encodeURIComponent(buzzPeriod)}&limit=25${force ? "&force=1" : ""}`);
      if (res && res.ok) {
        buzzCache[period] = res;
        buzzData = res;
        renderBuzzTab();
      } else {
        $("buzzMetaTitle").textContent = "股吧热榜暂不可用（请检查网络或稍后重试）";
      }
    } catch (err) {
      $("buzzMetaTitle").textContent = `加载失败：${friendlyError(err.message)}`;
    }
  }

  async function loadQuotes(force = false) {
    try {
      const res = await api(`/api/quotes${force ? "?force=1" : ""}`);
      if (res && res.ok && Array.isArray(res.quotes)) {
        res.quotes.forEach((q) => { liveQuotesMap[q.code] = { ...(liveQuotesMap[q.code] || {}), ...q }; });
        renderQuoteList();
        updateSelectedRankPill();
      }
    } catch { /* ignore */ }
  }

  async function loadTech(code, sourceOverride = null) {
    if (!code) return;
    const changed = code !== selectedCode;
    selectedCode = code;
    if (changed) klineOffset = 0;
    if (sourceOverride) techSource = sourceOverride;
    renderQuoteList();
    if (changed || !fundCache[code]) loadFundamentals(code, false);

    const seq = ++techReqSeq;
    if (techAbortCtrl) {
      try { techAbortCtrl.abort(); } catch { /* ignore */ }
    }
    techAbortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const wrap = $("mainChartWrap");
    if (wrap && !wrap.querySelector(".chart-loading-overlay")) {
      const badge = document.createElement("div");
      badge.className = "chart-loading-overlay";
      badge.textContent = `正在切换 ${code}…`;
      wrap.appendChild(badge);
    }

    try {
      const data = await api(
        `/api/tech?code=${encodeURIComponent(code)}&period=${encodeURIComponent(techPeriod)}&source=${encodeURIComponent(techSource)}`,
        techAbortCtrl ? { signal: techAbortCtrl.signal } : {},
      );
      if (seq !== techReqSeq) return; // Discard stale response from earlier click
      techData = data;
      renderTechPanel();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (seq !== techReqSeq) return;
      $("mainChartWrap").innerHTML = `<div class="muted" style="padding:20px;">技术数据加载失败：${esc(friendlyError(err.message))}</div>`;
    }
  }

  /* -------------------- Render Core State -------------------- */
  function renderState() {
    if (!S) return;
    $("asOfClock").textContent = S.as_of || "--:--:--";
    const ses = S.session || {};
    $("sessionText").textContent = ses.open ? "A股交易中 · 实时直连" : (ses.trading_day ? "休盘节能模式 · 可复盘与回放" : "非交易日节能 · 可看真实历史与技术面");

    const curPreset = (S.presets || []).find((p) => p.id === S.profile?.preset);
    $("activeClassBadge").textContent = curPreset ? curPreset.short_name : (S.profile?.name || "自定义").slice(0, 6);
    if (curPreset?.avatar) $("accClassAvatar").src = curPreset.avatar;

    const stopBtn = $("btnStopToggle");
    const dot = $("topStatusDot");
    if (S.stopped) {
      stopBtn.textContent = "⛔ 急停中(点此解除)";
      stopBtn.className = "tbtn tbtn-stop";
      dot.className = "status-dot stopped";
      setAssistant("stop", "全局 TRADE_STOP 已锁定，所有模拟下单与回放均被硬护栏阻断。点右上角红色按钮即可解除。");
    } else {
      stopBtn.textContent = "● 护栏就绪";
      stopBtn.className = "tbtn tbtn-ok";
      dot.className = "status-dot";
      if ($("assistantMoodPill").textContent.startsWith("STOP")) {
        setAssistant("idle", "已解除急停！护栏恢复待命，继续盯盘或模拟演练吧～");
      }
    }

    const pending = (S.trigger_events || []).filter((e) => e.state === "pending").length;
    const badge = $("navPendingBadge");
    badge.textContent = String(pending);
    badge.classList.toggle("hidden", pending === 0);

    if (S.overview && !overview) overview = S.overview;
    renderPanorama();
    renderQuoteList();
    renderClassesTab();
    renderSectors();
    renderScreenerTable();
    renderReplayTab();
    renderAccountTab();
    renderDshTab();
  }

  function renderPanorama() {
    const ov = overview;
    if (!ov || !ov.indices?.length) return;
    $("indexCardsWrap").innerHTML = ov.indices.map((idx) => {
      const cls = idx.pct > 0 ? "is-up" : (idx.pct < 0 ? "is-down" : "");
      const txtCls = signCls(idx.pct);
      return `
        <div class="idx-card ${cls}" data-pick-code="${esc(idx.code)}">
          <div class="idx-name">${esc(idx.name)}</div>
          <div class="idx-price ${txtCls}">${idx.price ? fmt(idx.price, 2) : "--"}</div>
          <div class="idx-chg ${txtCls}">${idx.change >= 0 ? "+" : ""}${fmt(idx.change, 2)} (${idx.pct >= 0 ? "+" : ""}${fmt(idx.pct, 2)}%)</div>
        </div>
      `;
    }).join("");

    const b = ov.breadth || {};
    const hasStocks = Boolean(b.stocks_ok && (b.up_stocks + b.down_stocks) > 0);
    const upVal = hasStocks ? b.up_stocks : (b.up_sectors ?? 0);
    const dnVal = hasStocks ? b.down_stocks : (b.down_sectors ?? 0);
    const tot = Math.max(1, upVal + dnVal);
    $("breadthDownTxt").textContent = hasStocks ? `跌 ${dnVal} 家` : `板块跌 ${dnVal}`;
    $("breadthUpTxt").textContent = hasStocks ? `涨 ${upVal} 家` : `板块涨 ${upVal}`;
    $("breadthGreenBar").style.width = `${Math.round((dnVal / tot) * 100)}%`;
    $("breadthRedBar").style.width = `${100 - Math.round((dnVal / tot) * 100)}%`;

    if (b.limit_up !== null && b.limit_up !== undefined && b.limit_down !== null && b.limit_down !== undefined) {
      $("breadthLimitBadge").innerHTML = `涨停 <b class="up">${b.limit_up}</b> : 跌停 <b class="down">${b.limit_down}</b>`;
    } else {
      $("breadthLimitBadge").textContent = hasStocks ? `共 ${b.total_stocks} 只A股` : `G1: ${b.g1_mode || "--"}`;
    }
    const g1Disp = G1_MAP[b.g1_mode] || b.g1_mode || "--";
    $("breadthSectorTxt").innerHTML = `板块 <b class="up">${b.up_sectors ?? 0}</b>/<b class="down">${b.down_sectors ?? 0}</b> · <b>${esc(g1Disp)}</b><button type="button" class="qmark" data-eli5="g1">?</button>`;
    $("turnoverText").textContent = ov.total_turnover_yi ? `两市成交 ${fmt(ov.total_turnover_yi, 0)}亿` : "两市成交 --";
    $("styleCompareText").textContent = ov.style_compare?.summary || "大小盘 --";

    if (!S?.stopped) {
      const sh = ov.indices[0];
      if (sh && typeof sh.pct === "number") {
        const stkPhrase = hasStocks ? `全市场 ${upVal} 家上涨 / ${dnVal} 家下跌` : `${upVal} 个行业板块飘红`;
        if (sh.pct >= 0.8 || b.g1_mode === "FULL_ATTACK") {
          setAssistant("profit", `大盘顺风（上证 ${sh.pct >= 0 ? "+" : ""}${sh.pct}%，${stkPhrase}）！去「🔥 股吧热榜」或左侧「全市场」看看谁霸榜啦～`);
        } else if (sh.pct <= -1.0 || b.g1_mode === "DEFENSIVE_BLOCK") {
          setAssistant("panic", `冰点警示：上证 ${sh.pct}%，${stkPhrase}！新手多看均线支撑与 RSI 温度计，别急着伸手接飞刀！`);
        } else {
          setAssistant("idle", `震荡市中（上证 ${sh.pct >= 0 ? "+" : ""}${sh.pct}% · ${stkPhrase}）。不懂指标就把鼠标移到小 ? 上问肥鱼！`);
        }
      }
    }
  }

  /* -------------------- Left 4-Board Quote List (全市场 / 自选 / 持仓 / 观察池) -------------------- */
  function getActiveBoardRows() {
    if (qlistMode === "full") {
      return (fullBoard?.items || []).map((it, idx) => ({
        ...it,
        rank: it.rank || idx + 1,
        score: it.score ?? 50,
      }));
    }
    if (qlistMode === "positions") {
      const mode = S?.entry?.mode || "builtin_history";
      const pos = (mode === "local_paper" ? S?.paper?.positions : S?.history?.positions) || [];
      return pos.map((p, idx) => {
        const q = liveQuotesMap[p.code] || {};
        return {
          code: p.code,
          name: q.name || p.name || p.code,
          board: q.board || "仓",
          board_cls: q.board_cls || "etf",
          price: q.price ?? p.price,
          pct: p.pnl_pct,   // For positions show holding P&L %
          sub_label: `盈亏`,
          score: q.score ?? Math.max(10, Math.min(95, Math.round(55 + (p.pnl_pct || 0) * 2))),
          rank: idx + 1,
        };
      });
    }
    if (qlistMode === "universe") {
      const cands = S?.last_scan?.candidates || S?.history?.candidates || [];
      return cands.map((c, idx) => {
        const q = liveQuotesMap[c.code] || {};
        return {
          code: c.code,
          name: q.name || c.name || c.code,
          board: q.board || c.board || "A",
          board_cls: q.board_cls || c.board_cls || "sh",
          price: q.price ?? c.price,
          pct: q.pct ?? c.pct,
          score: c.score ?? q.score ?? 50,
          rank: idx + 1,
        };
      });
    }
    // watchlist
    const list = (S?.watchlist || []).map((w) => {
      const q = liveQuotesMap[w.code] || {};
      const sc = (S?.last_scan?.candidates || S?.history?.candidates || []).find((x) => x.code === w.code) || {};
      return {
        code: w.code,
        name: q.name || w.name || w.code,
        board: q.board || w.tag || "A",
        board_cls: q.board_cls || w.cls || "sh",
        price: q.price ?? sc.price,
        pct: q.pct ?? sc.pct,
        score: sc.score ?? q.score ?? 50,
      };
    });
    const sorted = [...list].sort((a, b) => (b.score || 0) - (a.score || 0));
    const rmap = Object.fromEntries(sorted.map((x, i) => [x.code, i + 1]));
    return list.map((x) => ({ ...x, rank: rmap[x.code] || 99 }));
  }

  function badgesHtml(obj) {
    const bCls = obj.board_cls || obj.cls || "sh";
    const bTag = obj.board || obj.tag || "A";
    const st = obj.st_tag ? `<span class="st-pill">${esc(obj.st_tag)}</span>` : "";
    return `<span class="board-pill board-${esc(bCls)}">${esc(bTag)}</span>${st}`;
  }

  function renderQuoteList() {
    $("fullSortWrap").classList.toggle("hidden", qlistMode !== "full");
    $("boardFilterWrap").classList.toggle("hidden", qlistMode !== "full");
    $("quotePagerBar").classList.toggle("hidden", qlistMode !== "full");
    $("quickAddWatchForm").classList.toggle("hidden", qlistMode !== "watchlist");

    if (qlistMode === "full" && fullBoard) {
      $("btnPagePrev").disabled = marketPage <= 1;
      $("btnPageNext").disabled = !fullBoard.has_more;
      const totHint = fullBoard.total_hint ? ` · 池约${fullBoard.total_hint}只` : "";
      $("quotePagerText").textContent = `第 ${marketPage} 页 (${(fullBoard.items || []).length}只${totHint})`;
    }

    const rows = getActiveBoardRows();
    const body = $("quoteListBody");
    if (!rows.length) {
      const emptyMsg = qlistMode === "positions"
        ? "当前模拟账户暂无持仓，可在「真实历史回放」或「模拟账户」建仓。"
        : (qlistMode === "full" && boardFilter !== "all" ? "当前筛选条件下暂无标的，点「全部」或顶部搜索栏搜全市场～" : "正在拉取行情数据…");
      body.innerHTML = `<div class="muted small" style="padding:18px 10px;">${emptyMsg}</div>`;
      return;
    }
    body.innerHTML = rows.map((r) => {
      const cls = signCls(r.pct);
      const rkCls = r.rank <= 3 ? `rk-${r.rank}` : "";
      const sc = Number(r.score ?? 0);
      const barCls = sc >= 70 ? "hi" : (sc < 45 ? "lo" : "");
      return `
        <div class="qrow ${r.code === selectedCode ? "active" : ""}" data-pick-code="${esc(r.code)}">
          <div>
            <div class="qtitle-line">
              <span class="rk ${rkCls}">${r.rank}</span>
              <span class="qname">${esc(r.name)}</span>
            </div>
            <div class="qmeta">
              ${badgesHtml(r)}
              <span class="mono">${esc(r.code)}</span>
              ${r.sub_label ? `<span class="muted">${esc(r.sub_label)}</span>` : ""}
            </div>
          </div>
          <div class="qpx ${cls}">${r.price !== undefined && r.price !== null ? esc(r.price) : "--"}</div>
          <div class="qpct ${cls}">${r.pct !== undefined && r.pct !== null ? `${Number(r.pct) >= 0 ? "+" : ""}${fmt(r.pct, 2)}%` : "--"}</div>
          <div class="score-cell">
            <span class="score-num ${sc >= 70 ? "up" : (sc < 45 ? "down" : "")}">${sc}分</span>
            <span class="score-bar"><span class="score-fill ${barCls}" style="width:${Math.max(5, Math.min(100, sc))}%"></span></span>
          </div>
        </div>
      `;
    }).join("");
  }

  function updateSelectedRankPill() {
    const rows = getActiveBoardRows();
    const hit = rows.find((r) => r.code === selectedCode);
    const rkEl = $("techRankBadge");
    const scEl = $("techScoreBadge");
    if (hit) {
      rkEl.textContent = `RANK #${hit.rank}`;
      scEl.textContent = `${hit.score}分`;
      rkEl.classList.remove("hidden");
      scEl.classList.remove("hidden");
    } else {
      rkEl.classList.add("hidden");
      scEl.classList.add("hidden");
    }
  }

  /* -------------------- Right Technical Workspace & Visual Cards -------------------- */
  function renderTechPanel() {
    const d = techData;
    if (!d || !d.ok) {
      $("mainChartWrap").innerHTML = `<div class="muted" style="padding:20px;">暂无该周期数据（非交易时段或离线可切至「日K / 周K」查看）。</div>`;
      return;
    }

    const q = d.quote || liveQuotesMap[d.code] || {};
    const l = d.latest || {};
    const px = q.price ?? l.close;
    const pct = q.pct ?? l.pct ?? 0;
    const chg = q.change ?? (l.close && l.open ? Math.round((l.close - l.open) * 1000) / 1000 : 0);
    const cls = signCls(pct);

    $("techStockName").textContent = d.name || q.name || d.code;
    const bTag = $("techBoardTag");
    bTag.textContent = d.board_prefix || d.board || q.board || "A";
    bTag.className = `board-pill board-${d.board_cls || q.board_cls || "sh"}`;
    const stTag = $("techStTag");
    const stText = d.st_tag || q.st_tag || "";
    stTag.textContent = stText;
    stTag.classList.toggle("hidden", !stText);
    const limTag = $("techLimitTag");
    const limText = d.board_limit || q.board_limit || "";
    limTag.textContent = limText;
    limTag.classList.toggle("hidden", !limText);
    $("techStockCode").textContent = d.code;
    $("techSourceBadge").textContent = `数据源: ${d.source || techSource}`;
    updateSelectedRankPill();

    $("techPriceBig").textContent = px !== undefined ? String(px) : "--";
    $("techPriceBig").className = `big-price mono ${cls}`;
    $("techChgBig").textContent = `${Number(chg) >= 0 ? "+" : ""}${chg ?? 0} (${Number(pct) >= 0 ? "+" : ""}${fmt(pct, 2)}%)`;
    $("techChgBig").className = `big-chg mono ${cls}`;

    $("kvOpen").textContent = q.open ?? l.open ?? "--";
    $("kvHigh").textContent = q.high ?? l.high ?? "--";
    $("kvLow").textContent = q.low ?? l.low ?? "--";
    $("kvTurn").textContent = q.turnover_pct !== undefined && q.turnover_pct !== null ? `${q.turnover_pct}%` : "--";
    $("kvVr").textContent = q.vr ?? l.vr ?? "--";
    $("kvAmt").textContent = q.amount_wan ? `${fmt(q.amount_wan / 10000, 2)}亿` : "--";
    $("kvPe").textContent = q.pe ?? "--";
    $("kvMv").textContent = q.market_cap_yi ? `${fmt(q.market_cap_yi, 0)}亿` : "--";

    // Render Risk Alert Banners (ST / ±30% BSE / ±20% STAR / Overheat)
    const rWrap = $("riskAlertsWrap");
    const alerts = d.risk_alerts || [];
    if (alerts.length) {
      rWrap.innerHTML = alerts.map((a) => `
        <div class="risk-banner ${esc(a.level || "warn")}">
          <span class="rb-tag">${esc(a.badge || "风险提示")}</span>
          <span>${esc(a.text || "")}</span>
        </div>
      `).join("");
      rWrap.classList.remove("hidden");
    } else {
      rWrap.innerHTML = "";
      rWrap.classList.add("hidden");
    }

    // Render 3-Second ELI5 Summary Strip
    const sumBar = $("eli5SummaryBar");
    const sm = d.eli5_summary;
    if (sm) {
      sumBar.className = `eli5-summary-bar tone-${sm.tone || "flat"}`;
      $("eli5SummaryTag").textContent = `🐟 ${sm.tag || "肥鱼结论"}`;
      $("eli5SummaryHead").textContent = sm.headline || "";
      $("eli5SummaryAdvice").textContent = sm.advice || "";
      sumBar.classList.remove("hidden");
    } else {
      sumBar.classList.add("hidden");
    }

    $("klineRangeTabs").classList.toggle("hidden", techPeriod === "intraday");

    const noteTxt = (S?.notes || {})[d.code] || "";
    $("stockNoteText").textContent = noteTxt;
    $("stockNoteStrip").classList.toggle("hidden", !noteTxt);

    const inWatch = (S?.watchlist || []).some((w) => w.code === d.code);
    $("btnTechToggleWatch").textContent = inWatch ? "✓ 已自选" : "+ 加自选";

    renderOrderBook(q, px, cls);
    renderVisualIndicators(d.visual_indicators || []);
    renderChart();
  }

  function renderVisualIndicators(cards) {
    const el = $("visualIndicatorsGrid");
    if (!cards.length) {
      el.innerHTML = `<div class="muted small">切换到「日K / 周K」即可看到大肥鱼图形化指标体检（均线 / MACD / 量比 / 冷热温度计）。</div>`;
      return;
    }
    el.innerHTML = cards.map((c) => `
      <div class="vi-card ${esc(c.tone || "")}">
        <div class="vi-top">
          <img class="vi-sprite" src="${esc(c.sprite || "./assets/mascot_idle.jpg")}" alt="${esc(c.title)}" />
          <div class="vi-meta">
            <div class="vi-name">
              <span>${esc(c.title)}</span>
              <button type="button" class="qmark" data-eli5="${esc(c.key)}">?</button>
            </div>
            <div class="vi-badge ${c.tone === "up" ? "up" : (c.tone === "down" ? "down" : "")}">${esc(c.badge)}</div>
          </div>
        </div>
        <div class="vi-meter"><div class="vi-meter-fill" style="width:${Math.max(6, Math.min(100, Number(c.meter || 50)))}%"></div></div>
        <div class="vi-hl">${esc(c.headline)}</div>
        <div class="vi-eli5">${esc(c.eli5_now)}</div>
      </div>
    `).join("");
  }

  function renderOrderBook(q, px, cls) {
    $("bookTime").textContent = q.quote_time ? `${q.quote_time.slice(8, 10)}:${q.quote_time.slice(10, 12)}` : "--:--";
    $("bookMidPrice").textContent = px !== undefined ? String(px) : "--";
    $("bookMidPrice").className = `book-mid ${cls}`;
    const asks = q.asks || [];
    const bids = q.bids || [];
    const maxV = Math.max(1, ...asks.map((a) => a.vol), ...bids.map((b) => b.vol));
    const mkSide = (rows, sideCls, barColor) => rows.length
      ? rows.map((r) => `
          <div class="book-row">
            <span class="bg-bar" style="width:${Math.round((r.vol / maxV) * 100)}%;background:${barColor}"></span>
            <span class="lbl">${esc(r.level)}</span>
            <span class="px ${sideCls}">${esc(r.price)}</span>
            <span class="vol">${esc(r.vol)}</span>
          </div>
        `).join("")
      : `<div class="muted small" style="padding:8px 2px;">暂无实时五档</div>`;
    $("bookAsks").innerHTML = mkSide(asks, "down", "var(--down)");
    $("bookBids").innerHTML = mkSide(bids, "up", "var(--up)");
  }

  /* -------------------- Interactive SVG Charts -------------------- */
  function renderChart() {
    const wrap = $("mainChartWrap");
    const d = techData;
    if (!d || !d.ok) return;
    if (techPeriod === "intraday") return renderIntradaySvg(wrap, d);
    return renderKlineSvg(wrap, d);
  }

  function renderIntradaySvg(wrap, d) {
    const pts = d.points || [];
    if (!pts.length) {
      wrap.innerHTML = `<div class="muted" style="padding:20px;">暂无当日分时走势。</div>`;
      return;
    }
    const W = 820, H = 364, padL = 54, padR = 54, padT = 16, mainH = 226, volTop = 258, volH = 82;
    const prev = Number(d.prev_close || pts[0].price);
    const maxDev = Math.max(prev * 0.01, ...pts.map((p) => Math.max(Math.abs(p.price - prev), Math.abs(p.avg - prev))));
    const hi = prev + maxDev * 1.1, lo = prev - maxDev * 1.1;
    const maxV = Math.max(1, ...pts.map((p) => Number(p.volume || 0)));
    const totalSlots = Math.max(242, pts.length);
    const sx = (i) => padL + (i / (totalSlots - 1)) * (W - padL - padR);
    const sy = (p) => padT + (1 - (p - lo) / (hi - lo)) * mainH;
    const sv = (v) => volTop + volH - (v / maxV) * volH;
    const midY = sy(prev);

    const pricePath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${sx(i).toFixed(1)},${sy(p.price).toFixed(1)}`).join(" ");
    const areaPath = `${pricePath} L${sx(pts.length - 1).toFixed(1)},${(padT + mainH).toFixed(1)} L${sx(0).toFixed(1)},${(padT + mainH).toFixed(1)} Z`;
    const avgPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${sx(i).toFixed(1)},${sy(p.avg).toFixed(1)}`).join(" ");

    let vols = "";
    const bw = Math.max(1.2, (W - padL - padR) / totalSlots * 0.72);
    pts.forEach((p, i) => {
      const prevPx = i > 0 ? pts[i - 1].price : prev;
      const col = p.price >= prevPx ? "var(--up)" : "var(--down)";
      const vy = sv(p.volume || 0);
      vols += `<rect x="${(sx(i) - bw / 2).toFixed(1)}" y="${vy.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, volTop + volH - vy).toFixed(1)}" fill="${col}" opacity="0.6" />`;
    });

    const pctHi = ((hi / prev - 1) * 100).toFixed(2);
    const pctLo = ((lo / prev - 1) * 100).toFixed(2);
    wrap.innerHTML = `
      <svg id="chartSvg" viewBox="0 0 ${W} ${H}">
        <defs><linearGradient id="intraFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#2f7df6" stop-opacity="0.22"/><stop offset="100%" stop-color="#2f7df6" stop-opacity="0.01"/></linearGradient></defs>
        <line x1="${padL}" y1="${padT}" x2="${W - padR}" y2="${padT}" stroke="var(--chart-grid)" />
        <line x1="${padL}" y1="${midY}" x2="${W - padR}" y2="${midY}" stroke="var(--muted)" stroke-dasharray="4 3" opacity="0.6" />
        <line x1="${padL}" y1="${padT + mainH}" x2="${W - padR}" y2="${padT + mainH}" stroke="var(--chart-grid)" />
        <text x="5" y="${padT + 9}" font-size="10" fill="var(--up)">${hi.toFixed(2)}</text>
        <text x="5" y="${midY + 3}" font-size="10" fill="var(--muted)">${prev.toFixed(2)}</text>
        <text x="5" y="${padT + mainH}" font-size="10" fill="var(--down)">${lo.toFixed(2)}</text>
        <text x="${W - padR + 4}" y="${padT + 9}" font-size="10" fill="var(--up)">+${pctHi}%</text>
        <text x="${W - padR + 4}" y="${midY + 3}" font-size="10" fill="var(--muted)">0.00%</text>
        <text x="${W - padR + 4}" y="${padT + mainH}" font-size="10" fill="var(--down)">${pctLo}%</text>
        <path d="${areaPath}" fill="url(#intraFill)" />
        <path d="${pricePath}" fill="none" stroke="#2f7df6" stroke-width="1.6" />
        <path d="${avgPath}" fill="none" stroke="#f59e0b" stroke-width="1.2" />
        ${vols}
        ${chartCfg.showBeginnerLines ? `<text x="${padL + 6}" y="${padT + 11}" font-size="10" fill="#2f7df6">● 蓝线=实时股价</text><text x="${padL + 104}" y="${padT + 11}" font-size="10" fill="#f59e0b">● 黄线=今日平均成本(VWAP)</text>` : ""}
        <text x="${padL}" y="${H - 5}" font-size="10" fill="var(--muted)">09:30</text>
        <text x="${(padL + W - padR) / 2 - 14}" y="${H - 5}" font-size="10" fill="var(--muted)">11:30/13:00</text>
        <text x="${W - padR - 28}" y="${H - 5}" font-size="10" fill="var(--muted)">15:00</text>
        <line id="xHairV" x1="0" y1="${padT}" x2="0" y2="${volTop + volH}" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0" />
        <g id="xDatePill" opacity="0"><rect x="0" y="${H - 16}" width="46" height="15" rx="2" fill="var(--accent)" /><text x="23" y="${H - 5}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#fff"></text></g>
      </svg>
    `;
    const svg = $("chartSvg"), xv = $("xHairV"), xdp = $("xDatePill");
    const xdpTxt = xdp.querySelector("text");
    let rectCache = null, rafId = 0, lastClientX = 0;
    svg.addEventListener("mouseenter", () => { rectCache = svg.getBoundingClientRect(); });
    svg.addEventListener("mousemove", (ev) => {
      lastClientX = ev.clientX;
      if (rafId) return;
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        const rect = rectCache || svg.getBoundingClientRect();
        if (!rect.width) return;
        const rx = ((lastClientX - rect.left) / rect.width) * W;
        const idx = Math.max(0, Math.min(pts.length - 1, Math.round(((rx - padL) / (W - padL - padR)) * (totalSlots - 1))));
        const p = pts[idx];
        if (!p) return;
        const pxX = sx(idx);
        xv.setAttribute("x1", pxX); xv.setAttribute("x2", pxX); xv.setAttribute("opacity", "0.75");
        const pillX = Math.max(padL, Math.min(W - padR - 46, pxX - 23));
        xdp.setAttribute("transform", `translate(${pillX.toFixed(1)},0)`);
        xdp.setAttribute("opacity", "1");
        xdpTxt.textContent = p.time;
        const pct = ((p.price / prev - 1) * 100).toFixed(2);
        const dirWord = Number(pct) >= 0 ? "高于昨收" : "低于昨收";
        $("hoverReadout").textContent = `${p.time} 实时价:${p.price} (${pct >= 0 ? "+" : ""}${pct}% ${dirWord}) · 均价(VWAP):${p.avg} · 量:${Math.round(p.volume)}`;
      });
    });
    svg.addEventListener("mouseleave", () => { rectCache = null; xv.setAttribute("opacity", "0"); xdp.setAttribute("opacity", "0"); });
  }

  function renderKlineSvg(wrap, d) {
    const allBars = d.bars || [];
    if (!allBars.length) { wrap.innerHTML = `<div class="muted" style="padding:20px;">暂无 K 线数据。</div>`; return; }
    const visCount = Math.max(15, Math.min(allBars.length, klineBarsCount));
    const maxOffset = Math.max(0, allBars.length - visCount);
    if (klineOffset > maxOffset) klineOffset = maxOffset;
    if (klineOffset < 0) klineOffset = 0;
    const endIdx = allBars.length - klineOffset;
    const startIdx = Math.max(0, endIdx - visCount);
    const bars = allBars.slice(startIdx, endIdx);

    const digits = d.digits || 2;
    const W = 840, H = 374, padL = 56, padR = 14, padT = 20, mainH = 216, subTop = 252, subH = 96;
    const step = (W - padL - padR) / bars.length;
    const cw = Math.max(2.0, Math.min(12, step * 0.66));
    const sx = (i) => padL + i * step + step / 2;

    const pricePool = [];
    bars.forEach((b) => {
      pricePool.push(b.high, b.low);
      if (chartCfg.showMa) {
        if (chartCfg.ma5 && typeof b.ma5 === "number") pricePool.push(b.ma5);
        if (chartCfg.ma10 && typeof b.ma10 === "number") pricePool.push(b.ma10);
        if (chartCfg.ma20 && typeof b.ma20 === "number") pricePool.push(b.ma20);
        if (chartCfg.ma60 && typeof b.ma60 === "number") pricePool.push(b.ma60);
      }
      if (chartCfg.showBoll) [b.boll_up, b.boll_dn].forEach((v) => typeof v === "number" && pricePool.push(v));
    });
    let lo = Math.min(...pricePool), hi = Math.max(...pricePool);
    if (hi - lo < 0.01) { hi += 1; lo -= 1; }
    const pad = (hi - lo) * 0.06;
    hi += pad; lo -= pad;
    const sy = (p) => padT + (1 - (p - lo) / (hi - lo)) * mainH;

    let grid = "";
    for (let k = 0; k <= 4; k++) {
      const p = lo + ((hi - lo) * k) / 4;
      const y = sy(p);
      grid += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="var(--chart-grid)" />`;
      grid += `<text x="4" y="${(y + 3).toFixed(1)}" font-size="10" fill="var(--muted)">${p.toFixed(digits)}</text>`;
    }

    // Evenly spaced X-axis date ticks (5-6 dates across bottom)
    let xTicksSvg = "";
    const tickCount = Math.min(6, Math.max(2, Math.floor(bars.length / 8) + 1));
    for (let t = 0; t < tickCount; t++) {
      const bi = Math.round((t * (bars.length - 1)) / Math.max(1, tickCount - 1));
      const tx = sx(bi);
      const lbl = techPeriod === "monthly" ? String(bars[bi].date).slice(0, 7) : String(bars[bi].date).slice(2);
      const anchor = t === 0 ? "start" : (t === tickCount - 1 ? "end" : "middle");
      xTicksSvg += `<line x1="${tx.toFixed(1)}" y1="${subTop + subH}" x2="${tx.toFixed(1)}" y2="${subTop + subH + 3}" stroke="var(--border-strong)" />`;
      xTicksSvg += `<text x="${tx.toFixed(1)}" y="${H - 5}" text-anchor="${anchor}" font-size="9.5" fill="var(--muted)">${esc(lbl)}</text>`;
    }

    // Beginner ceiling/floor annotations (20-bar high & low) + Position Cost / Stop lines
    let guideSvg = "";
    if (chartCfg.showBeginnerLines && d.key_levels) {
      const { hi20, lo20 } = d.key_levels;
      if (typeof hi20 === "number" && hi20 >= lo && hi20 <= hi) {
        const yHi = sy(hi20);
        guideSvg += `<line x1="${padL}" y1="${yHi.toFixed(1)}" x2="${W - padR}" y2="${yHi.toFixed(1)}" stroke="var(--up)" stroke-dasharray="4 3" opacity="0.55" />`;
        guideSvg += `<text x="${W - padR - 134}" y="${Math.max(padT + 10, yHi - 3).toFixed(1)}" font-size="9.5" font-weight="700" fill="var(--up)">▲ 近期天花板(${hi20.toFixed(digits)})</text>`;
      }
      if (typeof lo20 === "number" && lo20 >= lo && lo20 <= hi) {
        const yLo = sy(lo20);
        guideSvg += `<line x1="${padL}" y1="${yLo.toFixed(1)}" x2="${W - padR}" y2="${yLo.toFixed(1)}" stroke="var(--down)" stroke-dasharray="4 3" opacity="0.55" />`;
        guideSvg += `<text x="${W - padR - 128}" y="${Math.min(padT + mainH - 3, yLo + 11).toFixed(1)}" font-size="9.5" font-weight="700" fill="var(--down)">▼ 近期地板(${lo20.toFixed(digits)})</text>`;
      }
    }
    if (chartCfg.showPosLines) {
      const mode = S?.entry?.mode || "builtin_history";
      const posList = (mode === "local_paper" ? S?.paper?.positions : S?.history?.positions) || [];
      const held = posList.find((x) => x.code === d.code);
      if (held && typeof held.avg_cost === "number") {
        if (held.avg_cost >= lo && held.avg_cost <= hi) {
          const yC = sy(held.avg_cost);
          guideSvg += `<line x1="${padL}" y1="${yC.toFixed(1)}" x2="${W - padR}" y2="${yC.toFixed(1)}" stroke="#facc15" stroke-dasharray="5 2" stroke-width="1.3" />`;
          guideSvg += `<text x="${padL + 6}" y="${Math.max(padT + 10, yC - 3).toFixed(1)}" font-size="9.5" font-weight="800" fill="#facc15">💰 持仓成本 ${held.avg_cost}</text>`;
        }
        const stopPct = Math.abs(Number(S?.profile?.params?.hard_stop_stock_pct || 7));
        const stopPx = held.avg_cost * (1 - stopPct / 100);
        if (stopPx >= lo && stopPx <= hi) {
          const yS = sy(stopPx);
          guideSvg += `<line x1="${padL}" y1="${yS.toFixed(1)}" x2="${W - padR}" y2="${yS.toFixed(1)}" stroke="#f43f5e" stroke-dasharray="2 2" stroke-width="1.2" />`;
          guideSvg += `<text x="${padL + 6}" y="${Math.min(padT + mainH - 3, yS + 10).toFixed(1)}" font-size="9.5" font-weight="800" fill="#f43f5e">🛡️ 硬止损线 ${stopPx.toFixed(digits)}</text>`;
        }
      }
    }

    let candles = "";
    bars.forEach((b, i) => {
      const x = sx(i), isUp = b.close >= b.open, col = isUp ? "var(--up)" : "var(--down)";
      const yH = sy(b.high), yL = sy(b.low), yO = sy(b.open), yC = sy(b.close);
      candles += `<line x1="${x.toFixed(1)}" y1="${yH.toFixed(1)}" x2="${x.toFixed(1)}" y2="${yL.toFixed(1)}" stroke="${col}" stroke-width="1.1" />`;
      candles += `<rect x="${(x - cw / 2).toFixed(1)}" y="${Math.min(yO, yC).toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1.3, Math.abs(yC - yO)).toFixed(1)}" fill="${col}" />`;
    });

    const lineOf = (key, color, dash = "") => {
      let path = "";
      bars.forEach((b, i) => {
        if (typeof b[key] !== "number") return;
        path += `${path ? "L" : "M"}${sx(i).toFixed(1)},${sy(b[key]).toFixed(1)} `;
      });
      return path ? `<path d="${path}" fill="none" stroke="${color}" stroke-width="1.3" ${dash ? `stroke-dasharray="${dash}"` : ""} />` : "";
    };

    let overlays = "";
    if (chartCfg.showMa) {
      if (chartCfg.ma5) overlays += lineOf("ma5", "#f59e0b");
      if (chartCfg.ma10) overlays += lineOf("ma10", "#38bdf8");
      if (chartCfg.ma20) overlays += lineOf("ma20", "#c084fc");
      if (chartCfg.ma60) overlays += lineOf("ma60", "#10b981");
    }
    if (chartCfg.showBoll) overlays += lineOf("boll_up", "#f43f5e", "3 2") + lineOf("boll_mid", "#94a3b8", "3 2") + lineOf("boll_dn", "#10b981", "3 2");

    const markersByDate = {};
    (d.markers || []).forEach((m) => { markersByDate[m.date] = m; });
    let markersSvg = "";
    bars.forEach((b, i) => {
      const m = markersByDate[b.date];
      if (!m) return;
      const x = sx(i), isBuy = m.side === "buy";
      const y = isBuy ? Math.min(padT + mainH - 6, sy(b.low) + 12) : Math.max(padT + 10, sy(b.high) - 6);
      markersSvg += `<rect x="${(x - 6).toFixed(1)}" y="${(y - 6).toFixed(1)}" width="12" height="12" fill="${isBuy ? "#f23645" : "#00b06b"}" />`;
      markersSvg += `<text x="${x.toFixed(1)}" y="${(y + 3.5).toFixed(1)}" text-anchor="middle" font-size="9" font-weight="800" fill="#fff">${isBuy ? "B" : "S"}</text>`;
    });

    let subSvg = `<line x1="${padL}" y1="${subTop}" x2="${W - padR}" y2="${subTop}" stroke="var(--chart-grid)" />`;
    let subLabel = "";
    if (subChart === "vol") {
      subLabel = "VOL 成交量";
      const mv = Math.max(1, ...bars.map((b) => Number(b.volume || 0)));
      bars.forEach((b, i) => {
        const col = b.close >= b.open ? "var(--up)" : "var(--down)";
        const vy = subTop + subH - (Number(b.volume || 0) / mv) * (subH - 12);
        subSvg += `<rect x="${(sx(i) - cw / 2).toFixed(1)}" y="${vy.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1, subTop + subH - vy).toFixed(1)}" fill="${col}" opacity="0.6" />`;
      });
    } else if (subChart === "macd") {
      subLabel = "MACD(12,26,9)  DIF(黄) DEA(蓝)";
      const vals = bars.flatMap((b) => [b.dif, b.dea, b.macd]).filter((v) => typeof v === "number");
      const m = Math.max(0.01, ...vals.map((v) => Math.abs(v)));
      const syM = (v) => subTop + subH / 2 - (v / (m * 1.15)) * (subH / 2 - 7);
      const zY = syM(0);
      subSvg += `<line x1="${padL}" y1="${zY.toFixed(1)}" x2="${W - padR}" y2="${zY.toFixed(1)}" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0.45" />`;
      bars.forEach((b, i) => {
        const y = syM(b.macd), col = b.macd >= 0 ? "var(--up)" : "var(--down)";
        subSvg += `<rect x="${(sx(i) - cw / 2).toFixed(1)}" y="${Math.min(y, zY).toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1, Math.abs(y - zY)).toFixed(1)}" fill="${col}" opacity="0.7" />`;
      });
      const sl = (k, col) => `<path d="${bars.map((b, i) => `${i === 0 ? "M" : "L"}${sx(i).toFixed(1)},${syM(b[k]).toFixed(1)}`).join(" ")}" fill="none" stroke="${col}" stroke-width="1.25" />`;
      subSvg += sl("dif", "#f59e0b") + sl("dea", "#38bdf8");
    } else if (subChart === "rsi") {
      subLabel = "RSI6(黄) RSI14(紫)  [30/70]";
      const syR = (v) => subTop + (1 - Math.max(0, Math.min(100, v)) / 100) * (subH - 6) + 3;
      [30, 70].forEach((lv) => {
        const y = syR(lv);
        subSvg += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0.45" />`;
      });
      const rl = (k, col) => {
        let p = "";
        bars.forEach((b, i) => { if (typeof b[k] === "number") p += `${p ? "L" : "M"}${sx(i).toFixed(1)},${syR(b[k]).toFixed(1)} `; });
        return p ? `<path d="${p}" fill="none" stroke="${col}" stroke-width="1.3" />` : "";
      };
      subSvg += rl("rsi6", "#f59e0b") + rl("rsi14", "#c084fc");
    } else {
      subLabel = "KDJ(9,3,3)  K(黄) D(蓝) J(紫)";
      const vals = bars.flatMap((b) => [b.k, b.d, b.j, 0, 100]);
      const loK = Math.min(...vals), hiK = Math.max(...vals);
      const syK = (v) => subTop + (1 - (v - loK) / Math.max(1, hiK - loK)) * (subH - 8) + 4;
      const kl = (k, col) => `<path d="${bars.map((b, i) => `${i === 0 ? "M" : "L"}${sx(i).toFixed(1)},${syK(b[k]).toFixed(1)}`).join(" ")}" fill="none" stroke="${col}" stroke-width="1.25" />`;
      subSvg += kl("k", "#f59e0b") + kl("d", "#38bdf8") + kl("j", "#c084fc");
    }

    const last = bars[bars.length - 1];
    const lastDir = last.close >= last.open ? "🔴红柱上涨" : "🟢绿柱下跌";
    $("hoverReadout").textContent = `${last.date} ${lastDir} · 开:${last.open} 高:${last.high} 低:${last.low} 收:${last.close} (${last.pct >= 0 ? "+" : ""}${last.pct}%)`;
    const legendItems = [];
    if (chartCfg.showMa && chartCfg.ma5) legendItems.push(["#f59e0b", "MA5"]);
    if (chartCfg.showMa && chartCfg.ma10) legendItems.push(["#38bdf8", "MA10"]);
    if (chartCfg.showMa && chartCfg.ma20) legendItems.push(["#c084fc", "MA20"]);
    if (chartCfg.showMa && chartCfg.ma60) legendItems.push(["#10b981", "MA60"]);
    const maLegendSvg = legendItems.map(([col, lbl], idx) =>
      `<text x="${padL + idx * 44}" y="12" font-size="10" fill="${col}">${lbl}</text>`
    ).join("");

    wrap.innerHTML = `
      <svg id="chartSvg" viewBox="0 0 ${W} ${H}">
        ${grid}${guideSvg}${candles}${overlays}${markersSvg}${subSvg}${xTicksSvg}
        ${maLegendSvg}
        ${chartCfg.showBeginnerLines ? `<text x="${padL + legendItems.length * 44 + 8}" y="12" font-size="10" fill="var(--muted)">红蜡烛=涨 · 绿蜡烛=跌${klineOffset > 0 ? ` · 已左移 ${klineOffset} 根` : ""}</text>` : ""}
        <text x="${padL}" y="${subTop + 11}" font-size="10" fill="var(--muted)">${esc(subLabel)}</text>
        <line id="xHairV" x1="0" y1="${padT}" x2="0" y2="${subTop + subH}" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0" />
        <line id="xHairH" x1="${padL}" y1="0" x2="${W - padR}" y2="0" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0" />
        <g id="xDatePill" opacity="0"><rect x="0" y="${H - 16}" width="74" height="15" rx="2" fill="var(--accent)" /><text x="37" y="${H - 5}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#fff"></text></g>
        <g id="yPricePill" opacity="0"><rect x="1" y="-7" width="52" height="14" rx="2" fill="var(--brand)" /><text x="27" y="3" text-anchor="middle" font-size="9.5" font-weight="700" fill="#fff"></text></g>
      </svg>
      <div id="magnifierLens" class="magnifier-lens hidden"></div>
    `;

    const svg = $("chartSvg"), xv = $("xHairV"), xh = $("xHairH"), xdp = $("xDatePill"), ypp = $("yPricePill"), lens = $("magnifierLens");
    const xdpTxt = xdp.querySelector("text"), yppTxt = ypp.querySelector("text");
    let rectCache = null, rafId = 0, lastClientX = 0;
    let dragging = false, dragStartX = 0, dragStartOffset = 0;

    function updateMagnifier(idx, pxX) {
      if (!chartCfg.magnifier) { lens.classList.add("hidden"); return; }
      const loI = Math.max(0, idx - 4), hiI = Math.min(bars.length - 1, idx + 4);
      const win = bars.slice(loI, hiI + 1);
      const focus = bars[idx];
      if (!win.length || !focus) return;
      const mLo = Math.min(...win.map((x) => x.low)), mHi = Math.max(...win.map((x) => x.high));
      const span = Math.max(0.01, mHi - mLo);
      const mW = 230, mH = 100, mStep = mW / win.length, mCw = Math.max(8, mStep * 0.62);
      const mSy = (v) => 8 + (1 - (v - mLo) / span) * (mH - 16);
      const mCandles = win.map((w, k) => {
        const cx = k * mStep + mStep / 2, isF = (loI + k) === idx;
        const col = w.close >= w.open ? "var(--up)" : "var(--down)";
        const bg = isF ? `<rect x="${(cx - mStep / 2).toFixed(1)}" y="0" width="${mStep.toFixed(1)}" height="${mH}" fill="rgba(47,125,246,0.16)" />` : "";
        return `${bg}<line x1="${cx.toFixed(1)}" y1="${mSy(w.high).toFixed(1)}" x2="${cx.toFixed(1)}" y2="${mSy(w.low).toFixed(1)}" stroke="${col}" stroke-width="1.6" /><rect x="${(cx - mCw / 2).toFixed(1)}" y="${Math.min(mSy(w.open), mSy(w.close)).toFixed(1)}" width="${mCw.toFixed(1)}" height="${Math.max(2, Math.abs(mSy(w.close) - mSy(w.open))).toFixed(1)}" fill="${col}" />`;
      }).join("");
      const dirCls = focus.close >= focus.open ? "up" : "down";
      lens.innerHTML = `
        <div class="mag-head"><span>🔍 ${esc(focus.date)}</span><span class="${dirCls}">${focus.pct >= 0 ? "+" : ""}${focus.pct}%</span></div>
        <svg class="mag-svg" viewBox="0 0 ${mW} ${mH}">${mCandles}</svg>
        <div class="mag-kv">
          <span>开 ${focus.open}</span><span class="${dirCls}">收 ${focus.close}</span>
          <span>高 ${focus.high}</span><span>低 ${focus.low}</span>
          <span>MA5 ${focus.ma5 ?? "--"}</span><span>MA20 ${focus.ma20 ?? "--"}</span>
        </div>
      `;
      lens.style.left = pxX > W * 0.55 ? "62px" : "auto";
      lens.style.right = pxX > W * 0.55 ? "auto" : "20px";
      lens.classList.remove("hidden");
    }

    svg.addEventListener("mouseenter", () => { rectCache = svg.getBoundingClientRect(); });
    svg.addEventListener("mousedown", (ev) => {
      if (ev.button !== 0) return;
      dragging = true; dragStartX = ev.clientX; dragStartOffset = klineOffset;
      svg.style.cursor = "grabbing";
    });
    svg.addEventListener("dblclick", () => { klineOffset = 0; klineBarsCount = 60; renderChart(); });
    svg.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const delta = ev.deltaY > 0 ? 12 : -12;
      const next = Math.max(15, Math.min(allBars.length, klineBarsCount + delta));
      if (next !== klineBarsCount) {
        klineBarsCount = next;
        renderChart();
      }
    }, { passive: false });
    svg.addEventListener("mousemove", (ev) => {
      lastClientX = ev.clientX;
      if (dragging) {
        const rect = rectCache || svg.getBoundingClientRect();
        const pxPerBar = Math.max(3, (rect.width * (W - padL - padR) / W) / bars.length);
        const shift = Math.round((ev.clientX - dragStartX) / pxPerBar);
        const nxt = Math.max(0, Math.min(Math.max(0, allBars.length - visCount), dragStartOffset + shift));
        if (nxt !== klineOffset) {
          klineOffset = nxt;
          renderChart();
        }
        return;
      }
      if (rafId) return;
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        const rect = rectCache || svg.getBoundingClientRect();
        if (!rect.width) return;
        const rx = ((lastClientX - rect.left) / rect.width) * W;
        const idx = Math.max(0, Math.min(bars.length - 1, Math.floor((rx - padL) / step)));
        const b = bars[idx];
        if (!b) return;
        const pxX = sx(idx), pxY = sy(b.close);
        xv.setAttribute("x1", pxX); xv.setAttribute("x2", pxX); xv.setAttribute("opacity", "0.75");
        xh.setAttribute("y1", pxY); xh.setAttribute("y2", pxY); xh.setAttribute("opacity", "0.55");
        const pillX = Math.max(padL, Math.min(W - padR - 74, pxX - 37));
        xdp.setAttribute("transform", `translate(${pillX.toFixed(1)},0)`);
        xdp.setAttribute("opacity", "1");
        xdpTxt.textContent = b.date;
        ypp.setAttribute("transform", `translate(0,${Math.max(padT + 7, Math.min(padT + mainH - 7, pxY)).toFixed(1)})`);
        ypp.setAttribute("opacity", "1");
        yppTxt.textContent = Number(b.close).toFixed(digits);
        updateMagnifier(idx, pxX);
        let extra = `MA5:${b.ma5 ?? "--"} MA20:${b.ma20 ?? "--"}`;
        if (subChart === "macd") extra = `DIF:${b.dif} DEA:${b.dea} MACD:${b.macd}`;
        else if (subChart === "rsi") extra = `RSI6:${b.rsi6 ?? "--"} RSI14:${b.rsi14 ?? "--"}`;
        else if (subChart === "kdj") extra = `K:${b.k} D:${b.d} J:${b.j}`;
        const dirWord = b.close >= b.open ? "🔴红涨" : "🟢绿跌";
        $("hoverReadout").textContent = `${b.date} ${dirWord} 开:${b.open} 高:${b.high} 低:${b.low} 收:${b.close} (${b.pct >= 0 ? "+" : ""}${b.pct}%)  ${extra}`;
      });
    });
    const endDrag = () => { dragging = false; svg.style.cursor = "crosshair"; };
    svg.addEventListener("mouseup", endDrag);
    svg.addEventListener("mouseleave", () => {
      endDrag(); rectCache = null;
      xv.setAttribute("opacity", "0"); xh.setAttribute("opacity", "0");
      xdp.setAttribute("opacity", "0"); ypp.setAttribute("opacity", "0");
      lens.classList.add("hidden");
    });
  }

  /* -------------------- Tab: Guba Pure Topic Buzz -------------------- */
  function renderBuzzTab() {
    const d = buzzData;
    if (!d || !d.items?.length) return;
    $("buzzMetaTitle").textContent = d.meta?.label || "股吧话题热榜";
    $("buzzMetaDesc").textContent = d.meta?.desc || "";
    $("buzzTimingBadge").textContent = `${d.source} · ${d.as_of || ""} (${d.elapsed_s ?? 0}s)`;
    $("buzzCountBadge").textContent = `共统计 ${d.items.length} 只全网热门讨论标的（统计窗口 ${d.meta?.days || 1} 天）`;

    // Top 3 Podium
    const top3 = d.items.slice(0, 3);
    $("buzzPodium").innerHTML = top3.map((it, i) => `
      <div class="podium-card p-${i + 1}" data-pick-code="${esc(it.code)}">
        <div class="podium-top">
          <div class="podium-name">
            <span class="rk rk-${i + 1}">#${it.rank}</span>
            <span>${esc(it.name)}</span>
            ${badgesHtml(it)}
          </div>
          <span class="mono ${signCls(it.pct)}" style="font-weight:800">${it.pct !== null && it.pct !== undefined ? `${it.pct >= 0 ? "+" : ""}${fmt(it.pct, 2)}%` : "--"}</span>
        </div>
        <div class="podium-stats">
          <span>话题分 <b class="up">${it.buzz_score}</b></span>
          <span>${d.period === "day" ? `今日股吧 #${it.today_guba_rank}` : `Top50 霸榜 ${it.top50_days}/${it.window_days}天`}</span>
          <span class="muted">${esc(it.hot_label || "")}</span>
        </div>
        <div class="podium-tags">
          ${it.pop_tag ? `<span class="tag tag-blocked">${esc(it.pop_tag)}</span>` : ""}
          ${(it.concepts || []).map((c) => `<span class="concept-tag">${esc(c)}</span>`).join("")}
        </div>
        <div class="podium-sum">${esc(it.topic_summary || `代码 ${it.code} · 周期最高排名 #${it.best_rank} · 平均排名 #${it.avg_rank}`)}</div>
      </div>
    `).join("");

    // Full Buzz Table
    $("buzzTableBody").innerHTML = d.items.map((it) => {
      const rkCls = it.rank <= 3 ? `rk-${it.rank}` : "";
      const chgTag = it.rank_change > 0 ? `<span class="up">↑${it.rank_change}</span>` : (it.rank_change < 0 ? `<span class="down">↓${Math.abs(it.rank_change)}</span>` : `<span class="muted">—</span>`);
      const conceptHtml = (it.concepts || []).map((c) => `<span class="concept-tag">${esc(c)}</span>`).join(" ");
      return `
        <tr>
          <td><span class="rk ${rkCls}">#${it.rank}</span></td>
          <td>${badgesHtml(it)} <b>${esc(it.name)}</b> <span class="mono muted">${esc(it.code)}</span></td>
          <td class="r mono">
            <b class="${it.buzz_score >= 70 ? "up" : ""}">${it.buzz_score}</b>
            <span class="buzz-bar"><span class="buzz-bar-fill" style="width:${Math.min(100, Math.round(it.buzz_score))}%"></span></span>
          </td>
          <td class="r mono">${d.period === "day" ? `今日 #${it.today_guba_rank}` : `${it.top50_days} / ${it.window_days}天 (均#${it.avg_rank})`}</td>
          <td class="r mono">#${it.today_guba_rank} ${chgTag}</td>
          <td class="r mono muted">${esc(it.hot_label || "--")}</td>
          <td>${conceptHtml || `<span class="muted small">${esc((it.topic_summary || "热议聚焦").slice(0, 26))}</span>`}</td>
          <td class="r mono">${it.price ?? "--"}</td>
          <td class="r mono ${signCls(it.pct)}">${it.pct !== null && it.pct !== undefined ? `${it.pct >= 0 ? "+" : ""}${fmt(it.pct, 2)}%` : "--"}</td>
          <td>
            <button class="btn btn-xs btn-primary" data-pick-code="${esc(it.code)}">看K线</button>
            <button class="btn btn-xs" data-search-add="${esc(it.code)}">+自选</button>
          </td>
        </tr>
      `;
    }).join("");
  }

  /* -------------------- Tab 2: MMORPG 5-Class Character Hall -------------------- */
  function renderClassesTab() {
    const presets = S?.presets || [];
    if (!draftStats && S?.profile) {
      draftStats = { ...S.profile.stats };
      draftPreset = S.profile.preset || "paladin";
      draftName = S.profile.name || "圣骑士 · 攻守均衡流";
      $("customNoteInput").value = S.profile.custom_note || "";
    }

    $("classRosterGrid").innerHTML = presets.map((p) => `
      <button type="button" class="class-card ${draftPreset === p.id ? "active" : ""}" data-preset="${esc(p.id)}">
        <img src="${esc(p.avatar || "./assets/class_paladin.jpg")}" loading="lazy" alt="${esc(p.name)}" />
        <div class="class-card-foot">
          <div class="class-card-top">
            <span class="class-card-name">${esc(p.short_name || p.name)}</span>
            <span class="class-card-role">${esc(p.role || "流派")}</span>
          </div>
          <div class="class-card-sub">${esc(p.tagline || "")}</div>
        </div>
      </button>
    `).join("");

    const active = presets.find((p) => p.id === draftPreset) || presets[2] || presets[0];
    if (active) {
      $("heroClassImg").src = active.avatar || "./assets/class_paladin.jpg";
      $("heroRoleBadge").textContent = active.role || "自定义";
      const diff = Number(active.difficulty || 3);
      $("heroDiffStars").textContent = "★".repeat(diff) + "☆".repeat(Math.max(0, 5 - diff));
      $("heroClassName").textContent = draftPreset === "custom" ? `自定义微调（基于 ${active.short_name}）` : active.name;
      $("heroTagline").textContent = active.tagline || "";
      $("heroSkillText").textContent = active.signature_skill || "";
    }

    const meta = S?.stat_meta || [];
    const total = Object.values(draftStats || {}).reduce((a, b) => a + Number(b || 0), 0);
    $("budgetPill").textContent = `总属性 ${total} / 60`;
    // Build slider DOM only once or when preset switches — never tear down while dragging!
    const sliderBox = $("rpgSlidersBox");
    if (sliderBox.dataset.built !== "1") {
      sliderBox.innerHTML = meta.map((m) => `
        <div class="srow">
          <span><b>${esc(m.code)}</b> ${esc(m.name || m.label)}</span>
          <input type="range" min="1" max="10" value="${draftStats[m.key] ?? 6}" data-stat="${esc(m.key)}" />
          <span class="mono r"><b data-stat-val="${esc(m.key)}">${draftStats[m.key] ?? 6}</b></span>
          <div class="sdesc">${esc(m.desc || "")}</div>
        </div>
      `).join("");
      sliderBox.dataset.built = "1";
    } else {
      meta.forEach((m) => {
        const inp = sliderBox.querySelector(`input[data-stat="${m.key}"]`);
        const lbl = sliderBox.querySelector(`[data-stat-val="${m.key}"]`);
        if (inp && document.activeElement !== inp) inp.value = String(draftStats[m.key] ?? 6);
        if (lbl) lbl.textContent = String(draftStats[m.key] ?? 6);
      });
    }

    renderHeroRadar(meta, draftStats || {});
    renderDerivedParams(draftStats || S?.profile?.stats);
  }

  function renderHeroRadar(meta, stats) {
    const cx = 135, cy = 98, R = 68, n = meta.length || 6;
    const pt = (i, frac) => {
      const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
      return [cx + Math.cos(a) * R * frac, cy + Math.sin(a) * R * frac];
    };
    const rings = [0.33, 0.66, 1].map((f) =>
      `<polygon points="${meta.map((_, i) => pt(i, f).map((x) => x.toFixed(1)).join(",")).join(" ")}" fill="none" stroke="var(--border-strong)" stroke-width="1" />`
    ).join("");
    const poly = meta.map((m, i) => pt(i, Math.max(0.1, (stats[m.key] || 5) / 10)).map((x) => x.toFixed(1)).join(",")).join(" ");
    const labels = meta.map((m, i) => {
      const [x, y] = pt(i, 1.24);
      return `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="middle" dominant-baseline="middle" font-size="10.5" font-weight="700" fill="var(--ink-2)">${esc(m.code)}</text>`;
    }).join("");
    $("heroRadarBox").innerHTML = `<svg viewBox="0 0 270 196">${rings}<polygon points="${poly}" fill="rgba(242,54,69,0.22)" stroke="var(--brand)" stroke-width="1.8" />${labels}</svg>`;
  }

  /* -------------------- Tab 3: Sectors & Screener -------------------- */
  function renderSectors() {
    const el = $("sectorHeatmap");
    const secs = overview?.sector_etfs || S?.last_scan?.gates?.G2_industry?.sector_etfs || [];
    if (!secs.length) { el.innerHTML = `<div class="muted small">点击「↻ 刷新」加载 15 大行业 ETF 强弱。</div>`; return; }
    el.innerHTML = secs.map((s) => `
      <div class="sec-tile ${s.pct > 0 ? "is-up" : (s.pct < 0 ? "is-down" : "")}" data-pick-code="${esc(s.code)}">
        <div class="sec-name">${esc(s.name)}</div>
        <div class="sec-pct ${signCls(s.pct)}">${s.pct >= 0 ? "+" : ""}${fmt(s.pct, 2)}%</div>
        <div class="mono muted" style="font-size:10.5px;">${esc(s.code)}</div>
      </div>
    `).join("");
  }

  function renderScreenerTable() {
    const rows = screenerBoard === "full"
      ? (fullBoard?.items || [])
      : (S?.last_scan?.candidates || S?.history?.candidates || []).map((c, i) => ({ ...c, rank: i + 1 }));
    $("screenerMeta").textContent = screenerBoard === "full"
      ? `全市场实时活跃榜 (${fullBoard?.source || "--"}) · 共 ${rows.length} 只`
      : `观察池动量精排 · 共 ${rows.length} 只`;

    $("screenerTableBody").innerHTML = rows.map((c, i) => {
      const rk = c.rank || i + 1;
      const rkCls = rk <= 3 ? `rk-${rk}` : "";
      return `
        <tr>
          <td><span class="rk ${rkCls}">#${rk}</span></td>
          <td>${badgesHtml(c)} <b class="mono">${esc(c.code)}</b></td>
          <td>${esc(c.name || c.code)}</td>
          <td class="r mono">${esc(c.price ?? "--")}</td>
          <td class="r mono ${signCls(c.pct)}">${Number(c.pct || 0) >= 0 ? "+" : ""}${fmt(c.pct, 2)}%</td>
          <td class="r mono">${esc(c.vr ?? "--")}</td>
          <td class="r mono muted">${c.turnover_pct !== undefined && c.turnover_pct !== null ? `${c.turnover_pct}%` : "--"}</td>
          <td class="r mono muted">${c.amount_wan ? `${fmt(c.amount_wan / 10000, 2)}亿` : "--"}</td>
          <td class="r mono"><b class="${(c.score || 0) >= 70 ? "up" : ""}">${esc(c.score ?? "--")}分</b></td>
          <td><span class="tag ${c.verdict === "BLOCK" ? "tag-blocked" : "tag-pass"}">${esc(VERDICT_MAP[c.verdict] || c.verdict || "--")}</span></td>
          <td>
            <button class="btn btn-xs btn-primary" data-pick-code="${esc(c.code)}">看K线</button>
            <button class="btn btn-xs" data-search-add="${esc(c.code)}">+自选</button>
          </td>
        </tr>
      `;
    }).join("");
  }

  /* -------------------- Tab 4: Real Historical Replay -------------------- */
  function renderReplayTab() {
    const h = S?.history || {};
    const acc = h.account || {};
    const sel = $("scenarioSelect");
    if (!sel.options.length && S?.scenarios) {
      sel.innerHTML = S.scenarios.map((sc) => `<option value="${esc(sc.id)}">${esc(sc.name)}</option>`).join("");
    }
    if (h.scenario) sel.value = h.scenario;
    const isCustom = sel.value === "custom_range";
    $("customStartDate").classList.toggle("hidden", !isCustom);
    $("customEndDate").classList.toggle("hidden", !isCustom);

    $("replaySourcePill").textContent = h.data_source?.startsWith("real_")
      ? `✅ 真实前复权日线 (${h.data_source})`
      : `⚠️ 离线回退切片（点「载入真实历史」联网拉取）`;
    $("replayDateRange").textContent = h.date_range ? `${h.date_range[0]} ~ ${h.date_range[1]}（基准：${h.benchmark_name}）` : "--";
    $("replayProgress").textContent = `当前 ${h.date || "--"} · 第 ${h.day_index || 0} / ${h.total_days || 0} 日`;

    $("rpAssets").textContent = `¥${fmt(acc.total_assets, 0)}`;
    $("rpCash").textContent = `可用现金 ¥${fmt(acc.cash, 0)}`;
    $("rpPnl").textContent = `${Number(acc.pnl_pct || 0) >= 0 ? "+" : ""}${fmt(acc.pnl_pct, 2)}%`;
    $("rpPnl").className = `kpi-v mono ${signCls(acc.pnl_pct)}`;
    $("rpAlpha").textContent = `跑赢${h.benchmark_name || "基准"} ${Number(acc.alpha_pct || 0) >= 0 ? "+" : ""}${fmt(acc.alpha_pct, 2)}%`;
    $("rpEquity").textContent = `${fmt(acc.equity_pct, 1)}%`;
    const band = S?.profile?.params?.target_equity_band || [0.5, 0.8];
    $("rpBand").textContent = `目标仓位 ${Math.round(band[0] * 100)}% ~ ${Math.round(band[1] * 100)}%`;
    $("rpMdd").textContent = `${fmt(acc.max_drawdown_pct, 2)}%`;
    $("rpMdd").className = `kpi-v mono ${Number(acc.max_drawdown_pct || 0) < -5 ? "down" : ""}`;

    renderEquitySvg("equitySvgWrap", h.equity_curve || [], 520, 220);

    const cmp = S?.compare;
    $("compareCard").classList.toggle("hidden", !cmp);
    if (cmp && cmp.results) {
      $("compareMeta").textContent = `${cmp.date_range?.[0]} ~ ${cmp.date_range?.[1]}（${cmp.days} 日 · 基准 ${cmp.bench_pct >= 0 ? "+" : ""}${cmp.bench_pct}%）`;
      $("compareTableBody").innerHTML = cmp.results.map((r, i) => `
        <tr class="${r.is_custom ? "hl-row" : ""}">
          <td><span class="rk ${i < 3 ? `rk-${i + 1}` : ""}">#${i + 1}</span></td>
          <td>${esc(r.name)}</td>
          <td class="r mono ${signCls(r.pnl_pct)}">${r.pnl_pct >= 0 ? "+" : ""}${fmt(r.pnl_pct, 2)}%</td>
          <td class="r mono ${signCls(r.alpha_pct)}">${r.alpha_pct >= 0 ? "+" : ""}${fmt(r.alpha_pct, 2)}%</td>
          <td class="r mono down">${fmt(r.max_drawdown_pct, 2)}%</td>
          <td class="r mono">${fmt(r.return_dd_ratio, 2)}</td>
          <td class="r mono">${r.win_rate_pct !== null ? `${r.win_rate_pct}%` : "--"}</td>
          <td class="r mono">${r.trades_count}</td>
          <td class="r mono">${r.final_equity_pct}%</td>
        </tr>
      `).join("");
    }

    const pos = h.positions || [];
    $("rpPositionsBody").innerHTML = pos.length
      ? pos.map((p) => `
          <tr>
            <td><button class="btn btn-xs" data-pick-sim="${esc(p.code)}">${esc(p.code)} ${esc(p.name)}</button></td>
            <td class="r mono">${p.shares}</td>
            <td class="r mono">${p.avg_cost}</td>
            <td class="r mono">${p.price}</td>
            <td class="r mono ${signCls(p.pnl_pct)}">${p.pnl_pct >= 0 ? "+" : ""}${p.pnl_pct}%</td>
            <td class="r mono">${p.dist_to_stop_pp >= 0 ? "+" : ""}${p.dist_to_stop_pp}pp</td>
          </tr>
        `).join("")
      : `<tr><td colspan="6" class="muted">当前回测空仓，点击「+1 日 (AI)」或「▶ 自动播放」体验真实历史演练。</td></tr>`;
  }

  function renderEquitySvg(elId, curve, W, H) {
    const el = $(elId);
    if (!curve || curve.length < 2) { el.innerHTML = `<div class="muted small" style="padding:16px;">推进至少 2 个交易日后绘制净值曲线。</div>`; return; }
    const padL = 40, padR = 12, padT = 12, padB = 20;
    const vals = curve.flatMap((c) => [Number(c.pnl_pct || 0), Number(c.bench_pct || 0), 0]);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (hi - lo < 2) { hi += 1; lo -= 1; }
    const sx = (i) => padL + (i / (curve.length - 1)) * (W - padL - padR);
    const sy = (v) => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);
    const line = (k) => curve.map((c, i) => `${i === 0 ? "M" : "L"}${sx(i).toFixed(1)},${sy(Number(c[k] || 0)).toFixed(1)}`).join(" ");
    const zY = sy(0);
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}"><line x1="${padL}" y1="${zY}" x2="${W - padR}" y2="${zY}" stroke="var(--muted)" stroke-dasharray="4 3" opacity="0.5"/><text x="4" y="${padT + 8}" font-size="10" fill="var(--muted)">${hi.toFixed(1)}%</text><text x="4" y="${H - padB}" font-size="10" fill="var(--muted)">${lo.toFixed(1)}%</text><path d="${line("bench_pct")}" fill="none" stroke="var(--muted)" stroke-width="1.4" stroke-dasharray="4 3"/><path d="${line("pnl_pct")}" fill="none" stroke="var(--accent)" stroke-width="2"/><text x="${padL}" y="${H - 4}" font-size="10" fill="var(--muted)">${esc(curve[0].date)}</text><text x="${W - padR - 62}" y="${H - 4}" font-size="10" fill="var(--muted)">${esc(curve[curve.length - 1].date)}</text></svg>`;
  }

  /* -------------------- Tab 5: Account -------------------- */
  function renderAccountTab() {
    const sel = $("entryModeSelect");
    if (!sel.options.length && S?.entry_options) {
      sel.innerHTML = S.entry_options.map((o) => `<option value="${esc(o.id)}">${esc(o.name)}</option>`).join("");
    }
    const mode = S?.entry?.mode || "builtin_history";
    sel.value = mode;
    const isPort = mode === "port_http";
    $("portConfigPanel").classList.toggle("hidden", !isPort);
    if (isPort) { $("inpPortHost").value = S.entry.host || "127.0.0.1"; $("inpPortNum").value = S.entry.port || 9000; }

    const view = mode === "local_paper" ? (S?.paper || {}) : (S?.history || {});
    const acc = view.account || {};
    $("accTitle").textContent = (S?.entry_options || []).find((o) => o.id === mode)?.name || "模拟盘账户";
    $("accTotalAssets").textContent = fmt(acc.total_assets, 2);
    $("accTotalPnl").textContent = `${Number(acc.pnl_amount || 0) >= 0 ? "+" : ""}${fmt(acc.pnl_amount, 2)}`;
    $("accTotalPnl").className = `asset-num mono ${signCls(acc.pnl_amount)}`;
    $("accMarketVal").textContent = fmt(acc.market_value, 2);
    const dp = acc.day_pnl_amount ?? 0, dpp = acc.day_pnl_pct ?? 0;
    $("accDayPnl").textContent = `${dp >= 0 ? "+" : ""}${fmt(dp, 2)} (${dpp >= 0 ? "+" : ""}${fmt(dpp, 2)}%)`;
    $("accDayPnl").className = `asset-num mono ${signCls(dp)}`;

    $("periodPnlVal").textContent = `${Number(acc.pnl_amount || 0) >= 0 ? "+" : ""}${fmt(acc.pnl_amount, 2)}`;
    $("periodPnlVal").className = `period-big mono ${signCls(acc.pnl_amount)}`;
    $("periodBenchText").innerHTML = `收益率 <b class="${signCls(acc.pnl_pct)}">${Number(acc.pnl_pct || 0) >= 0 ? "+" : ""}${fmt(acc.pnl_pct, 2)}%</b> · 跑赢${esc(S?.history?.benchmark_name || "上证指数")} <b class="${signCls(acc.alpha_pct)}">${Number(acc.alpha_pct || 0) >= 0 ? "+" : ""}${fmt(acc.alpha_pct, 2)}%</b>`;

    const curve = S?.history?.equity_curve || [];
    const sp = $("miniSparkline");
    if (curve.length >= 2) {
      const W = 185, H = 56, vals = curve.map((c) => Number(c.pnl_pct || 0)).concat([0]);
      let lo = Math.min(...vals), hi = Math.max(...vals);
      if (hi - lo < 1) { hi += 0.5; lo -= 0.5; }
      const sx = (i) => 5 + (i / (curve.length - 1)) * (W - 12);
      const sy = (v) => 7 + (1 - (v - lo) / (hi - lo)) * (H - 14);
      const dPath = curve.map((c, i) => `${i === 0 ? "M" : "L"}${sx(i).toFixed(1)},${sy(Number(c.pnl_pct || 0)).toFixed(1)}`).join(" ");
      sp.innerHTML = `<svg viewBox="0 0 ${W} ${H}"><line x1="4" y1="${sy(0)}" x2="${W - 4}" y2="${sy(0)}" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0.45"/><path d="${dPath}" fill="none" stroke="var(--accent)" stroke-width="1.8"/></svg>`;
    } else sp.innerHTML = "";

    const trades = view.trades || [];
    $("accTradesBody").innerHTML = trades.length
      ? trades.map((t) => `
          <tr>
            <td class="mono">${esc(t.date)}</td>
            <td><span class="tag ${t.side === "buy" ? "tag-blocked" : "tag-pass"}">${t.side === "buy" ? "BUY · 买入" : "SELL · 卖出"}</span></td>
            <td class="mono">${esc(t.code)}</td>
            <td>${esc(t.name)}</td>
            <td class="r mono">${t.price}</td>
            <td class="r mono">${t.shares}</td>
            <td class="r mono">${fmt(t.amount, 0)}</td>
            <td class="r mono ${signCls(t.pnl)}">${t.pnl !== undefined ? `${t.pnl >= 0 ? "+" : ""}${fmt(t.pnl, 0)}` : "--"}</td>
            <td class="muted">${esc(t.reason || "")}</td>
          </tr>
        `).join("")
      : `<tr><td colspan="9" class="muted">暂无模拟成交记录。</td></tr>`;
  }

  /* -------------------- Tab 6: DSH Monitor -------------------- */
  function renderDshTab() {
    const rules = S?.triggers || [];
    $("triggerRulesChips").innerHTML = rules.length
      ? rules.map((r) => `<span class="chip"><b class="mono">${esc(r.code)}</b> ${esc(r.kind_label)} ${esc(r.threshold)}<button class="x" data-del-trg="${esc(r.id)}">×</button></span>`).join("")
      : `<span class="muted small">暂无条件告警规则。</span>`;

    const evs = S?.trigger_events || [];
    $("triggerEventsBody").innerHTML = evs.length
      ? evs.map((ev) => `
          <tr>
            <td class="mono">${esc((ev.ts || "").slice(5))}</td>
            <td><button class="btn btn-xs" data-pick-code="${esc(ev.code)}">${esc(ev.code)}</button></td>
            <td>${esc(ev.kind_label)} ${ev.threshold}</td>
            <td class="r mono">${ev.observed}</td>
            <td><span class="tag ${ev.state === "pending" ? "tag-pending" : "tag-src"}">${ev.state === "pending" ? "PENDING · 待处理" : "ACK · 已确认"}</span></td>
            <td>${ev.state === "pending" ? `<button class="btn btn-xs btn-primary" data-ack-ev="${esc(ev.id)}">确认(Ack)</button>` : "已确认"}</td>
          </tr>
        `).join("")
      : `<tr><td colspan="6" class="muted">尚无触发事件。</td></tr>`;

    const aud = S?.audit_stream || [];
    const filtered = auditFilter === "ALL" ? aud : aud.filter((a) => (a.source || "").toUpperCase() === auditFilter);
    $("auditStreamBody").innerHTML = filtered.length
      ? filtered.map((a) => `
          <tr>
            <td class="mono">${esc((a.ts || "").slice(11))}</td>
            <td><span class="tag tag-src">${esc(a.source)}</span></td>
            <td class="mono">${esc(a.tool)}</td>
            <td><span class="tag ${a.guard_verdict === "pass" ? "tag-pass" : "tag-blocked"}">${a.guard_verdict === "pass" ? "PASS · 放行" : `${esc((a.guard_verdict || "blocked").toUpperCase())} · 拦截`}</span></td>
            <td class="r mono muted">${a.duration_ms ?? 0}ms</td>
            <td class="muted">${esc(a.detail || "")}</td>
          </tr>
        `).join("")
      : `<tr><td colspan="6" class="muted">暂无审计记录。</td></tr>`;

    if (S?.last_review) {
      $("reviewPathHint").textContent = `最近复盘已落盘：${S.last_review.path}`;
      $("reviewOrPromptBox").value = S.last_review.markdown || "";
    } else if (!$("reviewOrPromptBox").value) {
      $("reviewPathHint").textContent = "当前展示同步给 DSH 的职业风控指令（点击「导出 Markdown 复盘」切换为复盘报告）：";
      $("reviewOrPromptBox").value = S?.dsh_prompt || "";
    }
  }

  /* -------------------- Foolproof Order Risk Calculator -------------------- */
  function updateOrderRiskPreview() {
    const el = $("orderRiskPreview");
    if (!el) return;
    const code = ($("ordCode").value || "").trim();
    const shares = Math.max(0, Number($("ordShares").value || 0));
    const q = liveQuotesMap[code] || (techData?.code === code ? (techData.quote || techData.latest) : null);
    const px = Number(q?.price ?? q?.close ?? 0);
    if (!px || !shares) {
      el.textContent = "输入 6 位代码与股数，肥鱼自动帮你算花费和最大止损额";
      return;
    }
    const cost = px * shares;
    const p = S?.profile?.params || {};
    const stopPct = code.startsWith("30") || code.startsWith("688")
      ? Math.abs(Number(p.hard_stop_20cm_pct || -10))
      : (code.startsWith("5") || code.startsWith("15") || code.startsWith("16")
        ? Math.abs(Number(p.hard_stop_etf_pct || -6))
        : Math.abs(Number(p.hard_stop_stock_pct || -7)));
    const maxLoss = cost * (stopPct / 100);
    el.textContent = `估花 ¥${fmt(cost, 0)} · 若触及 -${stopPct}% 止损线最多亏约 ¥${fmt(maxLoss, 0)}`;
  }

  /* -------------------- Hot-Update & DSH Guard Control -------------------- */
  async function loadUpdaterStatus() {
    const badge = $("updaterStatusBadge");
    if (!badge) return;
    try {
      const st = await api("/updater/status");
      if (!bootVersion && st.version) bootVersion = st.version;
      else if (bootVersion && st.version && st.version !== bootVersion) {
        $("hotUpdateMsg").textContent = `✨ 插件已热更新至 v${st.version}（原 v${bootVersion}），点击刷新加载最新界面`;
        $("hotUpdateBanner").classList.remove("hidden");
      }
      badge.textContent = st.ok ? `v${st.version} · ${st.guard_ok ? "🛡️ 挂载完整" : "⚠️ 需修复挂载"}` : "仅 DSH 宿主模式可用";
      $("updaterMetaGrid").innerHTML = [
        ["当前运行版本", `v${st.version || "--"}`],
        ["独立用户数据目录", st.runtime_dir || S?.runtime_dir || "--"],
        ["Python 零依赖引擎", st.python_bin || "stdlib"],
        ["可回滚快照数", `${(st.backups || []).length} 个`],
      ].map(([k, v]) => `<div class="pbox"><span class="muted">${k}</span><b style="word-break:break-all;font-size:11px">${esc(v)}</b></div>`).join("");
    } catch {
      badge.textContent = "独立直启模式";
      $("updaterMetaGrid").innerHTML = `
        <div class="pbox"><span class="muted">当前运行模式</span><b>Python 本地直启</b></div>
        <div class="pbox"><span class="muted">独立数据目录</span><b style="word-break:break-all;font-size:11px">${esc(S?.runtime_dir || "~/.dsh/auto-trade-data")}</b></div>
      `;
    }
  }

  function syncChartSettingsUI() {
    $("chkShowMa").checked = chartCfg.showMa;
    $("chkMa5").checked = chartCfg.ma5;
    $("chkMa10").checked = chartCfg.ma10;
    $("chkMa20").checked = chartCfg.ma20;
    $("chkMa60").checked = chartCfg.ma60;
    $("chkBoll").checked = chartCfg.showBoll;
    $("chkPosLines").checked = chartCfg.showPosLines;
    $("btnBeginnerLines").classList.toggle("active", chartCfg.showBeginnerLines);
    $("btnMagnifier").classList.toggle("active", chartCfg.magnifier);
  }

  /* -------------------- Events & Wiring -------------------- */
  function switchTab(id) {
    activeTab = id;
    document.querySelectorAll(".nav-tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === id));
    document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("active", p.id === `tab-${id}`));
    if (id === "buzz" && !buzzData) loadBuzz(buzzPeriod);
    if (id === "sentiment" && !sentimentData) loadSentiment(rotationKind);
    if (id === "dsh") loadUpdaterStatus();
  }

  async function openDoctor(withNet = false) {
    $("doctorModal").classList.remove("hidden");
    $("doctorMeta").textContent = "自检运行中…";
    try {
      const d = await api(`/api/doctor?network=${withNet ? "1" : "0"}`);
      $("doctorMeta").textContent = `v${d.version} · OK ${d.summary.ok} / WARN ${d.summary.warn} / FAIL ${d.summary.fail} · ${d.checked_at}`;
      $("doctorList").innerHTML = (d.checks || []).map((c) => `
        <div class="doc-row">
          <div><b>${esc(c.name)}</b><div class="small muted">${esc(c.detail)}</div>${c.hint ? `<div class="small muted">建议：${esc(c.hint)}</div>` : ""}</div>
          <span class="tag ${c.status === "ok" ? "tag-pass" : (c.status === "warn" ? "tag-pending" : "tag-blocked")}">${esc(c.status.toUpperCase())}</span>
        </div>
      `).join("");
    } catch (err) { $("doctorMeta").textContent = `自检失败：${friendlyError(err.message)}`; }
  }

  function setupAutoRefresh() {
    clearInterval(refreshTimer);
    const rawMs = Number($("autoRefreshSelect").value || 0);
    if (rawMs > 0) {
      // Off-market power-saving: slow down polling to 60s when exchange is closed
      const marketOpen = Boolean(S?.session?.open);
      const effectiveMs = marketOpen ? rawMs : Math.max(60000, rawMs * 4);
      refreshTimer = setInterval(() => {
        if (document.hidden) return;
        if (activeTab === "monitor" || activeTab === "screener") {
          loadOverview(false);
          loadQuotes(false);
          if (qlistMode === "full") loadFullBoard(false);
          if (activeTab === "monitor" && techPeriod === "intraday" && selectedCode) loadTech(selectedCode, "live");
        }
      }, effectiveMs);
    }
  }

  function bindEvents() {
    document.querySelectorAll(".nav-tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    $("btnDayNight").addEventListener("click", () => applyTheme((document.documentElement.getAttribute("data-theme") || "dark") === "dark" ? "light" : "dark"));
    $("btnRefreshNow").addEventListener("click", () => { loadAll(true, true); toast("已强制拉取最新实时行情"); });
    $("btnGlossaryOpen").addEventListener("click", openGlossary);
    $("glossarySearch").addEventListener("input", (e) => renderGlossary(e.target.value));
    $("btnTourOpen").addEventListener("click", () => renderTourStep(0));
    $("tourSkip").addEventListener("click", endTour);
    $("tourPrev").addEventListener("click", () => renderTourStep(tourIdx - 1));
    $("tourNext").addEventListener("click", () => renderTourStep(tourIdx + 1));
    $("autoRefreshSelect").addEventListener("change", setupAutoRefresh);
    $("btnDoctorTop").addEventListener("click", () => openDoctor(false));
    $("btnDoctorNet").addEventListener("click", () => openDoctor(true));
    document.querySelectorAll("[data-close-modal]").forEach((el) => el.addEventListener("click", () => $(el.dataset.closeModal).classList.add("hidden")));

    // Hover + Click-to-Pin `?` ELI5 Popover delegation
    document.addEventListener("mouseover", (e) => {
      const q = e.target.closest("[data-eli5]");
      if (q && !eli5Pinned) showEli5(q.dataset.eli5, q, false);
      if (e.target.closest("#eli5Popover")) clearTimeout(eli5HideTimer);
    });
    document.addEventListener("mouseout", (e) => {
      if (e.target.closest("[data-eli5]") || e.target.closest("#eli5Popover")) scheduleHideEli5();
    });
    $("eli5CloseBtn").addEventListener("click", () => hideEli5(true));
    document.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName || "").toUpperCase();
      const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if (e.key === "Escape") {
        hideEli5(true);
        $("glossaryModal").classList.add("hidden");
        $("doctorModal").classList.add("hidden");
        $("chartSettingsPanel").classList.add("hidden");
        if (tourIdx >= 0) endTour();
        return;
      }
      if (tourIdx >= 0) {
        if (e.key === "ArrowRight" || e.key === "Enter") { e.preventDefault(); renderTourStep(tourIdx + 1); }
        else if (e.key === "ArrowLeft") { e.preventDefault(); renderTourStep(Math.max(0, tourIdx - 1)); }
        return;
      }
      if (inInput) return;
      if (e.key === "/") { e.preventDefault(); $("globalSearchInput").focus(); $("globalSearchInput").select(); return; }
      if (e.key === "m" || e.key === "M") {
        chartCfg.magnifier = !chartCfg.magnifier; saveChartCfg(); syncChartSettingsUI();
        toast(chartCfg.magnifier ? "🔍 已开启 K 线放大镜（悬停查看）" : "已关闭放大镜");
        return;
      }
      const pMap = { "1": "intraday", "2": "daily", "3": "weekly", "4": "monthly" };
      if (activeTab === "monitor" && pMap[e.key]) {
        techPeriod = pMap[e.key];
        document.querySelectorAll("[data-period]").forEach((x) => x.classList.toggle("active", x.dataset.period === techPeriod));
        loadTech(selectedCode, techSource);
        return;
      }
      if (activeTab === "monitor" && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        const rows = getActiveBoardRows();
        if (!rows.length) return;
        e.preventDefault();
        const cur = rows.findIndex((r) => r.code === selectedCode);
        const nxt = e.key === "ArrowDown" ? Math.min(rows.length - 1, cur + 1) : Math.max(0, cur - 1);
        if (rows[nxt]) loadTech(rows[nxt].code, "live");
      }
    });

    $("btnReloadPageNow").addEventListener("click", () => window.location.reload());

    $("btnStopToggle").addEventListener("click", async () => {
      const btn = $("btnStopToggle");
      btn.disabled = true;
      try {
        if (S?.stopped) {
          const out = await api("/api/resume?confirm=1", { method: "POST", body: JSON.stringify({ confirm: true }) });
          S = out.state; renderState(); renderPanorama();
          toast("✅ 已解除 TRADE_STOP 急停，护栏恢复待命");
        } else {
          const out = await api("/api/stop", { method: "POST", body: JSON.stringify({ reason: "ui_topbar" }) });
          S = out.state; renderState();
          toast("⛔ 已触发 TRADE_STOP 全局急停");
        }
      } catch (err) {
        toast(`急停切换失败：${friendlyError(err.message)}`);
      } finally {
        btn.disabled = false;
      }
    });

    // Global Search
    let sTimer = null;
    $("globalSearchInput").addEventListener("input", () => {
      clearTimeout(sTimer);
      const q = $("globalSearchInput").value.trim();
      const dd = $("searchDropdown");
      if (!q) { dd.classList.add("hidden"); return; }
      sTimer = setTimeout(async () => {
        try {
          const res = await api(`/api/search?q=${encodeURIComponent(q)}`);
          const items = res.items || [];
          dd.innerHTML = items.length
            ? items.map((it) => `
                <div class="search-item" data-search-pick="${esc(it.code)}">
                  <div>${badgesHtml(it)} <b>${esc(it.name)}</b> <span class="mono muted">${esc(it.code)}</span> <span class="muted small">${esc(it.board_limit || "")}</span></div>
                  <button class="btn btn-xs" data-search-add="${esc(it.code)}">+自选</button>
                </div>
              `).join("")
            : `<div class="search-item muted">未匹配到标的</div>`;
          dd.classList.remove("hidden");
        } catch { dd.classList.add("hidden"); }
      }, 220);
    });

    document.addEventListener("click", async (e) => {
      if (!e.target.closest(".search-wrap")) $("searchDropdown").classList.add("hidden");

      const qMark = e.target.closest("[data-eli5]");
      if (qMark) {
        e.stopPropagation();
        showEli5(qMark.dataset.eli5, qMark, true);
        return;
      }
      if (eli5Pinned && !e.target.closest("#eli5Popover")) hideEli5(true);

      const addBtn = e.target.closest("[data-search-add]");
      if (addBtn) {
        e.stopPropagation();
        const out = await api("/api/watchlist", { method: "POST", body: JSON.stringify({ action: "add", code: addBtn.dataset.searchAdd }) });
        S = out.state; renderState(); loadQuotes(); toast(`已加入自选 ${addBtn.dataset.searchAdd}`);
        return;
      }
      const sp = e.target.closest("[data-search-pick]");
      if (sp) { $("searchDropdown").classList.add("hidden"); switchTab("monitor"); loadTech(sp.dataset.searchPick, "live"); return; }
      const pickSim = e.target.closest("[data-pick-sim]");
      if (pickSim) { switchTab("monitor"); techPeriod = "daily"; document.querySelectorAll("[data-period]").forEach((b) => b.classList.toggle("active", b.dataset.period === "daily")); loadTech(pickSim.dataset.pickSim, "sim"); return; }
      const pick = e.target.closest("[data-pick-code]");
      if (pick && !e.target.closest("[data-eli5]")) { switchTab("monitor"); loadTech(pick.dataset.pickCode, "live"); return; }
      const delTrg = e.target.closest("[data-del-trg]");
      if (delTrg) { const out = await api("/api/triggers", { method: "POST", body: JSON.stringify({ action: "remove", id: delTrg.dataset.delTrg }) }); S = out.state; renderState(); toast("已删除告警"); return; }
      const ackEv = e.target.closest("[data-ack-ev]");
      if (ackEv) { const out = await api("/api/triggers", { method: "POST", body: JSON.stringify({ action: "ack", id: ackEv.dataset.ackEv }) }); S = out.state; renderState(); toast("已确认触发"); return; }
      const lhbBtn = e.target.closest("[data-lhb-seats]");
      if (lhbBtn) {
        loadLhbSeats(lhbBtn.dataset.lhbSeats, lhbBtn.dataset.lhbDate, lhbBtn.dataset.lhbName);
        return;
      }
      const presetBtn = e.target.closest("[data-preset]");
      if (presetBtn) {
        const p = (S?.presets || []).find((x) => x.id === presetBtn.dataset.preset);
        if (p) {
          draftPreset = p.id; draftName = p.name; draftStats = { ...p.stats };
          renderClassesTab();
          // Smooth one-click preset switch: auto-save immediately so switching 5 presets feels instant!
          try {
            const out = await api("/api/profile", {
              method: "POST",
              body: JSON.stringify({ preset: p.id, name: p.name, stats: p.stats, custom_note: $("customNoteInput").value.trim() }),
            });
            S = out.state; renderState(); loadFullBoard(); loadQuotes();
            toast(`⚔️ 已切换职业：${p.name}`);
          } catch (err) { toast(`职业切换失败：${friendlyError(err.message)}`); }
        }
        return;
      }
      const jump = e.target.closest("[data-jump-tab]");
      if (jump) switchTab(jump.dataset.jumpTab);
    });

    // Sentiment & Rotation controls
    $("btnRefreshSentiment").addEventListener("click", () => loadSentiment(rotationKind, true));
    $("rotationKindTabs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-rkind]");
      if (!b) return;
      $("rotationKindTabs").querySelectorAll(".seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      loadSentiment(b.dataset.rkind, false);
    });
    $("btnCloseSeats").addEventListener("click", () => $("lhbSeatsDrawer").classList.add("hidden"));

    // 4-board quote tabs, server-side pagination & sort pills
    $("buzzPeriodTabs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-bperiod]");
      if (!b) return;
      $("buzzPeriodTabs").querySelectorAll(".seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      loadBuzz(b.dataset.bperiod);
    });
    $("btnRefreshBuzz").addEventListener("click", () => loadBuzz(buzzPeriod, true));

    $("boardFilterWrap").addEventListener("click", (e) => {
      const b = e.target.closest("[data-bfilter]");
      if (!b) return;
      boardFilter = b.dataset.bfilter;
      marketPage = 1;
      $("boardFilterWrap").querySelectorAll(".bf-pill").forEach((x) => x.classList.toggle("active", x === b));
      loadFullBoard(false);
    });
    $("btnPagePrev").addEventListener("click", () => { if (marketPage > 1) { marketPage--; loadFullBoard(false); } });
    $("btnPageNext").addEventListener("click", () => { marketPage++; loadFullBoard(false); });
    $("pageSizeSelect").addEventListener("change", () => { marketPageSize = Number($("pageSizeSelect").value || 50); marketPage = 1; loadFullBoard(false); });

    $("klineRangeTabs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-bars]");
      if (!b) return;
      klineBarsCount = Number(b.dataset.bars || 60);
      klineOffset = 0;
      $("klineRangeTabs").querySelectorAll(".seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      renderChart();
    });

    $("btnMagnifier").addEventListener("click", () => {
      chartCfg.magnifier = !chartCfg.magnifier; saveChartCfg(); syncChartSettingsUI();
      toast(chartCfg.magnifier ? "🔍 放大镜已开启：把鼠标移到 K 线上看 2.2x 放大" : "已关闭 K 线放大镜");
    });
    $("btnChartSettings").addEventListener("click", () => $("chartSettingsPanel").classList.toggle("hidden"));
    $("btnResetZoom").addEventListener("click", () => { klineOffset = 0; klineBarsCount = 60; renderChart(); toast("已重置 K 线视角"); });
    const bindChk = (id, key) => $(id).addEventListener("change", () => { chartCfg[key] = $(id).checked; saveChartCfg(); renderChart(); });
    bindChk("chkShowMa", "showMa"); bindChk("chkMa5", "ma5"); bindChk("chkMa10", "ma10");
    bindChk("chkMa20", "ma20"); bindChk("chkMa60", "ma60"); bindChk("chkBoll", "showBoll"); bindChk("chkPosLines", "showPosLines");

    $("btnBeginnerLines").addEventListener("click", () => {
      chartCfg.showBeginnerLines = !chartCfg.showBeginnerLines; saveChartCfg(); syncChartSettingsUI();
      renderChart();
    });

    // Personal stock memo & Copy brief for DSH chat
    const editNote = async () => {
      if (!selectedCode) return;
      const cur = (S?.notes || {})[selectedCode] || "";
      const nxt = window.prompt(`给 ${selectedCode} 写一句个人备忘（留空可删除，保存在本机独立数据目录）：`, cur);
      if (nxt === null) return;
      try {
        const out = await api("/api/notes", { method: "POST", body: JSON.stringify({ code: selectedCode, note: nxt }) });
        S = out.state; renderTechPanel(); toast(nxt.trim() ? "📝 备忘已保存" : "已清空该标的备忘");
      } catch (err) { toast(friendlyError(err.message)); }
    };
    $("btnStockNote").addEventListener("click", editNote);
    $("btnEditNoteInline").addEventListener("click", editNote);
    $("btnCopyDshBrief").addEventListener("click", async () => {
      const d = techData || {};
      const q = d.quote || liveQuotesMap[selectedCode] || {};
      const f = fundCache[selectedCode] || {};
      const m = f.metrics || {};
      const md = [
        `### 📊 个股体检简报：${d.name || selectedCode}（${d.code || selectedCode} · ${d.board_prefix || ""} ${d.st_tag || ""} ${d.board_limit || ""}）`,
        `- **最新行情**：现价 \`${q.price ?? d.latest?.close ?? "--"}\`，涨跌 \`${q.pct ?? d.latest?.pct ?? "--"}%\`，量比 \`${q.vr ?? d.latest?.vr ?? "--"}\`，换手 \`${q.turnover_pct ?? "--"}%\``,
        `- **肥鱼技术结论**：${d.eli5_summary ? `${d.eli5_summary.tag} —— ${d.eli5_summary.headline} ${d.eli5_summary.advice}` : "--"}`,
        `- **基本面速览**：行业 \`${f.industry || "--"}\`，PE \`${m.pe ?? "--"}\`，PB \`${m.pb ?? "--"}\`，ROE \`${m.roe ?? "--"}%\`，营收同比 \`${m.rev_yoy ?? "--"}%\`，净利同比 \`${m.profit_yoy ?? "--"}%\``,
        `- **风险提示**：${(d.risk_alerts || []).map((x) => x.badge).join(" / ") || "常规波动"}`,
        (S?.notes || {})[selectedCode] ? `- **我的备忘**：${S.notes[selectedCode]}` : "",
        `\n请结合我当前的职业流派（${S?.profile?.name || "--"}）帮我深度分析这只标的的机会与风险（仅做研究分析）。`,
      ].filter(Boolean).join("\n");
      try {
        await navigator.clipboard.writeText(md);
        toast("📋 已复制完整体检简报！切回 DSH 聊天框 Ctrl+V 即可深聊");
      } catch {
        $("reviewOrPromptBox").value = md; switchTab("dsh");
        toast("已写入下方文本框，可全选复制给 DSH");
      }
    });

    // Hot-Updater & DSH Guard controls
    $("btnReloadBackend").addEventListener("click", async () => {
      $("updaterLogBox").textContent = "正在执行蓝绿零中断热重启 Python 后端…";
      try {
        const res = await api("/updater/reload-backend", { method: "POST", body: "{}" });
        $("updaterLogBox").textContent = `✅ 蓝绿热重启完成：新端口 ${res.port}（耗时 ${res.elapsed_ms}ms），DSH 全程未中断！`;
        toast("✅ 后端蓝绿热重启成功");
        loadUpdaterStatus();
      } catch (err) { $("updaterLogBox").textContent = `热重启失败：${friendlyError(err.message)}`; }
    });
    $("btnApplyHotZip").addEventListener("click", async () => {
      const f = $("inpHotZipFile").files?.[0];
      if (!f) { toast("请先选择一个新版 dsh-plugin-auto-trade-*.zip 文件"); return; }
      $("updaterLogBox").textContent = `正在校验并热更新 ${f.name}（自动备份当前版本，绝不碰用户数据）…`;
      try {
        const buf = await f.arrayBuffer();
        const res = await fetch(BASE + "/updater/apply-package", {
          method: "POST",
          headers: { "Content-Type": "application/zip", "X-Package-Filename": encodeURIComponent(f.name) },
          body: buf,
        });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
        $("updaterLogBox").textContent = `✅ 已热更新至 v${data.new_version}（已备份旧版 ${data.backup_id}）！${data.host_changed ? "提示：本次含宿主壳变更，下次重启 DSH 后自动切到新壳。" : "核心引擎已蓝绿热重启生效！"}`;
        $("hotUpdateMsg").textContent = `✨ 已热更新至 v${data.new_version}，点击立即刷新前端界面`;
        $("hotUpdateBanner").classList.remove("hidden");
        toast(`✅ 热更新成功：v${data.new_version}`);
        loadUpdaterStatus();
      } catch (err) { $("updaterLogBox").textContent = `热更新失败：${friendlyError(err.message)}`; }
    });
    $("btnGuardCheck").addEventListener("click", async () => {
      $("updaterLogBox").textContent = "正在巡检 DSH profile 挂载与链接完整性…";
      try {
        const res = await api("/updater/guard-repair", { method: "POST", body: JSON.stringify({ repair: true }) });
        $("updaterLogBox").textContent = res.ok ? `🛡️ 巡检完成：${res.summary || "所有挂载完整"}（离线急救脚本：${res.rescue_bat || "--"}）` : `⚠️ ${res.error}`;
        toast("🛡️ DSH 挂载防护巡检完成");
        loadUpdaterStatus();
      } catch (err) { $("updaterLogBox").textContent = `防护巡检失败：${friendlyError(err.message)}`; }
    });
    $("btnRollbackPrev").addEventListener("click", async () => {
      $("updaterLogBox").textContent = "正在回滚到上一个备份快照并蓝绿热切回…";
      try {
        const res = await api("/updater/rollback", { method: "POST", body: "{}" });
        $("updaterLogBox").textContent = `↩ 已回滚至 ${res.restored_backup}，后端已重新加载！`;
        toast("↩ 已回滚至上一版本");
        loadUpdaterStatus();
      } catch (err) { $("updaterLogBox").textContent = `回滚失败：${friendlyError(err.message)}`; }
    });

    $("quoteBoardTabs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-qlist]");
      if (!b) return;
      qlistMode = b.dataset.qlist;
      $("quoteBoardTabs").querySelectorAll(".btab").forEach((x) => x.classList.toggle("active", x === b));
      if (qlistMode === "full" && !fullBoard) loadFullBoard();
      renderQuoteList();
    });
    $("fullSortWrap").addEventListener("click", (e) => {
      const b = e.target.closest("[data-msort]");
      if (!b) return;
      fullSort = b.dataset.msort;
      marketPage = 1;
      $("fullSortWrap").querySelectorAll(".sp").forEach((x) => x.classList.toggle("active", x === b));
      loadFullBoard();
    });
    $("screenerSourceTabs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-sboard]");
      if (!b) return;
      screenerBoard = b.dataset.sboard;
      $("screenerSourceTabs").querySelectorAll(".seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      renderScreenerTable();
    });

    $("quickAddWatchForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const code = $("quickAddCode").value.trim();
      if (!code) return;
      try {
        const out = await api("/api/watchlist", { method: "POST", body: JSON.stringify({ action: "add", code }) });
        S = out.state; $("quickAddCode").value = ""; renderState(); loadQuotes(); loadTech(code, "live");
        toast(`已加自选 ${code}`);
      } catch (err) { toast(err.message); }
    });

    document.querySelectorAll("[data-period]").forEach((b) => b.addEventListener("click", () => {
      techPeriod = b.dataset.period;
      klineOffset = 0;
      document.querySelectorAll("[data-period]").forEach((x) => x.classList.toggle("active", x === b));
      loadTech(selectedCode, techSource);
    }));
    document.querySelectorAll("[data-sub]").forEach((b) => b.addEventListener("click", () => {
      subChart = b.dataset.sub;
      document.querySelectorAll("[data-sub]").forEach((x) => x.classList.toggle("active", x === b));
      renderChart();
    }));

    $("btnTechToggleWatch").addEventListener("click", async () => {
      const inWatch = (S?.watchlist || []).some((w) => w.code === selectedCode);
      try {
        const out = await api("/api/watchlist", { method: "POST", body: JSON.stringify({ action: inWatch ? "remove" : "add", code: selectedCode }) });
        S = out.state; renderState(); renderTechPanel();
      } catch (err) { toast(err.message); }
    });
    $("btnTechAddAlert").addEventListener("click", () => {
      $("trgCode").value = selectedCode;
      const px = techData?.quote?.price ?? techData?.latest?.close;
      if (px) $("trgThreshold").value = Number(px).toFixed(2);
      switchTab("dsh");
      $("trgThreshold").focus();
      toast(`已预填 ${selectedCode} 到条件告警`);
    });

    const runScan = async (fast) => {
      setAssistant("scan", fast ? "大肥鱼正在 2 秒快扫观察池并计算 Rank 与得分…" : "正在全量深度技术研判…");
      try {
        const out = await api("/api/scan", { method: "POST", body: JSON.stringify({ fast }) });
        S = out.state; renderState(); toast(`扫描完成（${out.scan.source_mode} · ${out.scan.elapsed_s}s）`);
      } catch (err) { toast(err.message); }
    };
    $("btnFastScanInline").addEventListener("click", () => runScan(true));
    $("btnScanFast2").addEventListener("click", () => runScan(true));
    $("btnScanDeep2").addEventListener("click", () => runScan(false));
    $("btnWatchReset2").addEventListener("click", async () => {
      const out = await api("/api/watchlist", { method: "POST", body: JSON.stringify({ action: "reset" }) });
      S = out.state; renderState(); loadQuotes(); toast("已恢复默认观察池");
    });

    // MMORPG Sliders (live zero-teardown drag + live derived risk params) & Save
    $("rpgSlidersBox").addEventListener("input", (e) => {
      const inp = e.target.closest("input[data-stat]");
      if (!inp) return;
      draftStats[inp.dataset.stat] = Number(inp.value);
      draftPreset = "custom"; draftName = "自定义流派";
      const valLbl = $("rpgSlidersBox").querySelector(`[data-stat-val="${inp.dataset.stat}"]`);
      if (valLbl) valLbl.textContent = String(inp.value);
      const total = Object.values(draftStats).reduce((a, b) => a + Number(b || 0), 0);
      $("budgetPill").textContent = `总属性 ${total} / 60`;
      renderHeroRadar(S?.stat_meta || [], draftStats);
      renderDerivedParams(draftStats);
    });
    $("btnSaveProfile").addEventListener("click", async () => {
      try {
        const out = await api("/api/profile", {
          method: "POST",
          body: JSON.stringify({ preset: draftPreset, name: draftName, stats: draftStats, custom_note: $("customNoteInput").value.trim() }),
        });
        S = out.state; renderState(); loadFullBoard(); loadQuotes();
        toast(`⚔️ 配置已保存：${S.profile.name}（全市场与观察池评分已重算）`);
      } catch (err) { toast(`保存失败：${friendlyError(err.message)}`); }
    });

    // Replay controls
    $("scenarioSelect").addEventListener("change", () => {
      const isCustom = $("scenarioSelect").value === "custom_range";
      $("customStartDate").classList.toggle("hidden", !isCustom);
      $("customEndDate").classList.toggle("hidden", !isCustom);
    });
    $("btnLoadRealHistory").addEventListener("click", async () => {
      toast("正在拉取真实 A 股前复权历史日线与上证指数…");
      try {
        const out = await api("/api/history/reset", {
          method: "POST",
          body: JSON.stringify({ scenario: $("scenarioSelect").value, start_date: $("customStartDate").value, end_date: $("customEndDate").value }),
        });
        S = out.state; renderState(); toast(`真实历史已载入（${S.history.data_source}）`);
      } catch (err) { toast(`载入失败：${err.message}`); }
    });
    const doStep = async (days, ai) => {
      try {
        const out = await api("/api/history/step", { method: "POST", body: JSON.stringify({ days, ai_trade: ai }) });
        S = out.state; renderState();
        if (S.history.finished && playTimer) { clearInterval(playTimer); playTimer = null; $("btnAutoPlay").textContent = "▶ 自动播放"; }
      } catch (err) { toast(err.message); if (playTimer) { clearInterval(playTimer); playTimer = null; } }
    };
    $("btnStep1").addEventListener("click", () => doStep(1, false));
    $("btnStep1Ai").addEventListener("click", () => doStep(1, true));
    $("btnStepAllAi").addEventListener("click", () => doStep(260, true));
    $("btnAutoPlay").addEventListener("click", () => {
      if (playTimer) { clearInterval(playTimer); playTimer = null; $("btnAutoPlay").textContent = "▶ 自动播放"; }
      else { $("btnAutoPlay").textContent = "⏸ 暂停"; playTimer = setInterval(() => doStep(1, true), 650); }
    });
    $("btnCompareAb").addEventListener("click", async () => {
      toast("正在运行五职业同场真实历史 A/B PK…");
      const out = await api("/api/history/compare", { method: "POST", body: "{}" });
      S = out.state; renderState(); toast(`PK 完成，冠军：${out.compare.results[0]?.name || "--"}`);
    });

    // Account controls
    $("entryModeSelect").addEventListener("change", async () => {
      const out = await api("/api/entry", { method: "POST", body: JSON.stringify({ mode: $("entryModeSelect").value }) });
      S = out.state; renderState(); toast(`入口已切换为 ${S.entry.mode}`);
    });
    document.querySelectorAll("[data-q5]").forEach((b) => b.addEventListener("click", () => {
      const a = b.dataset.q5;
      if (a === "buy" || a === "sell") { $("ordSide").value = a; $("ordCode").value = selectedCode || ""; $("manualOrderDrawer").classList.remove("hidden"); updateOrderRiskPreview(); }
      else if (a === "triggers" || a === "audit") switchTab("dsh");
      else if (a === "positions") switchTab("replay");
    }));
    $("ordCode").addEventListener("input", updateOrderRiskPreview);
    $("ordShares").addEventListener("input", updateOrderRiskPreview);
    $("manualOrderDrawer").addEventListener("click", (e) => {
      const qBtn = e.target.closest("[data-ord-qty]");
      if (qBtn) {
        const mode = S?.entry?.mode || "builtin_history";
        const view = mode === "local_paper" ? (S?.paper || {}) : (S?.history || {});
        const cash = Number(view?.account?.cash || 100000);
        const code = ($("ordCode").value || "").trim();
        const q = liveQuotesMap[code] || (techData?.code === code ? (techData.quote || techData.latest) : null);
        const px = Number(q?.price ?? q?.close ?? 10);
        if (qBtn.dataset.ordQty === "100") $("ordShares").value = "100";
        else {
          const frac = qBtn.dataset.ordQty === "half" ? 0.5 : 0.25;
          const lots = Math.max(1, Math.floor((cash * frac) / Math.max(0.1, px * 100)));
          $("ordShares").value = String(lots * 100);
        }
        updateOrderRiskPreview();
        return;
      }
      const rBtn = e.target.closest("[data-ord-reason]");
      if (rBtn) { $("ordReason").value = rBtn.dataset.ordReason; }
    });
    $("manualOrderDrawer").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const ep = S?.entry?.mode === "local_paper" ? "/api/paper/order" : "/api/history/order";
        const out = await api(ep, { method: "POST", body: JSON.stringify({ side: $("ordSide").value, code: $("ordCode").value.trim(), shares: Number($("ordShares").value), reason: $("ordReason").value.trim() || "手动模拟" }) });
        S = out.state; renderState(); toast(out.ok ? "✅ 模拟单已成交" : `被拒：${friendlyError(out.error)}`);
      } catch (err) { toast(`下单失败：${friendlyError(err.message)}`); }
    });
    $("btnSavePort").addEventListener("click", async () => {
      try {
        const out = await api("/api/entry", { method: "POST", body: JSON.stringify({ mode: "port_http", host: $("inpPortHost").value.trim(), port: Number($("inpPortNum").value) }) });
        S = out.state; renderState(); toast("已保存端口");
      } catch (err) { toast(err.message); }
    });
    $("btnProbePort").addEventListener("click", async () => {
      const r = await api("/api/port/health");
      $("portHealthText").textContent = r.ok ? `✅ 连通 (${r.endpoint})` : `⚠️ ${r.error}`;
    });

    $("triggerForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const out = await api("/api/triggers", { method: "POST", body: JSON.stringify({ action: "add", code: $("trgCode").value.trim(), kind: $("trgKind").value, threshold: Number($("trgThreshold").value), note: $("trgNote").value.trim() }) });
        S = out.state; $("trgNote").value = ""; renderState(); toast("已添加条件告警");
      } catch (err) { toast(err.message); }
    });
    $("auditFilters").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-src]");
      if (!btn) return;
      auditFilter = btn.dataset.src;
      $("auditFilters").querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderDshTab();
    });
    const doReview = async () => {
      const out = await api("/api/review/export", { method: "POST", body: "{}" });
      S = out.state; renderState(); switchTab("dsh"); toast("已生成并落盘 Markdown 复盘报告");
    };
    $("btnExportReview2").addEventListener("click", doReview);
    $("tileExportReview").addEventListener("click", doReview);
    $("btnDispatchDsh").addEventListener("click", async () => {
      try {
        const out = await api("/api/dsh/command", { method: "POST", body: JSON.stringify({ type: "strategy_dispatch" }) });
        S = out.state; renderState(); toast(`指令已写入 DSH 队列 (${out.command.id})`);
      } catch (err) { toast(err.message); }
    });

    window.addEventListener("message", (ev) => {
      if (ev.data && ev.data.type === "dsh-theme" && (ev.data.theme === "dark" || ev.data.theme === "light")) {
        applyTheme(ev.data.theme);
      }
    });
  }

  applyTheme(localStorage.getItem("dsh_pro_theme") || "dark");
  syncChartSettingsUI();
  bindEvents();
  setupAutoRefresh();
  loadAll(true).then(() => {
    loadUpdaterStatus();
    if (!localStorage.getItem("dsh_v7_welcome_hint")) {
      localStorage.setItem("dsh_v7_welcome_hint", "1");
      toast("👋 第一次来？点右上角「🎓 引导」20 秒上手，或点「📖 词典」查白话术语！");
    }
  });
})();
