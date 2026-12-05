"""MMORPG 职业与六维属性加点式交易风格引擎（5 大预设职业 + 实时评分与风控推导）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STAT_META: list[dict[str, Any]] = [
    {"key": "aggression", "code": "ATK", "name": "仓位进攻", "label": "仓位进攻", "desc": "提高目标权益仓位带与单只主攻仓位上限"},
    {"key": "momentum", "code": "SPD", "name": "右侧勇气", "label": "右侧勇气", "desc": "放宽主板/20cm 追高容忍度与突破加分权重"},
    {"key": "discipline", "code": "DEF", "name": "铁血止损", "label": "铁血止损", "desc": "收紧硬止损线与浮盈回撤锁利保护"},
    {"key": "focus", "code": "CRIT", "name": "重仓集中", "label": "重仓集中", "desc": "减少持股分散度，把子弹集中到前排拳头票"},
    {"key": "agility", "code": "AGI", "name": "换弱敏捷", "label": "换弱敏捷", "desc": "提高换弱留强速度与每日最大调仓笔数"},
    {"key": "filter", "code": "WIS", "name": "抗噪定力", "label": "抗噪定力", "desc": "提高市场宽度门槛与 RSI 末端过热拦截严格度"},
]

PRESETS: dict[str, dict[str, Any]] = {
    "berserker": {
        "id": "berserker",
        "name": "狂战士 · 趋势重仓流",
        "short_name": "狂战士",
        "role": "重仓主攻",
        "difficulty": 4,
        "accent": "#f23645",
        "avatar": "./assets/class_berserker.jpg",
        "signature_skill": "顺势满仓斩：主线启动期最高 95% 权益仓位集中拳头票",
        "tagline": "高风险重仓右侧冲刺，模拟仓专治长期空仓踏空",
        "stats": {"aggression": 9, "momentum": 8, "discipline": 5, "focus": 9, "agility": 7, "filter": 4},
    },
    "sniper": {
        "id": "sniper",
        "name": "狙击手 · 右侧龙头流",
        "short_name": "狙击手",
        "role": "精准爆发",
        "difficulty": 4,
        "accent": "#f59e0b",
        "avatar": "./assets/class_sniper.jpg",
        "signature_skill": "一枪锁喉：只在放量突破 20 日高点瞬间狙击前 2 强",
        "tagline": "只在主线启动瞬间重拳出击，止损干净利落",
        "stats": {"aggression": 7, "momentum": 8, "discipline": 8, "focus": 8, "agility": 6, "filter": 7},
    },
    "paladin": {
        "id": "paladin",
        "name": "圣骑士 · 攻守均衡流",
        "short_name": "圣骑士",
        "role": "全能均衡",
        "difficulty": 2,
        "accent": "#3b82f6",
        "avatar": "./assets/class_paladin.jpg",
        "signature_skill": "圣盾护航：新手最稳起步流派，涨时跟主线、跌时有硬盾",
        "tagline": "六维均衡无明显短板，零基础新手最推荐的默认流派",
        "stats": {"aggression": 6, "momentum": 6, "discipline": 7, "focus": 6, "agility": 6, "filter": 7},
    },
    "turtle": {
        "id": "turtle",
        "name": "铁卫士 · 铁血防守流",
        "short_name": "铁卫士",
        "role": "极低回撤",
        "difficulty": 1,
        "accent": "#00b06b",
        "avatar": "./assets/class_guardian.jpg",
        "signature_skill": "绝对壁垒：极窄硬止损 + 严控追高与 RSI 过热，绝不深套",
        "tagline": "低回撤优先、严控追高与过热，适合震荡保本与防守演练",
        "stats": {"aggression": 3, "momentum": 3, "discipline": 9, "focus": 4, "agility": 3, "filter": 9},
    },
    "archmage": {
        "id": "archmage",
        "name": "大魔导 · 量化轮动流",
        "short_name": "大魔导",
        "role": "敏捷控场",
        "difficulty": 5,
        "accent": "#a855f7",
        "avatar": "./assets/class_archmage.jpg",
        "signature_skill": "星象换阵：高频换弱留强，永远只握观察池得分前排活口",
        "tagline": "高敏捷轮动 + 高抗噪滤网，专打波段强弱切换",
        "stats": {"aggression": 7, "momentum": 6, "discipline": 7, "focus": 6, "agility": 9, "filter": 8},
    },
}

DEFAULT_STATS = dict(PRESETS["paladin"]["stats"])


def normalize_stats(raw: dict[str, Any] | None) -> dict[str, int]:
    out = {}
    src = raw if isinstance(raw, dict) else {}
    for meta in STAT_META:
        k = meta["key"]
        try:
            v = int(round(float(src.get(k, DEFAULT_STATS[k]))))
        except (TypeError, ValueError):
            v = DEFAULT_STATS[k]
        out[k] = max(1, min(10, v))
    return out


def derive_params(raw_stats: dict[str, Any] | None) -> dict[str, Any]:
    """将 1..10 的 6 维 RPG 属性映射为确定性的可执行交易参数。"""
    s = normalize_stats(raw_stats)
    atk, spd, defense, crit, agi, wis = (
        s["aggression"], s["momentum"], s["discipline"], s["focus"], s["agility"], s["filter"]
    )
    eq_min = round(0.25 + atk * 0.06, 2)
    eq_max = round(min(0.98, eq_min + 0.14), 2)
    max_single = round(0.08 + atk * 0.015 + crit * 0.012, 2)
    max_etf = round(min(0.45, max_single + 0.05), 2)
    max_holdings = max(2, min(9, 10 - int(round(crit * 0.65))))
    max_sector = round(0.25 + crit * 0.025, 2)

    chase_10 = round(3.5 + spd * 0.5, 1)
    chase_20 = round(6.0 + spd * 0.75, 1)

    stop_stock = round(-(11.5 - defense * 0.75), 1)
    stop_20cm = round(stop_stock * 1.35, 1)
    stop_etf = round(stop_stock * 0.85, 1)
    profit_lock_trigger = round(22.0 - defense * 1.0, 1)
    profit_lock_drawdown = round(7.5 - defense * 0.35, 1)

    weak_rotate_days = max(1, 6 - int(round(agi * 0.45)))
    max_orders_day = max(3, min(12, 2 + agi))

    g1_full = round(0.42 + wis * 0.045, 2)
    g1_block = round(0.18 + wis * 0.028, 2)
    overheat_rsi = round(89.0 - wis * 1.4, 1)
    overheat_ma5_pct = round(23.0 - wis * 1.1, 1)

    strong_buy_cut = int(round(80 - atk * 0.7 - spd * 0.4 + wis * 0.6))
    allow_cut = max(48, strong_buy_cut - 14)

    return {
        "stats": s,
        "target_equity_band": [eq_min, eq_max],
        "max_single_position": min(0.38, max_single),
        "max_etf_position": max_etf,
        "max_holdings": max_holdings,
        "max_sector_position": min(0.55, max_sector),
        "chase_cap_10cm": chase_10,
        "chase_cap_20cm": chase_20,
        "hard_stop_stock_pct": stop_stock,
        "hard_stop_20cm_pct": stop_20cm,
        "hard_stop_etf_pct": stop_etf,
        "profit_lock_trigger_pct": profit_lock_trigger,
        "profit_lock_drawdown_pp": profit_lock_drawdown,
        "weak_rotate_days": weak_rotate_days,
        "max_orders_per_day": max_orders_day,
        "g1_full_ratio": g1_full,
        "g1_block_ratio": g1_block,
        "overheat_rsi": overheat_rsi,
        "overheat_ma5_pct": overheat_ma5_pct,
        "strong_buy_score": strong_buy_cut,
        "allow_score": allow_cut,
    }


def score_live_quote(quote: dict[str, Any], raw_stats: dict[str, Any] | None = None, *, breadth_ratio: float | None = None) -> dict[str, Any]:
    """实时盘口快评分（无须等 30 根日线也能立刻算出 0-100 综合分与裁决）。"""
    p = derive_params(raw_stats)
    s = p["stats"]
    code = str(quote.get("code") or "")
    pct = float(quote.get("pct") or 0.0)
    vr = quote.get("vr")
    turn = quote.get("turnover_pct")
    px = quote.get("price") or 0.0
    hi = quote.get("high") or px
    lo = quote.get("low") or px
    is_30cm = code.startswith(("8", "4", "92"))
    is_20cm = code.startswith(("30", "688", "689"))
    name_up = str(quote.get("name") or "").upper()
    is_st = bool(quote.get("is_st")) or "*ST" in name_up or name_up.startswith(("ST", "S*ST", "SST"))
    if is_30cm:
        chase_cap = round(p["chase_cap_20cm"] * 1.35, 1)
    elif is_20cm:
        chase_cap = p["chase_cap_20cm"]
    elif is_st:
        chase_cap = min(p["chase_cap_10cm"], 4.2)
    else:
        chase_cap = p["chase_cap_10cm"]

    score = 42.0
    # Intraday momentum
    if 0.5 <= pct < chase_cap:
        score += min(22.0, pct * (2.2 + s["momentum"] * 0.12))
    elif pct >= chase_cap:
        score += 10.0 - s["filter"] * 1.2
    elif pct < 0:
        score += max(-24.0, pct * 3.0)

    # Volume heat (VR)
    if isinstance(vr, (int, float)):
        if vr >= 2.0:
            score += 18.0
        elif vr >= 1.3:
            score += 12.0
        elif vr >= 0.9:
            score += 5.0
        elif vr < 0.6:
            score -= 5.0

    # Intraday close position in day's range (strong near high = bulls in control)
    if hi > lo and px > 0:
        pos_in_day = (px - lo) / (hi - lo)
        score += (pos_in_day - 0.5) * 18.0

    # Liquidity / turnover bonus
    if isinstance(turn, (int, float)):
        if 2.0 <= turn <= 15.0:
            score += 7.0
        elif turn > 22.0:
            score -= 4.0

    final_score = max(0, min(100, int(round(score))))
    blocked = pct >= chase_cap or (breadth_ratio is not None and breadth_ratio < p["g1_block_ratio"])
    if blocked:
        verdict = "BLOCK"
    elif final_score >= p["strong_buy_score"]:
        verdict = "STRONG_BUY"
    elif final_score >= p["allow_score"]:
        verdict = "ALLOW"
    else:
        verdict = "WATCH"
    return {**quote, "score": final_score, "verdict": verdict}


def score_candidate(cand: dict[str, Any], raw_stats: dict[str, Any] | None, *, breadth_ratio: float | None = None) -> dict[str, Any]:
    """按当前 RPG 属性加点实时重算单只标的的动量得分、旗标与建议仓位。"""
    p = derive_params(raw_stats)
    s = p["stats"]
    code = str(cand.get("code") or "")
    price = cand.get("price")
    pct = cand.get("pct")
    vr = cand.get("vr")
    ma5 = cand.get("ma5")
    ma20 = cand.get("ma20")
    hi20 = cand.get("hi20")
    rsi14 = cand.get("rsi14")
    macd = cand.get("macd") or {}
    up5, tot5 = cand.get("five_min_up"), cand.get("five_min_scope")

    is_30cm = code.startswith(("8", "4", "92"))
    is_20cm = code.startswith(("30", "688", "689"))
    is_etf = code.startswith(("5", "15", "16"))
    name_up = str(cand.get("name") or "").upper()
    is_st = bool(cand.get("is_st")) or "*ST" in name_up or name_up.startswith(("ST", "S*ST", "SST"))
    if is_30cm:
        chase_cap = round(p["chase_cap_20cm"] * 1.35, 1)
    elif is_20cm:
        chase_cap = p["chase_cap_20cm"]
    elif is_st:
        chase_cap = min(p["chase_cap_10cm"], 4.2)
    else:
        chase_cap = p["chase_cap_10cm"]

    flags: list[str] = []
    g1_mode = "UNKNOWN"
    if breadth_ratio is not None:
        if breadth_ratio >= p["g1_full_ratio"]:
            g1_mode = "FULL_ATTACK"
        elif breadth_ratio >= p["g1_block_ratio"]:
            g1_mode = "SELECTIVE_ATTACK"
            flags.append("G1_精选模式_仅前2强")
        else:
            g1_mode = "DEFENSIVE_BLOCK"
            flags.append("G1_BLOCK_冰点停新开")

    if pct is not None and pct >= chase_cap:
        flags.append(f"追高_超{chase_cap:g}%")
    if ma5 and price and ma5 > 0:
        dev_ma5 = (price / ma5 - 1) * 100
        if dev_ma5 > p["overheat_ma5_pct"] and (rsi14 is None or rsi14 > p["overheat_rsi"]):
            flags.append(f"过热_偏MA5>{p['overheat_ma5_pct']:g}%且RSI>{p['overheat_rsi']:g}")

    score = 0.0
    trend_boost = 0.85 + s["discipline"] * 0.03
    breakout_boost = 0.75 + s["momentum"] * 0.05
    if price and ma20 and price >= ma20:
        score += 20 * trend_boost
    if price and ma5 and price >= ma5:
        score += 15 * trend_boost
    if price and hi20 and hi20 > 0:
        dist = (price / hi20 - 1) * 100
        if dist >= -3.0:
            score += 20 * breakout_boost
        elif dist >= -7.0:
            score += 12 * breakout_boost
        elif dist >= -12.0:
            score += 5 * breakout_boost
    if vr is not None:
        if vr >= 1.8:
            score += 15
        elif vr >= 1.2:
            score += 10
        elif vr >= 0.8:
            score += 5
    if rsi14 is not None:
        if 50 <= rsi14 <= p["overheat_rsi"] - 4:
            score += 12
        elif 40 <= rsi14 < 50:
            score += 6
        elif rsi14 > p["overheat_rsi"]:
            score -= 8 + s["filter"]
    if macd.get("cross") == "golden" or (isinstance(macd.get("hist"), (int, float)) and macd["hist"] > 0):
        score += 10
    if isinstance(up5, int) and isinstance(tot5, int) and tot5 > 0:
        if up5 / tot5 >= 0.55:
            score += 8
        elif up5 / tot5 >= 0.45:
            score += 4
    if pct is not None and 0.5 <= pct < chase_cap:
        score += 4 + s["momentum"] * 0.3

    final_score = max(0, min(100, int(round(score))))
    blocked = any(f.startswith(("G1_BLOCK", "追高", "过热")) for f in flags)
    cap_pct = int(round((p["max_etf_position"] if is_etf else p["max_single_position"]) * 100))
    if blocked:
        verdict, target_weight = "BLOCK", "0%"
    elif final_score >= p["strong_buy_score"]:
        verdict, target_weight = "STRONG_BUY", f"{max(10, cap_pct - 6)}%-{cap_pct}%"
    elif final_score >= p["allow_score"]:
        verdict, target_weight = "ALLOW", f"{max(8, cap_pct - 12)}%-{max(12, cap_pct - 5)}%"
    else:
        verdict, target_weight = "WATCH", "0%-8%"

    return {
        **cand,
        "score": final_score,
        "verdict": verdict,
        "target_weight": target_weight,
        "flags": flags,
        "g1_mode": g1_mode,
    }


def build_dsh_prompt(
    raw_stats: dict[str, Any] | None,
    *,
    watchlist: list[str],
    entry_mode: str,
    preset_name: str = "自定义流派",
    custom_note: str = "",
) -> str:
    """生成可直接发给 DeepSeek Harness (DSH) 的结构化中文作战指令。"""
    p = derive_params(raw_stats)
    s = p["stats"]
    eq_lo, eq_hi = int(p["target_equity_band"][0] * 100), int(p["target_equity_band"][1] * 100)
    lines = [
        f"# DSH 自动交易作战指令（{preset_name}）",
        f"- 模拟盘入口：`{entry_mode}`",
        f"- 职业六维属性：ATK进攻={s['aggression']} / SPD追高={s['momentum']} / DEF止损={s['discipline']} / CRIT集中={s['focus']} / AGI换弱={s['agility']} / WIS滤网={s['filter']}",
        f"- 观察池（{len(watchlist)} 只）：`{', '.join(watchlist)}`",
        "",
        "## 执行参数（由职业与属性加点实时导出）",
        f"- 目标权益仓位：**{eq_lo}%–{eq_hi}%**，同时持股 ≤ **{p['max_holdings']} 只**",
        f"- 单票上限：**{int(p['max_single_position']*100)}%**（高弹 ETF 上限 **{int(p['max_etf_position']*100)}%**），同赛道 ≤ **{int(p['max_sector_position']*100)}%**",
        f"- 追高硬线：主板/ETF **≤ +{p['chase_cap_10cm']}%**，20cm(30/688) **≤ +{p['chase_cap_20cm']}%**；偏离 MA5 > **{p['overheat_ma5_pct']}%** 且 RSI > **{p['overheat_rsi']}** 拦截",
        f"- 宽度闸门：涨/跌 ≥ **{p['g1_full_ratio']}** 满仓进攻；**{p['g1_block_ratio']}–{p['g1_full_ratio']}** 精选前 2 强；< **{p['g1_block_ratio']}** 暂停新开",
        f"- 止损与锁利：硬止损 个股 **{p['hard_stop_stock_pct']}%** / 20cm **{p['hard_stop_20cm_pct']}%** / ETF **{p['hard_stop_etf_pct']}%**；浮盈 **+{p['profit_lock_trigger_pct']}%** 启动回撤 **{p['profit_lock_drawdown_pp']}pp** 锁利",
        f"- 换弱节奏：连续 **{p['weak_rotate_days']}** 日走弱破 MA5 即换强；每日最多 **{p['max_orders_per_day']}** 笔",
        "",
        "## 操作流程",
        "1. 执行 `dsh-trade brief --universe --fast` 扒取实时行情与动量排名；",
        "2. 核对通道状态与账户可用资金，按上面参数决策，每单落盘三行（依据 / 失效位 / 目标仓位）；",
        "3. 严守 `TRADE_STOP`、100 股整数倍与 `unknown` 绝不自动重放底线。",
    ]
    if custom_note.strip():
        lines.extend(["", "## 本轮特别指令", custom_note.strip()])
    return "\n".join(lines)


def load_profile(runtime: Path) -> dict[str, Any]:
    path = Path(runtime) / "style-profile.local.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            preset = data.get("preset") or "paladin"
            if preset == "quant_flash":
                preset = "archmage"
            stats = normalize_stats(data.get("stats"))
            meta = PRESETS.get(preset, {})
            return {
                "preset": preset,
                "name": data.get("name") or meta.get("name", "自定义流派"),
                "avatar": meta.get("avatar", "./assets/class_paladin.jpg"),
                "stats": stats,
                "params": derive_params(stats),
                "custom_note": str(data.get("custom_note") or ""),
            }
    except (OSError, ValueError):
        pass
    stats = dict(DEFAULT_STATS)
    return {
        "preset": "paladin",
        "name": PRESETS["paladin"]["name"],
        "avatar": PRESETS["paladin"]["avatar"],
        "stats": stats,
        "params": derive_params(stats),
        "custom_note": "",
    }


def save_profile(runtime: Path, payload: dict[str, Any]) -> dict[str, Any]:
    runtime = Path(runtime)
    runtime.mkdir(parents=True, exist_ok=True)
    preset = str(payload.get("preset") or "custom")
    stats = normalize_stats(payload.get("stats"))
    meta = PRESETS.get(preset, {})
    name = str(payload.get("name") or meta.get("name") or "自定义流派")
    custom_note = str(payload.get("custom_note") or "")[:600]
    out = {
        "preset": preset,
        "name": name,
        "avatar": meta.get("avatar", "./assets/class_paladin.jpg"),
        "stats": stats,
        "params": derive_params(stats),
        "custom_note": custom_note,
    }
    (runtime / "style-profile.local.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return out
