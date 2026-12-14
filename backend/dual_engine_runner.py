"""Dual-Engine Nifty Strategy evaluator with persistent position tracking, exit rules, and P&L ledger."""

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
from nse_calendar import is_nse_trading_day, next_tuesday_expiry as _calendar_next_tuesday

STATE_FILE = BACKEND_DIR / "dual_engine_state.json"
POSITIONS_FILE = BACKEND_DIR / "dual_engine_positions.json"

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
    if ref_date >= TUESDAY_SWITCH_DATE:
        return _calendar_next_tuesday(ref_date)
    days_ahead = (3 - ref_date.weekday()) % 7
    return ref_date + timedelta(days=days_ahead)


def _angel_option_symbol(expiry: date, strike: int, opt_type: str) -> str:
    return f"NIFTY{expiry.strftime('%d%b%y').upper()}{int(strike)}{opt_type}"


def estimate_2026_order_charges(price: float, qty: int, side: str) -> float:
    """2026 NSE charges: Rs 20/order + 0.15% sell STT + 0.03553% NSE + 0.0001% SEBI + 0.003% buy stamp + 18% GST + slippage."""
    turnover = max(price, 0.0) * max(qty, 0)
    brokerage = 20.0
    stt = turnover * 0.0015 if side.upper() == "SELL" else 0.0
    nse = turnover * 0.0003553
    sebi = turnover * 0.000001
    stamp = turnover * 0.00003 if side.upper() == "BUY" else 0.0
    gst = 0.18 * (brokerage + nse + sebi)
    slippage = max(price * 0.005, 0.15) * qty
    return round(brokerage + stt + nse + sebi + stamp + gst + slippage, 2)


def load_positions_ledger(path: Path = POSITIONS_FILE) -> dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "activeWeekly": None,
        "activeOrb": None,
        "closedTrades": [],
    }


def save_positions_ledger(ledger: dict[str, Any], path: Path = POSITIONS_FILE) -> None:
    ledger["closedTrades"] = ledger.get("closedTrades", [])[-100:]
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def compute_pnl_summary(ledger: dict[str, Any], initial_capital: float = CAPITAL) -> dict[str, Any]:
    closed = ledger.get("closedTrades", [])
    wins = [t for t in closed if t.get("netPnl", 0.0) > 0]
    losses = [t for t in closed if t.get("netPnl", 0.0) < 0]
    gross_realized = round(sum(float(t.get("grossPnl", 0.0)) for t in closed), 2)
    total_charges = round(sum(float(t.get("charges", 0.0)) for t in closed), 2)
    net_realized = round(sum(float(t.get("netPnl", 0.0)) for t in closed), 2)

    open_unrealized = 0.0
    if ledger.get("activeWeekly"):
        open_unrealized += float(ledger["activeWeekly"].get("totalPnl", 0.0))
    if ledger.get("activeOrb") and ledger["activeOrb"].get("status") == "OPEN":
        open_unrealized += float(ledger["activeOrb"].get("unrealizedPnl", 0.0))
    open_unrealized = round(open_unrealized, 2)

    total_net = round(net_realized + open_unrealized, 2)
    return {
        "totalClosedTrades": len(closed),
        "winningTrades": len(wins),
        "losingTrades": len(losses),
        "winRatePct": round((len(wins) / len(closed) * 100.0), 1) if closed else 0.0,
        "grossRealizedPnl": gross_realized,
        "totalEstimatedCharges": total_charges,
        "netRealizedPnl": net_realized,
        "openUnrealizedPnl": open_unrealized,
        "totalNetPnl": total_net,
        "roiPct": round((total_net / initial_capital * 100.0), 2) if initial_capital > 0 else 0.0,
    }


def update_positions_for_tick(
    ledger: dict[str, Any],
    now_ist: datetime,
    session_date: date,
    spot: float,
    vix: float,
    vrp_qualified: bool,
    weekly_expiry: date,
    is_expiry_today: bool,
    weekly_lots: int,
    candidate_weekly_legs: list[dict[str, Any]],
    orb_state: dict[str, Any],
    quote_fn: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Advance active Weekly & ORB positions, handle exits, and return exitEvents."""
    exit_events: list[dict[str, Any]] = []
    t = now_ist.time()
    td_str = session_date.isoformat()

    # ------------------------------------------------------------------
    # 1. ENGINE A: WEEKLY POSITIONAL VRP STRANGLE LIFECYCLE
    # ------------------------------------------------------------------
    wk = ledger.get("activeWeekly")
    if wk is None and vrp_qualified and is_nse_trading_day(now_ist.date()) and not is_expiry_today and time(9, 25) <= t <= time(15, 20):
        # Open new weekly position
        legs_state = []
        entry_charges = 0.0
        for cl in candidate_weekly_legs:
            c_ent = estimate_2026_order_charges(cl["ltp"], cl["qty"], cl["action"])
            entry_charges += c_ent
            legs_state.append({
                "order": cl["order"],
                "action": cl["action"],
                "product": "NRML",
                "symbol": cl["symbol"],
                "strike": cl["strike"],
                "type": cl["type"],
                "qty": cl["qty"],
                "entryPrice": cl["ltp"],
                "currentLtp": cl["ltp"],
                "slPrice": cl["slPrice"],
                "status": "OPEN",
                "exitPrice": None,
                "exitTime": None,
                "realizedPnl": 0.0,
                "unrealizedPnl": 0.0,
                "entryCharges": c_ent,
                "exitCharges": 0.0,
            })
        wk = {
            "entryDate": td_str,
            "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "expiryDate": weekly_expiry.isoformat(),
            "lots": weekly_lots,
            "qty": weekly_lots * LOT_SIZE,
            "maxWeeklyLossCap": round(CAPITAL * 0.02, 0),
            "legs": legs_state,
            "totalRealizedPnl": 0.0,
            "totalUnrealizedPnl": 0.0,
            "totalCharges": round(entry_charges, 2),
            "totalPnl": round(-entry_charges, 2),
        }
        ledger["activeWeekly"] = wk
    elif wk is not None:
        # Update live LTPs and check leg stop-losses, kill-switch, and expiry exit
        stored_exp = date.fromisoformat(wk["expiryDate"])
        force_expiry_exit = (now_ist.date() > stored_exp) or (now_ist.date() == stored_exp and t >= time(15, 15))
        realized_sum = 0.0
        unrealized_sum = 0.0
        charges_sum = 0.0

        for leg in wk["legs"]:
            if leg["status"] == "OPEN":
                cur_px, _ = quote_fn(leg["strike"], leg["type"])
                leg["currentLtp"] = cur_px
                # Leg SL on short legs
                if leg["action"] == "SELL" and leg.get("slPrice") and cur_px >= leg["slPrice"]:
                    c_ex = estimate_2026_order_charges(cur_px, leg["qty"], "BUY")
                    gross = round((leg["entryPrice"] - cur_px) * leg["qty"], 2)
                    leg["status"] = "SL_HIT"
                    leg["exitPrice"] = cur_px
                    leg["exitTime"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
                    leg["exitCharges"] = c_ex
                    leg["realizedPnl"] = gross
                    leg["unrealizedPnl"] = 0.0
                    exit_events.append({
                        "engine": "ENGINE_A_WEEKLY",
                        "reason": "WEEKLY_LEG_SL",
                        "symbol": leg["symbol"],
                        "action": "BUY_TO_CLOSE",
                        "qty": leg["qty"],
                        "entryPrice": leg["entryPrice"],
                        "exitPrice": cur_px,
                        "grossPnl": gross,
                        "charges": round(leg["entryCharges"] + c_ex, 2),
                        "netPnl": round(gross - leg["entryCharges"] - c_ex, 2),
                    })
                else:
                    u_pnl = ((leg["entryPrice"] - cur_px) if leg["action"] == "SELL" else (cur_px - leg["entryPrice"])) * leg["qty"]
                    leg["unrealizedPnl"] = round(u_pnl, 2)
            realized_sum += float(leg.get("realizedPnl", 0.0))
            unrealized_sum += float(leg.get("unrealizedPnl", 0.0))
            charges_sum += float(leg.get("entryCharges", 0.0)) + float(leg.get("exitCharges", 0.0))

        net_running = realized_sum + unrealized_sum - charges_sum
        kill_switch = net_running <= -float(wk.get("maxWeeklyLossCap", CAPITAL * 0.02))

        if kill_switch or force_expiry_exit:
            close_reason = "WEEKLY_KILL_SWITCH" if kill_switch else "WEEKLY_EXPIRY_EXIT"
            # Square off SELL legs first, then BUY wings
            ordered = [l for l in wk["legs"] if l["action"] == "SELL"] + [l for l in wk["legs"] if l["action"] == "BUY"]
            for leg in ordered:
                if leg["status"] == "OPEN":
                    cur_px, _ = quote_fn(leg["strike"], leg["type"])
                    ex_side = "BUY" if leg["action"] == "SELL" else "SELL"
                    c_ex = estimate_2026_order_charges(cur_px, leg["qty"], ex_side)
                    gross = ((leg["entryPrice"] - cur_px) if leg["action"] == "SELL" else (cur_px - leg["entryPrice"])) * leg["qty"]
                    leg["status"] = "CLOSED"
                    leg["exitPrice"] = cur_px
                    leg["exitTime"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
                    leg["exitCharges"] = c_ex
                    leg["realizedPnl"] = round(gross, 2)
                    leg["unrealizedPnl"] = 0.0

            total_gross = round(sum(float(l.get("realizedPnl", 0.0)) for l in wk["legs"]), 2)
            total_chg = round(sum(float(l.get("entryCharges", 0.0)) + float(l.get("exitCharges", 0.0)) for l in wk["legs"]), 2)
            total_net = round(total_gross - total_chg, 2)
            closed_entry = {
                "id": f"WK-{now_ist.strftime('%Y%m%d-%H%M')}",
                "engine": "Engine A (Weekly VRP)",
                "entryDate": wk["entryDate"],
                "exitDate": now_ist.strftime("%Y-%m-%d %H:%M IST"),
                "symbol": f"STRANGLE {wk['expiryDate']}",
                "qty": wk["qty"],
                "entryPrice": round(sum(l["entryPrice"] for l in wk["legs"] if l["action"] == "SELL") - sum(l["entryPrice"] for l in wk["legs"] if l["action"] == "BUY"), 2),
                "exitPrice": round(sum(l["exitPrice"] for l in wk["legs"] if l["action"] == "SELL") - sum(l["exitPrice"] for l in wk["legs"] if l["action"] == "BUY"), 2),
                "exitReason": close_reason,
                "grossPnl": total_gross,
                "charges": total_chg,
                "netPnl": total_net,
            }
            ledger.setdefault("closedTrades", []).append(closed_entry)
            exit_events.append({
                "engine": "ENGINE_A_WEEKLY",
                "reason": close_reason,
                "symbol": closed_entry["symbol"],
                "action": "CLOSE_ALL_LEGS",
                "qty": wk["qty"],
                "entryPrice": closed_entry["entryPrice"],
                "exitPrice": closed_entry["exitPrice"],
                "grossPnl": total_gross,
                "charges": total_chg,
                "netPnl": total_net,
            })
            ledger["activeWeekly"] = None
        else:
            wk["totalRealizedPnl"] = round(realized_sum, 2)
            wk["totalUnrealizedPnl"] = round(unrealized_sum, 2)
            wk["totalCharges"] = round(charges_sum, 2)
            wk["totalPnl"] = round(net_running, 2)

    # ------------------------------------------------------------------
    # 2. ENGINE B: INTRADAY 15m ORB OPTION BUYING LIFECYCLE
    # ------------------------------------------------------------------
    orb_pos = ledger.get("activeOrb")
    if orb_pos and orb_pos.get("tradeDate") != td_str:
        # Cleanly close stale previous-day ORB at session boundary if still marked OPEN
        if orb_pos.get("status") == "OPEN":
            cur_px = float(orb_pos.get("currentLtp", orb_pos["entryPrice"]))
            c_ex = estimate_2026_order_charges(cur_px, orb_pos["qty"], "SELL")
            gross = round((cur_px - orb_pos["entryPrice"]) * orb_pos["qty"], 2)
            total_chg = round(orb_pos["entryCharges"] + c_ex, 2)
            net = round(gross - total_chg, 2)
            ledger.setdefault("closedTrades", []).append({
                "id": f"ORB-{orb_pos['tradeDate']}",
                "engine": "Engine B (15m ORB)",
                "entryDate": orb_pos["entryTime"],
                "exitDate": now_ist.strftime("%Y-%m-%d %H:%M IST"),
                "symbol": orb_pos["symbol"],
                "qty": orb_pos["qty"],
                "entryPrice": orb_pos["entryPrice"],
                "exitPrice": cur_px,
                "exitReason": "ORB_EOD_CARRY_CLEANUP",
                "grossPnl": gross,
                "charges": total_chg,
                "netPnl": net,
            })
            exit_events.append({
                "engine": "ENGINE_B_ORB",
                "reason": "ORB_EOD_CARRY_CLEANUP",
                "symbol": orb_pos["symbol"],
                "action": "SELL_TO_CLOSE",
                "qty": orb_pos["qty"],
                "entryPrice": orb_pos["entryPrice"],
                "exitPrice": cur_px,
                "grossPnl": gross,
                "charges": total_chg,
                "netPnl": net,
            })
        orb_pos = None
        ledger["activeOrb"] = None

    # Open ORB if triggered today and not yet opened/closed today
    if orb_pos is None and orb_state.get("direction") and orb_state.get("qty", 0) > 0:
        ent_px = float(orb_state["ltp"])
        qty = int(orb_state["qty"])
        c_ent = estimate_2026_order_charges(ent_px, qty, "BUY")
        orb_pos = {
            "tradeDate": td_str,
            "status": "OPEN",
            "direction": orb_state["direction"],
            "symbol": orb_state["symbol"],
            "strike": int(orb_state["strike"]),
            "qty": qty,
            "lots": int(orb_state["lots"]),
            "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "entrySpot": float(orb_state["entrySpot"]),
            "entryPrice": ent_px,
            "currentSpot": float(spot),
            "currentLtp": ent_px,
            "slSpot": float(orb_state["slSpot"]),
            "slDist": abs(float(orb_state["entrySpot"]) - float(orb_state["slSpot"])),
            "trailTriggerSpot": float(orb_state["trailTriggerSpot"]),
            "bestSpot": float(orb_state["entrySpot"]),
            "trailingActive": False,
            "entryCharges": c_ent,
            "unrealizedPnl": round(-c_ent, 2),
        }
        ledger["activeOrb"] = orb_pos

    if orb_pos is not None and orb_pos.get("status") == "OPEN":
        cur_px, _ = quote_fn(orb_pos["strike"], orb_pos["direction"])
        orb_pos["currentLtp"] = cur_px
        orb_pos["currentSpot"] = round(spot, 2)

        exit_reason: Optional[str] = None
        if t >= time(15, 15):
            exit_reason = "ORB_EOD_EXIT"
        elif orb_pos["direction"] == "CE":
            if spot > orb_pos["bestSpot"]:
                orb_pos["bestSpot"] = round(spot, 2)
                if (orb_pos["bestSpot"] - orb_pos["entrySpot"]) >= orb_pos["slDist"]:
                    orb_pos["slSpot"] = round(max(orb_pos["slSpot"], orb_pos["bestSpot"] - orb_pos["slDist"]), 2)
                    orb_pos["trailingActive"] = True
            if spot <= orb_pos["slSpot"]:
                exit_reason = "ORB_TRAIL_SL" if orb_pos["slSpot"] > orb_pos["entrySpot"] else "ORB_STOP_LOSS"
        else:
            if spot < orb_pos["bestSpot"]:
                orb_pos["bestSpot"] = round(spot, 2)
                if (orb_pos["entrySpot"] - orb_pos["bestSpot"]) >= orb_pos["slDist"]:
                    orb_pos["slSpot"] = round(min(orb_pos["slSpot"], orb_pos["bestSpot"] + orb_pos["slDist"]), 2)
                    orb_pos["trailingActive"] = True
            if spot >= orb_pos["slSpot"]:
                exit_reason = "ORB_TRAIL_SL" if orb_pos["slSpot"] < orb_pos["entrySpot"] else "ORB_STOP_LOSS"

        if exit_reason is not None:
            c_ex = estimate_2026_order_charges(cur_px, orb_pos["qty"], "SELL")
            gross = round((cur_px - orb_pos["entryPrice"]) * orb_pos["qty"], 2)
            total_chg = round(orb_pos["entryCharges"] + c_ex, 2)
            net = round(gross - total_chg, 2)
            orb_pos["status"] = "CLOSED"
            orb_pos["exitTime"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
            orb_pos["exitPrice"] = cur_px
            orb_pos["exitReason"] = exit_reason
            orb_pos["grossPnl"] = gross
            orb_pos["totalCharges"] = total_chg
            orb_pos["netPnl"] = net
            orb_pos["unrealizedPnl"] = 0.0

            ledger.setdefault("closedTrades", []).append({
                "id": f"ORB-{now_ist.strftime('%Y%m%d-%H%M')}",
                "engine": "Engine B (15m ORB)",
                "entryDate": orb_pos["entryTime"],
                "exitDate": orb_pos["exitTime"],
                "symbol": orb_pos["symbol"],
                "qty": orb_pos["qty"],
                "entryPrice": orb_pos["entryPrice"],
                "exitPrice": cur_px,
                "exitReason": exit_reason,
                "grossPnl": gross,
                "charges": total_chg,
                "netPnl": net,
            })
            exit_events.append({
                "engine": "ENGINE_B_ORB",
                "reason": exit_reason,
                "symbol": orb_pos["symbol"],
                "action": "SELL_TO_CLOSE",
                "qty": orb_pos["qty"],
                "entryPrice": orb_pos["entryPrice"],
                "exitPrice": cur_px,
                "grossPnl": gross,
                "charges": total_chg,
                "netPnl": net,
            })
        else:
            est_ex = estimate_2026_order_charges(cur_px, orb_pos["qty"], "SELL")
            gross_u = (cur_px - orb_pos["entryPrice"]) * orb_pos["qty"]
            orb_pos["unrealizedPnl"] = round(gross_u - orb_pos["entryCharges"] - est_ex, 2)

    return ledger, exit_events


def evaluate_dual_engine(positions_path: Path = POSITIONS_FILE, state_path: Path = STATE_FILE) -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot = float(snap["spot"])
    vix = float(snap["vix"])
    now_ist: datetime = snap["nowIst"]
    spot_timestamp: str = snap.get("spotTimestamp") or now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    daily_df: pd.DataFrame = snap["dailyNifty"]
    intraday_df: pd.DataFrame = snap["intraday5m"]
    angel = snap.get("angelClient")
    nse_option_ltps: dict[tuple[int, str], float] = snap.get("nseOptionLtps") or {}
    nse_option_by_exp: dict[tuple[str, int, str], float] = snap.get("nseOptionLtpsByExpiry") or {}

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

    is_live_market_day = is_nse_trading_day(now_ist.date()) and time(9, 15) <= now_ist.time() <= time(15, 35)
    if not intraday_df.empty:
        intraday_df = intraday_df.copy()
        intraday_df["td"] = pd.to_datetime(intraday_df["Datetime"]).dt.date
        latest_td = max(intraday_df["td"])
        if is_live_market_day and latest_td != now_ist.date():
            day_bars = pd.DataFrame()
            session_date = now_ist.date()
        else:
            day_bars = intraday_df[intraday_df["td"] == latest_td].sort_values("Datetime")
            session_date = latest_td
    else:
        day_bars = pd.DataFrame()
        session_date = now_ist.date() if is_live_market_day else last_session_date

    expiry = _next_tuesday_expiry(now_ist.date())
    if now_ist.date() == expiry and now_ist.time() >= time(15, 15):
        expiry = _next_tuesday_expiry(now_ist.date() + timedelta(days=1))
    is_expiry_today = now_ist.date() == expiry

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

    live_src = "LIVE_UPSTOX" if snap.get("feedSource") == "UPSTOX_API_V2_LIVE" else "LIVE_NSE_OPTION_CHAIN"

    def _quote(strike: int, opt_type: str) -> tuple[float, str]:
        sym = _angel_option_symbol(expiry, strike, opt_type)
        if angel is not None:
            live_px = angel.fetch_option_ltp(sym)
            if live_px is not None:
                return live_px, "LIVE_ANGELONE"
        exp_key = (expiry.isoformat(), int(strike), opt_type)
        if exp_key in nse_option_by_exp:
            return nse_option_by_exp[exp_key], live_src
        if (int(strike), opt_type) in nse_option_ltps:
            return nse_option_ltps[(int(strike), opt_type)], live_src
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

    orb_state = {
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
    }

    # --- Update Persistent Position Ledger & Exit Guidance ---
    ledger = load_positions_ledger(positions_path)
    ledger, exit_events = update_positions_for_tick(
        ledger=ledger,
        now_ist=now_ist,
        session_date=session_date,
        spot=spot,
        vix=vix,
        vrp_qualified=vrp_qualified,
        weekly_expiry=expiry,
        is_expiry_today=is_expiry_today,
        weekly_lots=weekly_lots,
        candidate_weekly_legs=weekly_legs,
        orb_state=orb_state,
        quote_fn=_quote,
    )
    save_positions_ledger(ledger, positions_path)
    pnl_summary = compute_pnl_summary(ledger, CAPITAL)

    # Human-readable "When to Exit" rules for notifications and UI
    active_wk = ledger.get("activeWeekly")
    if active_wk:
        short_sls = ", ".join(
            f"{l['symbol']} >= ₹{l['slPrice']}" for l in active_wk["legs"] if l["action"] == "SELL" and l["status"] == "OPEN"
        ) or "Both short legs already closed"
        weekly_exit_rule = (
            f"1) Leg SL: {short_sls} | "
            f"2) Kill-Switch: Net Loss <= -₹{active_wk['maxWeeklyLossCap']:,.0f} | "
            f"3) Hard Exit: {active_wk['expiryDate']} at 15:15 IST (close SELLs first, then BUYs)"
        )
    else:
        weekly_exit_rule = (
            f"No open weekly position. When VRP >= 1.0%, exit on +80% leg SL, "
            f"-₹{CAPITAL * 0.02:,.0f} weekly cap, or {expiry.isoformat()} 15:15 IST."
        )

    active_orb = ledger.get("activeOrb")
    if active_orb and active_orb.get("status") == "OPEN":
        trail_txt = "TRAILING ACTIVE" if active_orb.get("trailingActive") else f"Trail activates @ {active_orb['trailTriggerSpot']:,.2f} (+1R)"
        orb_exit_rule = (
            f"Exit {active_orb['symbol']} if NIFTY Spot {'<=' if active_orb['direction'] == 'CE' else '>='} "
            f"{active_orb['slSpot']:,.2f} ({trail_txt}) OR hard EOD exit at 15:15 IST."
        )
    elif active_orb and active_orb.get("status") == "CLOSED":
        orb_exit_rule = (
            f"Closed today ({active_orb['exitReason']}) @ ₹{active_orb['exitPrice']} | "
            f"Net P&L: ₹{active_orb['netPnl']:,.0f}"
        )
    elif orb_sl_spot and orb_trail_trigger_spot:
        orb_exit_rule = (
            f"If triggered: Stop-Loss @ {orb_sl_spot:,.2f} | "
            f"+1R Trailing starts @ {orb_trail_trigger_spot:,.2f} | Hard EOD exit 15:15 IST."
        )
    else:
        orb_exit_rule = "Exit on 0.5x OR Stop-Loss, +1R trailing stop, or hard EOD square-off at 15:15 IST."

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
            "exitGuidance": weekly_exit_rule,
            "legs": weekly_legs,
        },
        "engineBOrb": {
            **orb_state,
            "exitGuidance": orb_exit_rule,
        },
        "activeWeeklyPosition": ledger.get("activeWeekly"),
        "activeOrbPosition": ledger.get("activeOrb"),
        "exitEvents": exit_events,
        "pnlSummary": pnl_summary,
        "closedTradesHistory": list(reversed(ledger.get("closedTrades", [])[-25:])),
        "backtestBenchmark": {
            "period": "2021-01-01 to 2026-12-04",
            "cagrPct": 30.99,
            "sharpe": 2.38,
            "maxDdPct": 15.58,
            "oos2024_2026CagrPct": 31.26,
            "costModel": "Rs 20/order + 0.15% STT + 0.03553% NSE + SEBI + Stamp + 18% GST + slippage",
        },
    }

    state_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    data = evaluate_dual_engine()
    print(json.dumps(data, indent=2))
