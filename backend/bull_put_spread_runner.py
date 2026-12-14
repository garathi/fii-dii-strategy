"""Strategy 3 (Independent Paper Runner): Weekly Bull Put Credit Spread in Uptrend."""

from datetime import date, datetime, time, timedelta
import json
import os
from pathlib import Path
import sys
from typing import Any, Optional

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from angelone_feed import fetch_market_snapshot_with_fallback
from dual_engine_runner import (
    _angel_option_symbol,
    _bsm_price_and_delta,
    _iv_with_skew,
    estimate_2026_order_charges,
)
from nse_calendar import get_deployment_schedule, is_nse_trading_day, next_tuesday_expiry

STATE_FILE = BACKEND_DIR / "bull_put_state.json"
POSITIONS_FILE = BACKEND_DIR / "bull_put_positions.json"
ALLOCATED_CAPITAL = 300_000.0
LOT_SIZE = int(os.getenv("DUAL_ENGINE_LOT_SIZE", "65"))
LOTS = 2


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


def update_bull_put_for_tick(
    ledger: dict[str, Any],
    now_ist: datetime,
    spot: float,
    sma50: float,
    vix: float,
    vrp: float,
    expiry: date,
    sell_strike: int,
    buy_strike: int,
    sell_ltp: float,
    buy_ltp: float,
    quote_fn: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Advance Strategy 3 (Bull Put Credit Spread) in PAPER mode with 2026 NSE charges."""
    exit_events: list[dict[str, Any]] = []
    today = now_ist.date()
    t = now_ist.time()
    qty = LOTS * LOT_SIZE
    qualified = (spot > sma50) and (vrp >= 0.0) and (vix <= 24.0)
    is_live_window = is_nse_trading_day(today) and time(9, 25) <= t <= time(15, 15) and today != expiry

    active = ledger.get("activePosition")
    if active is None and qualified and is_live_window:
        net_credit_pts = round(sell_ltp - buy_ltp, 2)
        if net_credit_pts >= 3.0:
            entry_chg = round(
                estimate_2026_order_charges(sell_ltp, qty, "SELL")
                + estimate_2026_order_charges(buy_ltp, qty, "BUY"),
                2,
            )
            target_pts = round(net_credit_pts * 0.60, 2)
            sl_pts = round(net_credit_pts * 1.50, 2)
            target_rs = round(target_pts * qty, 2)
            sl_rs = round(sl_pts * qty, 2)

            active = {
                "tradeId": f"BPS-{today.strftime('%Y%m%d')}-{now_ist.strftime('%H%M')}",
                "strategyId": 3,
                "strategyName": "Weekly Bull Put Credit Spread (Uptrend)",
                "executionMode": "PAPER",
                "instrument": f"NIFTY {sell_strike}/{buy_strike} PE Spread",
                "side": "SELL",
                "qty": qty,
                "lots": LOTS,
                "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "expiryDate": expiry.isoformat(),
                "sellStrike": sell_strike,
                "buyStrike": buy_strike,
                "sellSymbol": _angel_option_symbol(expiry, sell_strike, "PE"),
                "buySymbol": _angel_option_symbol(expiry, buy_strike, "PE"),
                "entrySellLtp": round(sell_ltp, 2),
                "entryBuyLtp": round(buy_ltp, 2),
                "currentSellLtp": round(sell_ltp, 2),
                "currentBuyLtp": round(buy_ltp, 2),
                "entryPrice": net_credit_pts,
                "currentPrice": net_credit_pts,
                "stopLoss": round(net_credit_pts + sl_pts, 2),
                "target": round(max(net_credit_pts - target_pts, 0.5), 2),
                "targetRs": target_rs,
                "stopLossRs": sl_rs,
                "riskRewardRatio": "1 : 0.40 (80% WR credit spread)",
                "reason": f"Spot {spot:,.1f} > 50DMA {sma50:,.1f}, VRP {vrp:+.2f}% >= 0, VIX {vix:.2f}% <= 24%",
                "entryCharges": entry_chg,
                "estimatedCharges": round(entry_chg * 2.0, 2),
                "unrealizedGrossPnl": 0.0,
                "unrealizedNetPnl": round(-entry_chg * 2.0, 2),
                "status": "OPEN",
            }
            ledger["activePosition"] = active

    elif active is not None:
        cur_sell, _ = quote_fn(int(active["sellStrike"]), "PE")
        cur_buy, _ = quote_fn(int(active["buyStrike"]), "PE")
        cur_spread = round(cur_sell - cur_buy, 2)
        active["currentSellLtp"] = round(cur_sell, 2)
        active["currentBuyLtp"] = round(cur_buy, 2)
        active["currentPrice"] = cur_spread

        gross = round(((float(active["entrySellLtp"]) - cur_sell) + (cur_buy - float(active["entryBuyLtp"]))) * qty, 2)
        exit_chg = round(
            estimate_2026_order_charges(cur_sell, qty, "BUY")
            + estimate_2026_order_charges(cur_buy, qty, "SELL"),
            2,
        )
        total_chg = round(float(active["entryCharges"]) + exit_chg, 2)
        net = round(gross - total_chg, 2)
        active["estimatedCharges"] = total_chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        stored_exp = date.fromisoformat(active["expiryDate"])
        force_exp = (today > stored_exp) or (today == stored_exp and t >= time(15, 15))

        exit_reason: Optional[str] = None
        if gross >= float(active["targetRs"]):
            exit_reason = "TARGET_60PCT_CREDIT"
        elif gross <= -float(active["stopLossRs"]):
            exit_reason = "STOP_LOSS_150PCT_CREDIT"
        elif force_exp:
            exit_reason = "EXPIRY_EXIT"

        if exit_reason:
            closed = {
                **active,
                "status": "CLOSED",
                "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "exitPrice": cur_spread,
                "exitReason": exit_reason,
                "grossPnl": gross,
                "charges": total_chg,
                "netPnl": net,
            }
            ledger.setdefault("closedTrades", []).append(closed)
            exit_events.append(closed)
            ledger["activePosition"] = None

    return ledger, exit_events


def evaluate_bull_put_spread(
    positions_path: Path = POSITIONS_FILE,
    state_path: Path = STATE_FILE,
) -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot = float(snap["spot"])
    vix = float(snap["vix"])
    now_ist: datetime = snap["nowIst"]
    daily_df = snap["dailyNifty"]
    angel = snap.get("angelClient")
    nse_ltps = snap.get("nseOptionLtps") or {}
    nse_by_exp = snap.get("nseOptionLtpsByExpiry") or {}

    if not daily_df.empty and len(daily_df) >= 21:
        closes = daily_df["Close"].astype(float)
        sma50 = float(closes.tail(50).mean()) if len(closes) >= 50 else float(closes.mean())
        rets = np.log(closes / closes.shift(1)).dropna()
        rv20 = float(rets.tail(20).std(ddof=1) * np.sqrt(252.0) * 100.0)
    else:
        sma50 = spot
        rv20 = max(vix - 1.0, 10.0)
    vrp = round(vix - rv20, 2)

    sched = get_deployment_schedule(now_ist)
    dep_date = date.fromisoformat(sched["deploymentDate"])
    expiry = next_tuesday_expiry(dep_date)
    if dep_date == expiry and now_ist.time() >= time(15, 0):
        expiry = next_tuesday_expiry(dep_date + timedelta(days=1))

    dte_days = max((expiry - now_ist.date()).days * 5.0 / 7.0, 0.5)
    dte_years = dte_days / 252.0
    atm_iv = max(vix / 100.0, 0.08)

    sell_k = int(round((spot * 0.985) / 50.0) * 50)
    buy_k = int(round((spot * 0.965) / 50.0) * 50)

    def _quote(strike: int, opt_type: str) -> tuple[float, str]:
        sym = _angel_option_symbol(expiry, strike, opt_type)
        if angel is not None:
            px = angel.fetch_option_ltp(sym)
            if px is not None:
                return px, "LIVE_ANGELONE"
        exp_key = (expiry.isoformat(), int(strike), opt_type)
        if exp_key in nse_by_exp:
            return nse_by_exp[exp_key], "LIVE_NSE_OPTION_CHAIN"
        if (int(strike), opt_type) in nse_ltps:
            return nse_ltps[(int(strike), opt_type)], "LIVE_NSE_OPTION_CHAIN"
        iv = _iv_with_skew(atm_iv, spot, strike, dte_days)
        px, _ = _bsm_price_and_delta(spot, strike, dte_years, iv, opt_type)
        return px, "BSM_FROM_LIVE_1M_SPOT_VIX"

    sell_px, px_src = _quote(sell_k, "PE")
    buy_px, _ = _quote(buy_k, "PE")

    ledger = load_ledger(positions_path)
    ledger, exit_events = update_bull_put_for_tick(
        ledger=ledger,
        now_ist=now_ist,
        spot=spot,
        sma50=sma50,
        vix=vix,
        vrp=vrp,
        expiry=expiry,
        sell_strike=sell_k,
        buy_strike=buy_k,
        sell_ltp=sell_px,
        buy_ltp=buy_px,
        quote_fn=_quote,
    )
    save_ledger(ledger, positions_path)

    res = {
        "strategyId": 3,
        "strategyName": "Weekly Bull Put Credit Spread (Uptrend)",
        "executionMode": "PAPER",
        "allocatedCapital": ALLOCATED_CAPITAL,
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "feedSource": snap["feedSource"],
        "optionPriceSource": px_src,
        "schedule": sched,
        "market": {
            "niftySpot": round(spot, 2),
            "sma50": round(sma50, 2),
            "indiaVix": round(vix, 2),
            "rv20": round(rv20, 2),
            "vrp": vrp,
            "nextExpiry": expiry.isoformat(),
        },
        "activePosition": ledger.get("activePosition"),
        "closedTrades": ledger.get("closedTrades", []),
        "exitEvents": exit_events,
    }
    state_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


if __name__ == "__main__":
    print(json.dumps(evaluate_bull_put_spread(), indent=2))
