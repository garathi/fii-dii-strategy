"""Strategy 4 (Independent Paper Runner): Uptrend Pullback Mean-Reversion (RSI2 < 20 inside 50 > 100 DMA)."""

from datetime import datetime, time
import json
import os
from pathlib import Path
import sys
from typing import Any, Optional

import numpy as np
import pandas as pd
import yfinance as yf

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from angelone_feed import fetch_market_snapshot_with_fallback
from nse_calendar import get_deployment_schedule, is_nse_trading_day

STATE_FILE = BACKEND_DIR / "pullback_mr_state.json"
POSITIONS_FILE = BACKEND_DIR / "pullback_mr_positions.json"
ALLOCATED_CAPITAL = 300_000.0
LOT_SIZE = int(os.getenv("DUAL_ENGINE_LOT_SIZE", "65"))


def _compute_rsi(close: pd.Series, period: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0).rolling(period).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period).mean()
    rs = gain / loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def estimate_futures_charges(buy_val: float, sell_val: float) -> float:
    brokerage = 40.0  # Rs 20 entry + Rs 20 exit
    stt = sell_val * 0.0002
    nse = (buy_val + sell_val) * 0.0000173
    sebi = (buy_val + sell_val) * 0.000001
    stamp = buy_val * 0.00002
    gst = 0.18 * (brokerage + nse + sebi)
    slippage = (buy_val + sell_val) * 0.0003
    return round(brokerage + stt + nse + sebi + stamp + gst + slippage, 2)


def load_ledger(path: Path = POSITIONS_FILE) -> dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"activePosition": None, "closedTrades": []}


def save_ledger(ledger: dict[str, Any], path: Path = POSITIONS_FILE) -> None:
    ledger["closedTrades"] = ledger.get("closedTrades", [])[-200:]
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def update_pullback_mr_for_tick(
    ledger: dict[str, Any],
    now_ist: datetime,
    spot: float,
    prior_close: float,
    sma50: float,
    sma100: float,
    rsi2: float,
    rsi14: float,
    atr14: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Advance Strategy 4 (Pullback Mean-Reversion) in PAPER mode with 2026 NSE futures charges."""
    exit_events: list[dict[str, Any]] = []
    today = now_ist.date()
    t = now_ist.time()
    qty = LOT_SIZE
    is_live_window = is_nse_trading_day(today) and time(9, 20) <= t <= time(15, 25)
    qualified = (prior_close > sma50) and (sma50 > sma100) and (rsi2 < 20.0) and (rsi14 > 42.0)

    active = ledger.get("activePosition")
    if active is None and qualified and is_live_window:
        sl_dist = round(max(atr14 * 1.5, spot * 0.015), 2)
        sl_px = round(spot - sl_dist, 2)
        tgt_px = round(spot + sl_dist * 2.0, 2)
        est_chg = estimate_futures_charges(spot * qty, spot * qty)
        active = {
            "tradeId": f"MR-{today.strftime('%Y%m%d')}-{now_ist.strftime('%H%M')}",
            "strategyId": 4,
            "strategyName": "Pullback Mean-Reversion (RSI2 in 50DMA Uptrend)",
            "executionMode": "PAPER",
            "instrument": "NIFTY 50 FUT / ETF EQUIV",
            "side": "BUY",
            "qty": qty,
            "entryDate": today.isoformat(),
            "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "entryPrice": round(spot, 2),
            "currentPrice": round(spot, 2),
            "initialStopLoss": sl_px,
            "stopLoss": sl_px,
            "initialTarget": tgt_px,
            "target": tgt_px,
            "riskRewardRatio": "1 : 2.0",
            "reason": f"Uptrend Pullback: Prior Close {prior_close:,.1f} > 50DMA {sma50:,.1f} > 100DMA {sma100:,.1f}, RSI(2)={rsi2:.1f} < 20, RSI(14)={rsi14:.1f}",
            "estimatedCharges": est_chg,
            "unrealizedGrossPnl": 0.0,
            "unrealizedNetPnl": round(-est_chg, 2),
            "status": "OPEN",
        }
        ledger["activePosition"] = active

    elif active is not None:
        active["currentPrice"] = round(spot, 2)
        buy_v = float(active["entryPrice"]) * qty
        sell_v = spot * qty
        gross = round(sell_v - buy_v, 2)
        chg = estimate_futures_charges(buy_v, sell_v)
        net = round(gross - chg, 2)
        active["estimatedCharges"] = chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        days_held = (today - datetime.strptime(active["entryDate"], "%Y-%m-%d").date()).days
        exit_reason: Optional[str] = None
        if spot <= float(active["stopLoss"]):
            exit_reason = "STOP_LOSS"
        elif spot >= float(active["target"]):
            exit_reason = "TARGET_1TO2_HIT"
        elif rsi2 >= 70.0 and today.isoformat() != active["entryDate"]:
            exit_reason = "RSI2_RECOVERY"
        elif days_held >= 12:
            exit_reason = "TIME_STOP_MAX_HOLD"

        if exit_reason:
            closed = {
                **active,
                "status": "CLOSED",
                "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "exitPrice": round(spot, 2),
                "exitReason": exit_reason,
                "grossPnl": gross,
                "charges": chg,
                "netPnl": net,
            }
            ledger.setdefault("closedTrades", []).append(closed)
            exit_events.append(closed)
            ledger["activePosition"] = None

    return ledger, exit_events


def evaluate_pullback_mr(
    positions_path: Path = POSITIONS_FILE,
    state_path: Path = STATE_FILE,
) -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot = float(snap["spot"])
    now_ist: datetime = snap["nowIst"]

    df_1y = yf.download("^NSEI", period="9mo", interval="1d", progress=False)
    if isinstance(df_1y.columns, pd.MultiIndex):
        df_1y.columns = [c[0] for c in df_1y.columns]
    df_1y = df_1y.dropna().reset_index()

    if len(df_1y) >= 105:
        closes = df_1y["Close"].astype(float)
        sma50 = float(closes.rolling(50).mean().iloc[-1])
        sma100 = float(closes.rolling(100).mean().iloc[-1])
        rsi2 = float(_compute_rsi(closes, 2).iloc[-1])
        rsi14 = float(_compute_rsi(closes, 14).iloc[-1])
        atr14 = float((df_1y["High"] - df_1y["Low"]).astype(float).rolling(14).mean().iloc[-1])
        prior_close = float(closes.iloc[-1])
    else:
        prior_close, sma50, sma100, rsi2, rsi14, atr14 = spot, spot, spot, 50.0, 50.0, spot * 0.01

    sched = get_deployment_schedule(now_ist)
    ledger = load_ledger(positions_path)
    ledger, exit_events = update_pullback_mr_for_tick(
        ledger=ledger,
        now_ist=now_ist,
        spot=spot,
        prior_close=prior_close,
        sma50=sma50,
        sma100=sma100,
        rsi2=rsi2,
        rsi14=rsi14,
        atr14=atr14,
    )
    save_ledger(ledger, positions_path)

    res = {
        "strategyId": 4,
        "strategyName": "Pullback Mean-Reversion (RSI2 in 50DMA Uptrend)",
        "executionMode": "PAPER",
        "allocatedCapital": ALLOCATED_CAPITAL,
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "feedSource": snap["feedSource"],
        "schedule": sched,
        "market": {
            "niftySpot": round(spot, 2),
            "priorClose": round(prior_close, 2),
            "sma50": round(sma50, 2),
            "sma100": round(sma100, 2),
            "rsi2": round(rsi2, 2),
            "rsi14": round(rsi14, 2),
            "atr14": round(atr14, 2),
        },
        "activePosition": ledger.get("activePosition"),
        "closedTrades": ledger.get("closedTrades", []),
        "exitEvents": exit_events,
    }
    state_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


if __name__ == "__main__":
    print(json.dumps(evaluate_pullback_mr(), indent=2))
