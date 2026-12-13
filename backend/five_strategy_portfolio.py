"""Unified 5-Strategy Paper-Trading Register, Individual Strategy Reports & Consolidated Monthly P&L."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any
import zoneinfo

BACKEND_DIR = Path(__file__).resolve().parent
IST = zoneinfo.ZoneInfo("Asia/Kolkata")

LEDGER_FILE = BACKEND_DIR / "five_strategy_ledger.json"
STATE_FILE = BACKEND_DIR / "five_strategy_portfolio_state.json"
BACKTEST_FILE = BACKEND_DIR / "five_strategy_backtest_summary.json"

DUAL_POS_FILE = BACKEND_DIR / "dual_engine_positions.json"
DUAL_STATE_FILE = BACKEND_DIR / "dual_engine_state.json"
BPS_POS_FILE = BACKEND_DIR / "bull_put_positions.json"
BPS_STATE_FILE = BACKEND_DIR / "bull_put_state.json"
MR_POS_FILE = BACKEND_DIR / "pullback_mr_positions.json"
MR_STATE_FILE = BACKEND_DIR / "pullback_mr_state.json"
PROPICK_POS_FILE = BACKEND_DIR / "propicks_swing_positions.json"
PROPICK_STATE_FILE = BACKEND_DIR / "propicks_india_state.json"

STRATEGY_SPECS: list[dict[str, Any]] = [
    {
        "strategyId": 1,
        "code": "STRAT_1_VRP_STRANGLE",
        "name": "Weekly VRP Hedged Strangle",
        "executionMode": "PAPER",
        "allocatedCapital": 600_000.0,
        "market": "NSE NIFTY 50 Index Options",
        "timeframe": "Weekly Positional (Tuesday Expiry)",
        "backtestKey": "Weekly VRP Hedged Strangle",
        "entryRule": "VRP (India VIX - RV20) >= +1.0% and VIX <= 26%, trading day 09:25-15:20 IST, non-expiry day.",
        "exitRule": "+80% individual short-leg SL, 2% weekly kill-switch, or expiry Tuesday 15:15 IST (close SELLs first).",
    },
    {
        "strategyId": 2,
        "code": "STRAT_2_ORB_BUYING",
        "name": "Intraday 15m ORB Option Buying",
        "executionMode": "PAPER",
        "allocatedCapital": 300_000.0,
        "market": "NSE NIFTY 50 Index Options",
        "timeframe": "Intraday 5-Minute Bars (09:15-15:15 IST)",
        "backtestKey": "Intraday 15m ORB Option Buying",
        "entryRule": "09:15-09:30 Opening Range between 20 pts and 0.8% of open; breakout before 13:30 IST buys 0.55-delta CE/PE.",
        "exitRule": "0.50x Opening Range SL on spot, +1R trailing stop activation, or hard EOD square-off at 15:15 IST.",
    },
    {
        "strategyId": 3,
        "code": "STRAT_3_BULL_PUT_SPREAD",
        "name": "Weekly Bull Put Credit Spread (Uptrend)",
        "executionMode": "PAPER",
        "allocatedCapital": 300_000.0,
        "market": "NSE NIFTY 50 Index Options",
        "timeframe": "Weekly Positional (Daily / Tuesday Expiry)",
        "backtestKey": "Weekly Bull Put Credit Spread (Uptrend)",
        "entryRule": "NIFTY Spot > 50 DMA, VRP >= 0%, VIX <= 24%; Sell 1.5% OTM PE + Buy 3.5% OTM PE hedge.",
        "exitRule": "+60% of net credit target, -150% net credit stop-loss, or Tuesday expiry 15:15 IST.",
    },
    {
        "strategyId": 4,
        "code": "STRAT_4_PULLBACK_MR",
        "name": "Pullback Mean-Reversion (RSI2 in 50DMA Uptrend)",
        "executionMode": "PAPER",
        "allocatedCapital": 300_000.0,
        "market": "NSE NIFTY 50 Index Futures / ETF Equivalent",
        "timeframe": "Daily Swing (1-8 Trading Days)",
        "backtestKey": "Pullback Mean-Reversion (RSI2 in 50DMA Uptrend)",
        "entryRule": "Prior Close > 50 DMA > 100 DMA (uptrend), RSI(2) < 20 (dip), RSI(14) > 42.",
        "exitRule": "1.5x ATR14 (min 1.5%) Stop-Loss, 1:2 Risk-Reward Target, RSI(2) >= 70 recovery, or 12-day time stop.",
    },
    {
        "strategyId": 5,
        "code": "STRAT_5_PROPICKS_SWING",
        "name": "India ProPicks AI Equity Swing",
        "executionMode": "PAPER",
        "allocatedCapital": 500_000.0,
        "market": "NSE Cash Equities (InvestingPro AI Baskets)",
        "timeframe": "1-6 Week Equity Delivery Swing",
        "backtestKey": None,
        "entryRule": "Score >= 75 STRONG SWING BUY (multi-basket AI consensus, CMP > 20 > 50 DMA, RSI <= 75, FV/Health boost).",
        "exitRule": "Tighter of 10-day low / 4-8% SL, 1:2 Risk-Reward Target (auto paper sizing Rs 1L/stock, max 5 open).",
    },
]


def _read_json(path: Path, default: Any = None) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def load_portfolio_ledger(path: Path = LEDGER_FILE) -> dict[str, Any]:
    data = _read_json(path)
    if isinstance(data, dict) and isinstance(data.get("trades"), list):
        return data
    return {"trades": [], "lastSyncedAt": None}


def save_portfolio_ledger(ledger: dict[str, Any], path: Path = LEDGER_FILE) -> None:
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def _upsert_trade(trades_by_id: dict[str, dict[str, Any]], incoming: dict[str, Any]) -> None:
    tid = incoming["tradeId"]
    existing = trades_by_id.get(tid)
    if existing is None:
        incoming.setdefault("slModifications", [])
        incoming.setdefault("targetModifications", [])
        incoming.setdefault("partialExits", [])
        trades_by_id[tid] = incoming
        return

    # Never overwrite CLOSED/CANCELLED back to OPEN
    if existing.get("status") in ("CLOSED", "CANCELLED") and incoming.get("status") == "OPEN":
        return

    ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    if incoming.get("status") == "OPEN":
        if (
            existing.get("stopLoss") is not None
            and incoming.get("stopLoss") is not None
            and str(existing["stopLoss"]) != str(incoming["stopLoss"])
        ):
            existing.setdefault("slModifications", []).append({
                "timestamp": ts,
                "oldSl": existing["stopLoss"],
                "newSl": incoming["stopLoss"],
                "reason": "Trailing or rule-based SL update",
            })

        if (
            existing.get("target") is not None
            and incoming.get("target") is not None
            and str(existing["target"]) != str(incoming["target"])
        ):
            existing.setdefault("targetModifications", []).append({
                "timestamp": ts,
                "oldTarget": existing["target"],
                "newTarget": incoming["target"],
                "reason": "Rule-based target update",
            })

    # Merge preserving audit histories
    sl_mods = existing.get("slModifications", [])
    tgt_mods = existing.get("targetModifications", [])
    parts = existing.get("partialExits", [])
    existing.update(incoming)
    existing["slModifications"] = sl_mods
    existing["targetModifications"] = tgt_mods
    existing["partialExits"] = parts


def _normalize_date(ts_str: str | None) -> str | None:
    if not ts_str:
        return None
    s = str(ts_str).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return None


def _sync_from_independent_ledgers(
    ledger: dict[str, Any],
    dual_pos: dict[str, Any],
    bps_pos: dict[str, Any],
    mr_pos: dict[str, Any],
    propicks_pos: dict[str, Any],
) -> dict[str, Any]:
    trades_by_id: dict[str, dict[str, Any]] = {t["tradeId"]: t for t in ledger.get("trades", [])}

    # --- Strategy 1 (Weekly VRP Strangle) ---
    wk = dual_pos.get("activeWeekly")
    if wk:
        net_credit = round(
            sum(float(l["entryPrice"]) for l in wk.get("legs", []) if l["action"] == "SELL")
            - sum(float(l["entryPrice"]) for l in wk.get("legs", []) if l["action"] == "BUY"),
            2,
        )
        cur_net = round(
            sum(float(l["currentLtp"]) for l in wk.get("legs", []) if l["action"] == "SELL")
            - sum(float(l["currentLtp"]) for l in wk.get("legs", []) if l["action"] == "BUY"),
            2,
        )
        _upsert_trade(trades_by_id, {
            "tradeId": f"S1-WK-{wk['entryDate']}",
            "strategyId": 1,
            "strategyName": "Weekly VRP Hedged Strangle",
            "executionMode": "PAPER",
            "instrument": f"NIFTY STRANGLE {wk['expiryDate']}",
            "side": "SELL",
            "qty": int(wk["qty"]),
            "entryTime": wk["entryTime"],
            "entryPrice": net_credit,
            "currentPrice": cur_net,
            "stopLoss": f"Leg +80% SL / Kill -Rs {wk['maxWeeklyLossCap']}",
            "target": f"Expiry {wk['expiryDate']} 15:15 IST",
            "riskRewardRatio": "1 : 0.65 (high win-rate VRP)",
            "reason": "VRP >= +1.0% & VIX <= 26% (hedged 600pt wings)",
            "status": "OPEN",
            "unrealizedGrossPnl": round(float(wk.get("totalRealizedPnl", 0.0)) + float(wk.get("totalUnrealizedPnl", 0.0)), 2),
            "charges": round(float(wk.get("totalCharges", 0.0)), 2),
            "unrealizedNetPnl": round(float(wk.get("totalPnl", 0.0)), 2),
        })

    for ct in dual_pos.get("closedTrades", []):
        eng = str(ct.get("engine", ""))
        if "Weekly" in eng:
            _upsert_trade(trades_by_id, {
                "tradeId": f"S1-{ct['id']}",
                "strategyId": 1,
                "strategyName": "Weekly VRP Hedged Strangle",
                "executionMode": "PAPER",
                "instrument": ct["symbol"],
                "side": "SELL",
                "qty": int(ct["qty"]),
                "entryTime": str(ct["entryDate"]),
                "entryPrice": float(ct["entryPrice"]),
                "currentPrice": float(ct["exitPrice"]),
                "exitTime": str(ct["exitDate"]),
                "exitPrice": float(ct["exitPrice"]),
                "exitReason": ct["exitReason"],
                "stopLoss": "Leg +80% SL / 2% Weekly Cap",
                "target": "Expiry Theta Decay",
                "riskRewardRatio": "1 : 0.65",
                "reason": "VRP >= +1.0% hedged strangle",
                "status": "CLOSED",
                "grossPnl": float(ct["grossPnl"]),
                "charges": float(ct["charges"]),
                "netPnl": float(ct["netPnl"]),
            })
        elif "ORB" in eng:
            _upsert_trade(trades_by_id, {
                "tradeId": f"S2-{ct['id']}",
                "strategyId": 2,
                "strategyName": "Intraday 15m ORB Option Buying",
                "executionMode": "PAPER",
                "instrument": ct["symbol"],
                "side": "BUY",
                "qty": int(ct["qty"]),
                "entryTime": str(ct["entryDate"]),
                "entryPrice": float(ct["entryPrice"]),
                "currentPrice": float(ct["exitPrice"]),
                "exitTime": str(ct["exitDate"]),
                "exitPrice": float(ct["exitPrice"]),
                "exitReason": ct["exitReason"],
                "stopLoss": "0.5x OR Spot SL / +1R Trail",
                "target": "EOD 15:15 IST Momentum Run",
                "riskRewardRatio": "1 : 1.8+",
                "reason": "15m Opening Range Breakout",
                "status": "CLOSED",
                "grossPnl": float(ct["grossPnl"]),
                "charges": float(ct["charges"]),
                "netPnl": float(ct["netPnl"]),
            })

    # --- Strategy 2 (Intraday 15m ORB Open) ---
    orb = dual_pos.get("activeOrb")
    if orb and orb.get("status") == "OPEN":
        gross_u = round((float(orb["currentLtp"]) - float(orb["entryPrice"])) * int(orb["qty"]), 2)
        _upsert_trade(trades_by_id, {
            "tradeId": f"S2-ORB-{orb['tradeDate']}",
            "strategyId": 2,
            "strategyName": "Intraday 15m ORB Option Buying",
            "executionMode": "PAPER",
            "instrument": orb["symbol"],
            "side": "BUY",
            "qty": int(orb["qty"]),
            "entryTime": orb["entryTime"],
            "entryPrice": float(orb["entryPrice"]),
            "currentPrice": float(orb["currentLtp"]),
            "stopLoss": float(orb["slSpot"]),
            "target": f"Spot Trail >= {orb['trailTriggerSpot']} / 15:15 IST",
            "riskRewardRatio": "1 : 1.8+",
            "reason": f"15m ORB {orb['direction']} Breakout @ Spot {orb['entrySpot']}",
            "status": "OPEN",
            "unrealizedGrossPnl": gross_u,
            "charges": float(orb.get("entryCharges", 0.0)),
            "unrealizedNetPnl": float(orb.get("unrealizedPnl", 0.0)),
        })

    # --- Strategy 3 (Bull Put Credit Spread) ---
    if bps_pos.get("activePosition"):
        p = bps_pos["activePosition"]
        _upsert_trade(trades_by_id, {**p, "tradeId": f"S3-{p['tradeId']}"})
    for ct in bps_pos.get("closedTrades", []):
        _upsert_trade(trades_by_id, {**ct, "tradeId": f"S3-{ct['tradeId']}", "status": "CLOSED"})

    # --- Strategy 4 (Pullback Mean-Reversion) ---
    if mr_pos.get("activePosition"):
        p = mr_pos["activePosition"]
        _upsert_trade(trades_by_id, {**p, "tradeId": f"S4-{p['tradeId']}"})
    for ct in mr_pos.get("closedTrades", []):
        _upsert_trade(trades_by_id, {**ct, "tradeId": f"S4-{ct['tradeId']}", "status": "CLOSED"})

    # --- Strategy 5 (India ProPicks Swing) ---
    for op in propicks_pos.get("openPositions", []):
        ent_day = str(op.get("entryDate", ""))[:10]
        _upsert_trade(trades_by_id, {
            "tradeId": f"S5-{op['symbol']}-{ent_day}",
            "strategyId": 5,
            "strategyName": "India ProPicks AI Equity Swing",
            "executionMode": "PAPER",
            "instrument": f"{op['symbol']}.NS",
            "side": "BUY",
            "qty": int(op["qty"]),
            "entryTime": str(op["entryDate"]),
            "entryPrice": float(op["entryPrice"]),
            "currentPrice": float(op["currentPrice"]),
            "stopLoss": float(op["stopLoss"]),
            "target": float(op["target"]),
            "riskRewardRatio": "1 : 2.0",
            "reason": "ProPicks Score >= 75 STRONG SWING BUY (20>50 DMA, 1:2 R:R)",
            "status": "OPEN",
            "unrealizedGrossPnl": float(op.get("unrealizedGrossPnl", 0.0)),
            "charges": float(op.get("estimatedCharges", 0.0)),
            "unrealizedNetPnl": float(op.get("unrealizedNetPnl", 0.0)),
        })
    for ct in propicks_pos.get("closedTrades", []):
        ent_day = str(ct.get("entryDate", ""))[:10]
        _upsert_trade(trades_by_id, {
            "tradeId": f"S5-{ct['symbol']}-{ent_day}",
            "strategyId": 5,
            "strategyName": "India ProPicks AI Equity Swing",
            "executionMode": "PAPER",
            "instrument": f"{ct['symbol']}.NS",
            "side": "BUY",
            "qty": int(ct["qty"]),
            "entryTime": str(ct["entryDate"]),
            "entryPrice": float(ct["entryPrice"]),
            "currentPrice": float(ct["exitPrice"]),
            "exitTime": str(ct["exitDate"]),
            "exitPrice": float(ct["exitPrice"]),
            "exitReason": ct["exitReason"],
            "stopLoss": float(ct.get("stopLoss", 0.0)) if ct.get("stopLoss") else "Swing SL",
            "target": float(ct.get("target", 0.0)) if ct.get("target") else "1:2 Swing Target",
            "riskRewardRatio": "1 : 2.0",
            "reason": "ProPicks Score >= 75 STRONG SWING BUY",
            "status": "CLOSED",
            "grossPnl": float(ct["grossPnl"]),
            "charges": float(ct["charges"]),
            "netPnl": float(ct["netPnl"]),
        })

    ordered_trades = sorted(trades_by_id.values(), key=lambda x: str(x.get("entryTime", "")), reverse=True)
    ledger["trades"] = ordered_trades
    return ledger


def compute_individual_strategy_report(
    spec: dict[str, Any],
    trades: list[dict[str, Any]],
    backtest_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute all 14 individual strategy metrics (closed trades only for realized stats)."""
    strat_trades = [t for t in trades if int(t.get("strategyId", 0)) == spec["strategyId"]]
    closed = sorted([t for t in strat_trades if t.get("status") == "CLOSED"], key=lambda x: str(x.get("exitTime", "")))
    open_trades = [t for t in strat_trades if t.get("status") == "OPEN"]

    wins = [t for t in closed if float(t.get("netPnl", 0.0)) > 0]
    losses = [t for t in closed if float(t.get("netPnl", 0.0)) < 0]

    gross_profit = round(sum(float(t.get("netPnl", 0.0)) for t in wins), 2)
    gross_loss = round(abs(sum(float(t.get("netPnl", 0.0)) for t in losses)), 2)
    total_charges = round(sum(float(t.get("charges", 0.0)) for t in closed), 2)
    net_pnl = round(sum(float(t.get("netPnl", 0.0)) for t in closed), 2)

    avg_profit = round(gross_profit / len(wins), 2) if wins else 0.0
    avg_loss = round(gross_loss / len(losses), 2) if losses else 0.0
    pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)
    avg_rr = round(avg_profit / avg_loss, 2) if avg_loss > 0 else 0.0

    # Max drawdown & consecutive streaks on realized equity curve
    alloc = float(spec["allocatedCapital"])
    eq = alloc
    peak = alloc
    max_dd_rs = 0.0
    max_dd_pct = 0.0
    cur_w = cur_l = max_w = max_l = 0
    for ct in closed:
        p = float(ct.get("netPnl", 0.0))
        eq += p
        peak = max(peak, eq)
        dd_rs = max(peak - eq, 0.0)
        dd_pct = (dd_rs / peak * 100.0) if peak > 0 else 0.0
        max_dd_rs = max(max_dd_rs, dd_rs)
        max_dd_pct = max(max_dd_pct, dd_pct)
        if p > 0:
            cur_w += 1
            cur_l = 0
            max_w = max(max_w, cur_w)
        elif p < 0:
            cur_l += 1
            cur_w = 0
            max_l = max(max_l, cur_l)

    open_unrealized_net = round(sum(float(t.get("unrealizedNetPnl", 0.0)) for t in open_trades), 2)
    bt_data = None
    if backtest_summary and spec.get("backtestKey"):
        bt_data = backtest_summary.get("candidates", {}).get(spec["backtestKey"])

    return {
        **spec,
        "backtestPerformance": bt_data,
        "paperMetrics": {
            "totalTrades": len(closed),
            "winningTrades": len(wins),
            "losingTrades": len(losses),
            "winRatePct": round(len(wins) / len(closed) * 100.0, 2) if closed else 0.0,
            "grossProfit": gross_profit,
            "grossLoss": gross_loss,
            "charges": total_charges,
            "netPnl": net_pnl,
            "roiPct": round(net_pnl / alloc * 100.0, 2) if alloc > 0 else 0.0,
            "avgProfitPerTrade": avg_profit,
            "avgLossPerTrade": avg_loss,
            "profitFactor": pf,
            "maxDrawdownRs": round(max_dd_rs, 2),
            "maxDrawdownPct": round(max_dd_pct, 2),
            "avgRiskRewardRatio": avg_rr,
            "maxConsecutiveWins": max_w,
            "maxConsecutiveLosses": max_l,
            "openPositionsCount": len(open_trades),
            "openUnrealizedNetPnl": open_unrealized_net,
        },
        "openPositions": open_trades,
        "tradeRegister": strat_trades,
    }


def _period_pnl(closed: list[dict[str, Any]], start_iso: str, end_iso: str) -> dict[str, Any]:
    sub = [
        t for t in closed
        if (_normalize_date(t.get("exitTime")) or "") >= start_iso
        and (_normalize_date(t.get("exitTime")) or "") <= end_iso
    ]
    net = round(sum(float(t.get("netPnl", 0.0)) for t in sub), 2)
    chg = round(sum(float(t.get("charges", 0.0)) for t in sub), 2)
    return {"trades": len(sub), "charges": chg, "netPnl": net}


def build_five_strategy_portfolio_report(
    now_ist: datetime | None = None,
    ledger_path: Path = LEDGER_FILE,
    state_path: Path = STATE_FILE,
) -> dict[str, Any]:
    if now_ist is None:
        now_ist = datetime.now(IST).replace(tzinfo=None)
    today = now_ist.date()
    today_iso = today.isoformat()
    week_start_iso = (today - timedelta(days=today.weekday())).isoformat()
    month_start_iso = today.replace(day=1).isoformat()
    ytd_start_iso = today.replace(month=1, day=1).isoformat()

    dual_pos = _read_json(DUAL_POS_FILE, {"activeWeekly": None, "activeOrb": None, "closedTrades": []})
    bps_pos = _read_json(BPS_POS_FILE, {"activePosition": None, "closedTrades": []})
    mr_pos = _read_json(MR_POS_FILE, {"activePosition": None, "closedTrades": []})
    propicks_pos = _read_json(PROPICK_POS_FILE, {"openPositions": [], "closedTrades": []})
    backtest_summary = _read_json(BACKTEST_FILE, {})

    ledger = load_portfolio_ledger(ledger_path)
    ledger = _sync_from_independent_ledgers(ledger, dual_pos, bps_pos, mr_pos, propicks_pos)
    ledger["lastSyncedAt"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    save_portfolio_ledger(ledger, ledger_path)

    all_trades = ledger["trades"]
    reports = [
        compute_individual_strategy_report(spec, all_trades, backtest_summary)
        for spec in STRATEGY_SPECS
    ]

    # Consolidated Monthly Comparison Matrix (CLOSED trades inside current month only)
    closed_all = [t for t in all_trades if t.get("status") == "CLOSED"]
    monthly_closed = [
        t for t in closed_all
        if (_normalize_date(t.get("exitTime")) or "").startswith(today_iso[:7])
    ]

    monthly_matrix: list[dict[str, Any]] = []
    tot_trades = tot_wins = tot_losses = 0
    tot_gp = tot_gl = tot_chg = tot_net = 0.0
    for spec in STRATEGY_SPECS:
        sid = spec["strategyId"]
        sc = [t for t in monthly_closed if int(t.get("strategyId", 0)) == sid]
        sw = [t for t in sc if float(t.get("netPnl", 0.0)) > 0]
        sl = [t for t in sc if float(t.get("netPnl", 0.0)) < 0]
        gp = round(sum(float(t.get("netPnl", 0.0)) for t in sw), 2)
        gl = round(abs(sum(float(t.get("netPnl", 0.0)) for t in sl)), 2)
        chg = round(sum(float(t.get("charges", 0.0)) for t in sc), 2)
        net = round(sum(float(t.get("netPnl", 0.0)) for t in sc), 2)
        wr = round(len(sw) / len(sc) * 100.0, 2) if sc else 0.0
        monthly_matrix.append({
            "strategyId": sid,
            "name": spec["name"],
            "totalTrades": len(sc),
            "winningTrades": len(sw),
            "losingTrades": len(sl),
            "grossProfit": gp,
            "grossLoss": gl,
            "charges": chg,
            "netPnl": net,
            "winRatePct": wr,
        })
        tot_trades += len(sc)
        tot_wins += len(sw)
        tot_losses += len(sl)
        tot_gp += gp
        tot_gl += gl
        tot_chg += chg
        tot_net += net

    monthly_totals = {
        "totalTrades": tot_trades,
        "winningTrades": tot_wins,
        "losingTrades": tot_losses,
        "grossProfit": round(tot_gp, 2),
        "grossLoss": round(tot_gl, 2),
        "charges": round(tot_chg, 2),
        "netPnl": round(tot_net, 2),
        "winRatePct": round(tot_wins / tot_trades * 100.0, 2) if tot_trades else 0.0,
    }

    total_capital = sum(s["allocatedCapital"] for s in STRATEGY_SPECS)
    overall_realized = round(sum(r["paperMetrics"]["netPnl"] for r in reports), 2)
    overall_open_unrealized = round(sum(r["paperMetrics"]["openUnrealizedNetPnl"] for r in reports), 2)

    period_summary = {
        "daily": _period_pnl(closed_all, today_iso, today_iso),
        "weekly": _period_pnl(closed_all, week_start_iso, today_iso),
        "monthly": _period_pnl(closed_all, month_start_iso, today_iso),
        "ytd": _period_pnl(closed_all, ytd_start_iso, today_iso),
        "overallRealized": {
            "trades": len(closed_all),
            "charges": round(sum(float(t.get("charges", 0.0)) for t in closed_all), 2),
            "netPnl": overall_realized,
            "roiPct": round(overall_realized / total_capital * 100.0, 2) if total_capital > 0 else 0.0,
        },
        "openUnrealizedMtm": overall_open_unrealized,
        "openPositionsCount": sum(r["paperMetrics"]["openPositionsCount"] for r in reports),
        "note": "Realized Daily/Weekly/Monthly/YTD P&L includes ONLY CLOSED trades after 2026 Indian charges. Open MTM is tracked separately.",
    }

    # Risk-adjusted ranking (falls back to OOS/Full Sharpe if paper trade count < 3)
    ranking_rows = []
    for r in reports:
        pm = r["paperMetrics"]
        bt = r.get("backtestPerformance") or {}
        bt_oos = bt.get("oos") or bt.get("full") or {}
        if pm["totalTrades"] >= 3:
            risk_adj = round(pm["roiPct"] / max(pm["maxDrawdownPct"], 1.0), 2)
            basis = "LIVE_PAPER_TRADES"
        else:
            risk_adj = float(bt_oos.get("sharpe", 0.0))
            basis = "OOS_BACKTEST" if bt_oos else "FORWARD_PAPER_ONLY"
        in_drawdown = pm["maxDrawdownPct"] >= 5.0 or pm["netPnl"] < 0
        diag = (
            "Insufficient closed paper trades yet (< 3); evaluating via out-of-sample benchmark while collecting paper ledger."
            if pm["totalTrades"] < 3
            else (
                "Positive risk-adjusted paper execution; continue unchanged."
                if pm["netPnl"] >= 0 and pm["profitFactor"] >= 1.2
                else "Negative paper expectancy or drawdown; inspect SL/slippage before increasing size."
            )
        )
        ranking_rows.append({
            "strategyId": r["strategyId"],
            "name": r["name"],
            "riskAdjustedScore": risk_adj,
            "rankingBasis": basis,
            "paperNetPnl": pm["netPnl"],
            "paperWinRatePct": pm["winRatePct"],
            "paperProfitFactor": pm["profitFactor"],
            "paperMaxDdPct": pm["maxDrawdownPct"],
            "inDrawdown": in_drawdown,
            "diagnosis": diag,
            "ruleChangePolicy": "No live rule modified automatically; improvements require documented IS/OOS validation.",
        })
    ranking_rows.sort(key=lambda x: (-x["riskAdjustedScore"], -x["paperNetPnl"]))

    dual_st = _read_json(DUAL_STATE_FILE, {})
    bps_st = _read_json(BPS_STATE_FILE, {})
    mr_st = _read_json(MR_STATE_FILE, {})
    pro_st = _read_json(PROPICK_STATE_FILE, {})

    data_disclosures = {
        "executionMode": "PAPER_TRADING_FIRST",
        "realMoneyAuthorized": False,
        "monthLabel": today.strftime("%B %Y"),
        "feeds": {
            "strategy1And2Feed": dual_st.get("feedSource", "NOT_RUN_YET"),
            "strategy3Feed": bps_st.get("feedSource", "NOT_RUN_YET"),
            "strategy4Feed": mr_st.get("feedSource", "NOT_RUN_YET"),
            "strategy5LiveQuotesMatched": pro_st.get("liveYahooMatchedCount", 0),
        },
        "brokerConnected": bool((dual_st.get("angelOneStatus") or {}).get("connected", False)),
    }

    output = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "totalAllocatedCapital": total_capital,
        "disclosures": data_disclosures,
        "periodPnl": period_summary,
        "monthlyMatrix": monthly_matrix,
        "monthlyTotals": monthly_totals,
        "strategyReports": reports,
        "rankingAndDiagnostics": ranking_rows,
        "rejectedCandidates": {
            k: v
            for k, v in (backtest_summary.get("candidates") or {}).items()
            if k not in {s["backtestKey"] for s in STRATEGY_SPECS if s.get("backtestKey")}
        },
        "allTrades": all_trades,
    }
    state_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    return output


if __name__ == "__main__":
    report = build_five_strategy_portfolio_report()
    print(json.dumps({
        "updatedAt": report["updatedAt"],
        "totalAllocatedCapital": report["totalAllocatedCapital"],
        "periodPnl": report["periodPnl"],
        "monthlyTotals": report["monthlyTotals"],
        "rankingTop": [(r["strategyId"], r["name"], r["riskAdjustedScore"], r["rankingBasis"]) for r in report["rankingAndDiagnostics"]],
    }, indent=2))
