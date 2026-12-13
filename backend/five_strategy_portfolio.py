"""Unified 5-Strategy Paper-Trading Register, Individual Strategy Reports & Consolidated Monthly P&L.

Tracks the Top 5 backtest-validated strategies sourced from @jabalpursharebazarclass.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from typing import Any
import zoneinfo

BACKEND_DIR = Path(__file__).resolve().parent
IST = zoneinfo.ZoneInfo("Asia/Kolkata")

LEDGER_FILE = BACKEND_DIR / "jsb_five_strategy_ledger.json"
STATE_FILE = BACKEND_DIR / "five_strategy_portfolio_state.json"
BACKTEST_FILE = BACKEND_DIR / "jsb_backtest_summary.json"

JSB_POS_FILES = {
    1: BACKEND_DIR / "jsb1_monthly_positions.json",
    2: BACKEND_DIR / "jsb2_weekly_positions.json",
    3: BACKEND_DIR / "jsb3_nondir_positions.json",
    4: BACKEND_DIR / "jsb4_p1p2_positions.json",
    5: BACKEND_DIR / "jsb5_directional_positions.json",
}

STRATEGY_SPECS: list[dict[str, Any]] = [
    {
        "strategyId": 1,
        "code": "JSB_1_MONTHLY_HEDGING",
        "name": "JSB #1 Monthly Option Hedging",
        "sourceVideo": "https://www.youtube.com/watch?v=BWlVVb8oExI",
        "executionMode": "PAPER",
        "allocatedCapital": 400_000.0,
        "market": "NSE NIFTY 50 Index Monthly Options",
        "timeframe": "Monthly Positional (12th -> Monthly Expiry)",
        "backtestKey": "JSB #1 Monthly Option Hedging (Risk-Capped 12% TP / 5% SL)",
        "entryRule": "Deploy 12th-18th window @ 12:00 PM IST: Sell ~Rs175 CE & PE + Buy ~Rs20 far-OTM protective wings.",
        "exitRule": "+12% monthly profit booking, -5% protective risk cap, or monthly expiry Tuesday 15:15 IST.",
    },
    {
        "strategyId": 2,
        "code": "JSB_2_WEEKLY_HEDGING",
        "name": "JSB #2 Weekly Expiry Hedging",
        "sourceVideo": "https://www.youtube.com/watch?v=khP91HkJPuQ",
        "executionMode": "PAPER",
        "allocatedCapital": 400_000.0,
        "market": "NSE NIFTY 50 Index Weekly Options",
        "timeframe": "Weekly Positional (Tuesday Expiry)",
        "backtestKey": "JSB Weekly Hedging (khP91HkJPuQ)",
        "entryRule": "VRP (VIX - RV20) >= 0% & VIX <= 25%, non-expiry trading day: Sell ~0.18-delta CE/PE + +/-500pt wings.",
        "exitRule": "+65% of net credit target, -2.5% capital SL, or Tuesday expiry 15:15 IST.",
    },
    {
        "strategyId": 3,
        "code": "JSB_3_NONDIR_5STRIKE",
        "name": "JSB #3 Non-Directional 5-Strike Buffer",
        "sourceVideo": "https://www.youtube.com/watch?v=qzTT9826Huo",
        "executionMode": "PAPER",
        "allocatedCapital": 300_000.0,
        "market": "NSE NIFTY 50 Index Intraday Options",
        "timeframe": "Intraday (Post-10:00 AM -> 15:15 IST)",
        "backtestKey": "JSB #2 Non-Directional 5-Strike Buffer Hedging",
        "entryRule": "Avoid 9:15 chaos; deploy 10:00 AM skipping 5 ATM strikes (+/-300 OTM short CE/PE + +/-650 wings).",
        "exitRule": "+1.5% intraday theta target, -2.0% stop-loss, or hard square-off at 15:15 IST.",
    },
    {
        "strategyId": 4,
        "code": "JSB_4_P1P2_MOMENTUM_SPREAD",
        "name": "JSB #4 Big Momentum P1/P2 Spread",
        "sourceVideo": "https://www.youtube.com/watch?v=zjHP98ksBYs",
        "executionMode": "PAPER",
        "allocatedCapital": 300_000.0,
        "market": "NSE NIFTY 50 Index Intraday Option Spreads",
        "timeframe": "30-Min Levels (P1/P2) + 5-Min Breakout",
        "backtestKey": "JSB #3 Big Momentum P1/P2 (Hedged Spread)",
        "entryRule": "Breakout above/below last 30m candle High/Low of BOTH previous 2 trading days (P1 & P2) -> ATM/200pt Debit Spread.",
        "exitRule": "0.35% spot SL, 0.70% spot Target (1:2 R:R), or hard EOD exit at 15:15 IST.",
    },
    {
        "strategyId": 5,
        "code": "JSB_5_DIRECTIONAL_SPREAD",
        "name": "JSB #5 Directional Trend Spread",
        "sourceVideo": "https://www.youtube.com/watch?v=tSRsdY4WXt8",
        "executionMode": "PAPER",
        "allocatedCapital": 300_000.0,
        "market": "NSE NIFTY 50 Index Options",
        "timeframe": "Weekly Trend Credit Spread",
        "backtestKey": "JSB #6 Directional Trend Hedged Spread",
        "entryRule": "Spot > 20 > 50 DMA -> Bull Put Credit Spread (-1.5%/-3.5% PE); Spot < 20 < 50 DMA -> Bear Call Credit Spread.",
        "exitRule": "+60% of net credit target, -150% net credit SL, or Tuesday expiry 15:15 IST.",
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

    if existing.get("status") in ("CLOSED", "CANCELLED") and incoming.get("status") == "OPEN":
        return

    ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    if incoming.get("status") == "OPEN":
        if existing.get("stopLoss") is not None and incoming.get("stopLoss") is not None and str(existing["stopLoss"]) != str(incoming["stopLoss"]):
            existing.setdefault("slModifications", []).append({
                "timestamp": ts,
                "oldSl": existing["stopLoss"],
                "newSl": incoming["stopLoss"],
                "reason": "Rule-based SL adjustment",
            })
        if existing.get("target") is not None and incoming.get("target") is not None and str(existing["target"]) != str(incoming["target"]):
            existing.setdefault("targetModifications", []).append({
                "timestamp": ts,
                "oldTarget": existing["target"],
                "newTarget": incoming["target"],
                "reason": "Rule-based Target adjustment",
            })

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


def sync_from_jsb_ledgers(ledger: dict[str, Any], pos_by_sid: dict[int, dict[str, Any]]) -> dict[str, Any]:
    trades_by_id: dict[str, dict[str, Any]] = {t["tradeId"]: t for t in ledger.get("trades", [])}
    for sid, pos_data in pos_by_sid.items():
        if pos_data.get("activePosition"):
            _upsert_trade(trades_by_id, {**pos_data["activePosition"]})
        for ct in pos_data.get("closedTrades", []):
            _upsert_trade(trades_by_id, {**ct, "status": ct.get("status", "CLOSED")})
    ledger["trades"] = sorted(trades_by_id.values(), key=lambda x: str(x.get("entryTime", "")), reverse=True)
    return ledger


def compute_individual_strategy_report(
    spec: dict[str, Any],
    trades: list[dict[str, Any]],
    backtest_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute all 14 individual metrics (closed trades only for realized P&L)."""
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

    alloc = float(spec["allocatedCapital"])
    eq = peak = alloc
    max_dd_rs = max_dd_pct = 0.0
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
    bt_data = backtest_summary.get(spec["backtestKey"]) if (backtest_summary and spec.get("backtestKey")) else None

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
        if start_iso <= (_normalize_date(t.get("exitTime")) or "") <= end_iso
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

    pos_by_sid = {sid: _read_json(p, {"activePosition": None, "closedTrades": []}) for sid, p in JSB_POS_FILES.items()}
    backtest_summary = _read_json(BACKTEST_FILE, {})

    ledger = load_portfolio_ledger(ledger_path)
    ledger = sync_from_jsb_ledgers(ledger, pos_by_sid)
    ledger["lastSyncedAt"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    save_portfolio_ledger(ledger, ledger_path)

    all_trades = ledger["trades"]
    reports = [
        compute_individual_strategy_report(spec, all_trades, backtest_summary)
        for spec in STRATEGY_SPECS
    ]

    closed_all = [t for t in all_trades if t.get("status") == "CLOSED"]
    monthly_closed = [t for t in closed_all if (_normalize_date(t.get("exitTime")) or "").startswith(today_iso[:7])]

    monthly_matrix = []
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
            "winRatePct": round(len(sw) / len(sc) * 100.0, 2) if sc else 0.0,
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

    ranking_rows = []
    for r in reports:
        pm = r["paperMetrics"]
        bt = r.get("backtestPerformance") or {}
        bt_ref = bt.get("oos") or bt.get("full") or {}
        if pm["totalTrades"] >= 3:
            risk_adj = round(pm["roiPct"] / max(pm["maxDrawdownPct"], 1.0), 2)
            basis = "LIVE_PAPER_TRADES"
        else:
            risk_adj = float(bt_ref.get("sharpe", 0.0))
            basis = "OOS_BACKTEST" if bt.get("oos") else "INTRADAY_5M_BACKTEST"
        in_drawdown = pm["maxDrawdownPct"] >= 5.0 or pm["netPnl"] < 0
        diag = (
            "Collecting live paper ledger (< 3 closed trades); ranking uses verified out-of-sample/intraday backtest Sharpe."
            if pm["totalTrades"] < 3
            else (
                "Positive risk-adjusted paper execution; continue unchanged."
                if pm["netPnl"] >= 0 and pm["profitFactor"] >= 1.2
                else "Negative paper expectancy or drawdown; review entry filter & slippage before scaling."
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

    selected_keys = {s["backtestKey"] for s in STRATEGY_SPECS if s.get("backtestKey")}
    output = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "sourceChannel": "https://www.youtube.com/@jabalpursharebazarclass",
        "totalAllocatedCapital": total_capital,
        "disclosures": {
            "executionMode": "PAPER_TRADING_FIRST",
            "realMoneyAuthorized": False,
            "monthLabel": today.strftime("%B %Y"),
            "brokerConnected": False,
        },
        "periodPnl": period_summary,
        "monthlyMatrix": monthly_matrix,
        "monthlyTotals": monthly_totals,
        "strategyReports": reports,
        "rankingAndDiagnostics": ranking_rows,
        "rejectedCandidates": {k: v for k, v in backtest_summary.items() if k not in selected_keys},
        "allTrades": all_trades,
    }
    state_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    return output


if __name__ == "__main__":
    report = build_five_strategy_portfolio_report()
    print(json.dumps({
        "updatedAt": report["updatedAt"],
        "sourceChannel": report["sourceChannel"],
        "totalAllocatedCapital": report["totalAllocatedCapital"],
        "rankingTop": [(r["strategyId"], r["name"], r["riskAdjustedScore"], r["rankingBasis"]) for r in report["rankingAndDiagnostics"]],
    }, indent=2))
