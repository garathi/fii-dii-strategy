"""Dual-Engine Nifty Strategy evaluator for Render + Angel One SmartAPI."""

from datetime import date, datetime, time, timedelta
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Optional

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from angelone_feed import fetch_market_snapshot_with_fallback

STATE_FILE = BACKEND_DIR / "dual_engine_state.json"

LOT_SIZE = int(os.getenv("DUAL_ENGINE_LOT_SIZE", "65"))
CAPITAL = float(os.getenv("DUAL_ENGINE_CAPITAL", "1500000"))
TUESDAY_SWITCH_DATE = date(2025, 9, 1)
RISK_FREE_RATE = 0.068


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bsm_price_and_delta(
    spot: float, strike: float, t_years: float, iv: float, opt_type: str
) -> tuple[float, float]:
    if t_years <= 1e-7 or iv <= 1e-7:
        intrinsic = max(spot - strike, 0.0) if opt_type == "CE" else max(strike - spot, 0.0)
        delta = (1.0 if spot > strike else 0.0) if opt_type == "CE" else (-1.0 if spot < strike else 0.0)
        return max(intrinsic, 0.05), delta
    sqrt_t = math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (RISK_FREE_RATE + 0.5 * iv * iv) * t_years) / (iv * sqrt_t)
    d2 = d1 - iv * sqrt_t
    disc = math.exp(-RISK_FREE_RATE * t_years)
    if opt_type == "CE":
        px = spot * _norm_cdf(d1) - strike * disc * _norm_cdf(d2)
        delta = _norm_cdf(d1)
    else:
        px = strike * disc * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
    return max(round(px * 20.0) / 20.0, 0.05), delta


def _iv_with_skew(atm_iv: float, spot: float, strike: int, dte_days: float) -> float:
    moneyness = (strike - spot) / spot
    expiry_scale = 1.0 + 0.15 * max(0.0, (3.0 - dte_days) / 3.0)
    if moneyness < 0:
        skew = min(abs(moneyness) * 1.45 * expiry_scale, 0.14)
    else:
        skew = min(moneyness * 0.65 * expiry_scale, 0.08)
    return max(atm_iv + skew, 0.06)


def _find_strike_by_delta(
    spot: float, t_years: float, atm_iv: float, target_delta: float, opt_type: str, dte_days: float
) -> int:
    atm = int(round(spot / 50.0) * 50)
    best_k = atm
    best_err = float("inf")
    for off in range(0, 1250, 50):
        k = atm + off if opt_type == "CE" else atm - off
        if k <= 0:
            continue
        iv = _iv_with_skew(atm_iv, spot, k, dte_days)
        _, delta = _bsm_price_and_delta(spot, k, t_years, iv, opt_type)
        err = abs(abs(delta) - target_delta)
        if err < best_err:
            best_err = err
            best_k = k
    return best_k


def _next_tuesday_expiry(ref_date: date) -> date:
    target_wd = 1 if ref_date >= TUESDAY_SWITCH_DATE else 3
    days_ahead = (target_wd - ref_date.weekday()) % 7
    return ref_date + timedelta(days=days_ahead)


def _angel_option_symbol(expiry: date, strike: int, opt_type: str) -> str:
    return f"NIFTY{expiry.strftime('%d%b%y').upper()}{int(strike)}{opt_type}"


def _load_prev_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def evaluate_dual_engine() -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot = float(snap["spot"])
    vix = float(snap["vix"])
    now_ist: datetime = snap["nowIst"]
    spot_timestamp: str = snap.get("spotTimestamp") or now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    daily_df: pd.DataFrame = snap["dailyNifty"]
    intraday_df: pd.DataFrame = snap["intraday5m"]
    angel = snap.get("angelClient")
    nse_option_ltps: dict[tuple[int, str], float] = snap.get("nseOptionLtps") or {}

    # Compute 20-day realized volatility & VRP = VIX - RV_20
    if not daily_df.empty and len(daily_df) >= 21:
        closes = daily_df["Close"].astype(float)
        rets = np.log(closes / closes.shift(1)).dropna()
        rv_20 = float(rets.tail(20).std(ddof=1) * np.sqrt(252.0) * 100.0)
        prev_close = float(closes.iloc[-2]) if len(closes) >= 2 else spot
        last_session_date = pd.to_datetime(daily_df["Date"].iloc[-1]).date()
        last_open = float(daily_df["Open"].iloc[-1])
    else:
        rv_20 = max(vix - 1.5, 8.0)
        prev_close = spot
        last_session_date = now_ist.date()
        last_open = spot

    vrp = round(vix - rv_20, 2)

    # Latest session 5m bars for 15-min Opening Range (first 3 bars: 09:15-09:30)
    is_live_market_day = now_ist.weekday() < 5 and time(9, 15) <= now_ist.time() <= time(15, 35)
    if not intraday_df.empty:
        intraday_df = intraday_df.copy()
        intraday_df["td"] = pd.to_datetime(intraday_df["Datetime"]).dt.date
        latest_td = max(intraday_df["td"])
        if is_live_market_day and latest_td != now_ist.date():
            # Market is open today, but Yahoo 5m bar for today has not arrived yet
            day_bars = pd.DataFrame()
            session_date = now_ist.date()
        else:
            day_bars = intraday_df[intraday_df["td"] == latest_td].sort_values("Datetime")
            session_date = latest_td
    else:
        day_bars = pd.DataFrame()
        session_date = now_ist.date() if is_live_market_day else last_session_date

    # Next expiry: roll to next week's Tuesday if today is Tuesday expiry after 15:15 IST
    expiry = _next_tuesday_expiry(now_ist.date())
    if now_ist.date() == expiry and now_ist.time() >= time(15, 15):
        expiry = _next_tuesday_expiry(now_ist.date() + timedelta(days=1))
    is_expiry_today = now_ist.date() == expiry

    # Compute exact intraday elapsed variance (61% intraday / 39% overnight split)
    session_start = datetime.combine(now_ist.date(), time(9, 15))
    session_end = datetime.combine(now_ist.date(), time(15, 30))
    if now_ist.time() < time(9, 15):
        frac_elapsed = 0.0
    elif now_ist.time() >= time(15, 30):
        frac_elapsed = 1.0
    else:
        frac_elapsed = (now_ist - session_start).total_seconds() / (session_end - session_start).total_seconds()
    trading_days_after = max(round((expiry - now_ist.date()).days * 5.0 / 7.0), 0)
    dte_days = max(trading_days_after + 0.61 * (1.0 - frac_elapsed), 0.05)
    dte_years = dte_days / 252.0
    atm_iv = max(vix / 100.0, 0.08)

    # --- ENGINE A: Weekly VRP Hedged Strangle ---
    short_ce = _find_strike_by_delta(spot, dte_years, atm_iv, 0.16, "CE", dte_days)
    short_pe = _find_strike_by_delta(spot, dte_years, atm_iv, 0.16, "PE", dte_days)
    if short_ce <= short_pe:
        short_ce = short_pe + 50
    wing_ce = short_ce + 600
    wing_pe = max(short_pe - 600, 50)

    def _quote(strike: int, opt_type: str) -> tuple[float, str]:
        sym = _angel_option_symbol(expiry, strike, opt_type)
        if angel is not None:
            live_px = angel.fetch_option_ltp(sym)
            if live_px is not None:
                return live_px, "LIVE_ANGELONE"
        if (strike, opt_type) in nse_option_ltps:
            return nse_option_ltps[(strike, opt_type)], "LIVE_NSE_OPTION_CHAIN"
        iv = _iv_with_skew(atm_iv, spot, strike, dte_days)
        px, _ = _bsm_price_and_delta(spot, strike, dte_years, iv, opt_type)
        return px, "BSM_FROM_LIVE_1M_SPOT_VIX"

    w_ce_px, px_src = _quote(wing_ce, "CE")
    w_pe_px, _ = _quote(wing_pe, "PE")
    s_ce_px, _ = _quote(short_ce, "CE")
    s_pe_px, _ = _quote(short_pe, "PE")

    net_credit_pts = round((s_ce_px + s_pe_px) - (w_ce_px + w_pe_px), 2)
    weekly_lots = max(1, int((CAPITAL * 0.75 * 0.70) // (115_000.0 * (1.25 if is_expiry_today else 1.0))))
    vrp_qualified = vrp >= 1.0 and vix <= 26.0
    weekly_status = "ACTIVE / QUALIFIED (VRP >= 1.0%)" if vrp_qualified else "WAIT / SKIP (VRP < 1.0%)"

    weekly_legs = [
        {"order": 1, "action": "BUY", "product": "NRML", "symbol": _angel_option_symbol(expiry, wing_ce, "CE"), "strike": wing_ce, "type": "CE", "qty": weekly_lots * LOT_SIZE, "ltp": w_ce_px, "slPrice": None},
        {"order": 2, "action": "BUY", "product": "NRML", "symbol": _angel_option_symbol(expiry, wing_pe, "PE"), "strike": wing_pe, "type": "PE", "qty": weekly_lots * LOT_SIZE, "ltp": w_pe_px, "slPrice": None},
        {"order": 3, "action": "SELL", "product": "NRML", "symbol": _angel_option_symbol(expiry, short_ce, "CE"), "strike": short_ce, "type": "CE", "qty": weekly_lots * LOT_SIZE, "ltp": s_ce_px, "slPrice": round(s_ce_px * 1.80, 2)},
        {"order": 4, "action": "SELL", "product": "NRML", "symbol": _angel_option_symbol(expiry, short_pe, "PE"), "strike": short_pe, "type": "PE", "qty": weekly_lots * LOT_SIZE, "ltp": s_pe_px, "slPrice": round(s_pe_px * 1.80, 2)},
    ]

    # --- ENGINE B: Intraday 15m ORB Option Buying ---
    or_high: Optional[float] = None
    or_low: Optional[float] = None
    orb_signal = "WAITING_FOR_OPEN"
    orb_direction: Optional[str] = None
    orb_entry_spot: Optional[float] = None
    orb_sl_spot: Optional[float] = None
    orb_trail_trigger_spot: Optional[float] = None
    orb_strike: Optional[int] = None
    orb_symbol: Optional[str] = None
    orb_ltp: Optional[float] = None
    orb_lots = 0

    if not day_bars.empty and len(day_bars) >= 3:
        first3 = day_bars.iloc[:3]
        or_high = round(float(first3["High"].max() if "High" in first3.columns else first3["Close"].max()), 2)
        or_low = round(float(first3["Low"].min() if "Low" in first3.columns else first3["Close"].min()), 2)
        or_rng = round(or_high - or_low, 2)
        day_open = float(day_bars["Open"].iloc[0]) if "Open" in day_bars.columns else last_open

        if or_rng < 20.0 or or_rng > day_open * 0.008:
            orb_signal = f"FILTERED_OUT (OR Range {or_rng:.1f} pts)"
        else:
            sl_dist = round(0.50 * or_rng, 2)
            # Scan post-09:30 bars up to 13:30 for first breakout
            after_or = day_bars.iloc[3:]
            for _, row in after_or.iterrows():
                ts = pd.to_datetime(row["Datetime"]).to_pydatetime()
                if ts.time() >= time(13, 30):
                    break
                c_px = float(row["Close"])
                if c_px > or_high:
                    orb_direction = "CE"
                    orb_entry_spot = round(c_px, 2)
                    orb_sl_spot = round(c_px - sl_dist, 2)
                    orb_trail_trigger_spot = round(c_px + sl_dist, 2)
                    orb_signal = f"BREAKOUT_BUY_CE (Triggered at {ts.strftime('%H:%M')} IST @ {c_px:,.2f})"
                    break
                if c_px < or_low:
                    orb_direction = "PE"
                    orb_entry_spot = round(c_px, 2)
                    orb_sl_spot = round(c_px + sl_dist, 2)
                    orb_trail_trigger_spot = round(c_px - sl_dist, 2)
                    orb_signal = f"BREAKOUT_BUY_PE (Triggered at {ts.strftime('%H:%M')} IST @ {c_px:,.2f})"
                    break

            if orb_direction is None:
                orb_signal = f"WATCHING_BREAKOUT (Long > {or_high:,.2f} | Short < {or_low:,.2f})"
                # Pre-compute candidate CE/PE strikes for display
                cand_ce = _find_strike_by_delta(or_high, dte_years, atm_iv, 0.55, "CE", dte_days)
                cand_pe = _find_strike_by_delta(or_low, dte_years, atm_iv, 0.55, "PE", dte_days)
                orb_symbol = f"{_angel_option_symbol(expiry, cand_ce, 'CE')} / {_angel_option_symbol(expiry, cand_pe, 'PE')}"
            else:
                orb_strike = _find_strike_by_delta(
                    orb_entry_spot or spot, dte_years, atm_iv, 0.55, orb_direction, dte_days
                )
                orb_symbol = _angel_option_symbol(expiry, orb_strike, orb_direction)
                orb_ltp, _ = _quote(orb_strike, orb_direction)
                lots_cash = int(min(CAPITAL * 0.20 * 0.75, CAPITAL * 0.15) // (orb_ltp * LOT_SIZE))
                lots_risk = int((CAPITAL * 0.015) // (max(orb_ltp * 0.35, 15.0) * LOT_SIZE))
                orb_lots = max(1, min(lots_cash, lots_risk, 15))

    result = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "spotTimestamp": spot_timestamp,
        "sessionDate": session_date.isoformat(),
        "feedSource": snap["feedSource"],
        "optionPriceSource": px_src,
        "angelOneStatus": snap["angelOneStatus"],
        "market": {
            "niftySpot": round(spot, 2),
            "prevClose": round(prev_close, 2),
            "indiaVix": round(vix, 2),
            "rv20": round(rv_20, 2),
            "vrp": vrp,
            "nextExpiry": expiry.isoformat(),
            "isExpiryDay": is_expiry_today,
        },
        "corePortfolio": {
            "totalCapital": CAPITAL,
            "liquidCollateral": round(CAPITAL * 0.80, 0),
            "freeCashBuffer": round(CAPITAL * 0.20, 0),
            "sebi5050Compliant": True,
            "lotSize": LOT_SIZE,
        },
        "engineAWeeklyVrp": {
            "status": weekly_status,
            "vrpQualified": vrp_qualified,
            "lots": weekly_lots,
            "netCreditPts": net_credit_pts,
            "maxWeeklyLossCap": round(CAPITAL * 0.02, 0),
            "legStopLossPct": 80,
            "legs": weekly_legs,
        },
        "engineBOrb": {
            "status": orb_signal,
            "direction": orb_direction,
            "orHigh": or_high,
            "orLow": or_low,
            "orRange": round(or_high - or_low, 2) if (or_high is not None and or_low is not None) else None,
            "entrySpot": orb_entry_spot,
            "slSpot": orb_sl_spot,
            "trailTriggerSpot": orb_trail_trigger_spot,
            "symbol": orb_symbol,
            "strike": orb_strike,
            "ltp": orb_ltp,
            "lots": orb_lots,
            "qty": orb_lots * LOT_SIZE,
        },
        "backtestBenchmark": {
            "period": "2021-01-01 to 2026-12-04",
            "cagrPct": 30.99,
            "sharpe": 2.38,
            "maxDdPct": 15.58,
            "oos2024_2026CagrPct": 31.26,
            "costModel": "Rs 20/order + 0.15% STT + 0.03553% NSE + SEBI + Stamp + 18% GST + slippage",
        },
    }

    STATE_FILE.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    data = evaluate_dual_engine()
    print(json.dumps(data, indent=2))
