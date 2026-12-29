"""Dual-Engine Nifty Strategy evaluator with persistent position tracking, exit rules, and P&L ledger."""

import argparse
from datetime import date, datetime, time, timedelta
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Optional
import zoneinfo

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from angelone_feed import (
    AngelOneFeedClient,
    fetch_market_snapshot_with_fallback,
    has_filled_entry_today,
)
from engine_b_store import DEFAULT_DB_PATH, EngineBStore, compute_amount_based_lots
from nse_calendar import is_nse_trading_day, next_tuesday_expiry as _calendar_next_tuesday

STATE_FILE = BACKEND_DIR / "dual_engine_state.json"
POSITIONS_FILE = BACKEND_DIR / "dual_engine_positions.json"
DAILY_CACHE_FILE = BACKEND_DIR / "dual_engine_daily_cache.json"
IST = zoneinfo.ZoneInfo("Asia/Kolkata")

LOT_SIZE = int(os.getenv("DUAL_ENGINE_LOT_SIZE", "65"))
CAPITAL = float(os.getenv("DUAL_ENGINE_CAPITAL", "20000"))
TUESDAY_SWITCH_DATE = date(2025, 9, 1)
RISK_FREE_RATE = 0.068

ENABLE_ENGINE_A = os.getenv("DUAL_ENGINE_ENABLE_A", "false").strip().lower() in ("1", "true", "yes")
ENGINE_B_EXECUTION_MODE = os.getenv("ENGINE_B_EXECUTION_MODE", "PAPER").strip().upper()
ENGINE_B_MAX_CAPITAL = float(os.getenv("ENGINE_B_MAX_CAPITAL", "18000"))
ENGINE_B_SAFETY_BUFFER = float(os.getenv("ENGINE_B_SAFETY_BUFFER", "2000"))
ENGINE_B_MIN_OPTION_LTP = float(os.getenv("ENGINE_B_MIN_OPTION_LTP", "15"))
ENGINE_B_MAX_LOTS_GUARD = int(os.getenv("ENGINE_B_MAX_LOTS_GUARD", "10"))
ENGINE_B_ORDER_TAG = os.getenv("ENGINE_B_ORDER_TAG", "DE_ORB_B").strip() or "DE_ORB_B"
ENGINE_B_POLL_SECONDS = int(os.getenv("ENGINE_B_POLL_SECONDS", "5"))


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def _load_daily_cache(today_iso: str) -> Optional[dict[str, Any]]:
    if not DAILY_CACHE_FILE.exists():
        return None
    try:
        cached = json.loads(DAILY_CACHE_FILE.read_text(encoding="utf-8"))
        if cached.get("cacheDate") == today_iso:
            return cached
    except Exception:
        pass
    return None


def _save_daily_cache(today_iso: str, rv_20: float, prev_close: float, last_session_date: str, last_open: float) -> None:
    try:
        _atomic_write_json(
            DAILY_CACHE_FILE,
            {
                "cacheDate": today_iso,
                "rv20": rv_20,
                "prevClose": prev_close,
                "lastSessionDate": last_session_date,
                "lastOpen": last_open,
            },
        )
    except Exception:
        pass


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
    _atomic_write_json(path, ledger)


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


def _get_live_broker_client(existing_client: Optional[Any], execution_mode: str) -> Optional[Any]:
    if execution_mode != "LIVE":
        return None
    if existing_client is not None and getattr(existing_client, "connected", False):
        return existing_client
    client = AngelOneFeedClient()
    if client.connect():
        return client
    return None


def _finalize_orb_close(
    ledger: dict[str, Any],
    orb_pos: dict[str, Any],
    now_ist: datetime,
    td_str: str,
    exit_price: float,
    exit_reason: str,
    close_source: str,
    store: Optional[EngineBStore],
    execution_mode: str,
    exit_order_id: Optional[str] = None,
    order_tag: str = ENGINE_B_ORDER_TAG,
    lock_for_day: bool = True,
) -> dict[str, Any]:
    """Close tracked Engine B ORB position, persist trade + daily lock, and return exit event."""
    c_ex = estimate_2026_order_charges(exit_price, orb_pos["qty"], "SELL")
    gross = round((exit_price - orb_pos["entryPrice"]) * orb_pos["qty"], 2)
    total_chg = round(float(orb_pos.get("entryCharges", 0.0)) + c_ex, 2)
    net = round(gross - total_chg, 2)
    now_str = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")

    orb_pos["status"] = "CLOSED"
    orb_pos["exitTime"] = now_str
    orb_pos["exitPrice"] = exit_price
    orb_pos["exitReason"] = exit_reason
    orb_pos["closeSource"] = close_source
    orb_pos["exitOrderId"] = exit_order_id
    orb_pos["lockedForDay"] = lock_for_day
    orb_pos["grossPnl"] = gross
    orb_pos["totalCharges"] = total_chg
    orb_pos["netPnl"] = net
    orb_pos["unrealizedPnl"] = 0.0

    ledger.setdefault("closedTrades", []).append({
        "id": f"ORB-{now_ist.strftime('%Y%m%d-%H%M%S')}",
        "engine": "Engine B (15m ORB)",
        "entryDate": orb_pos["entryTime"],
        "exitDate": now_ist.strftime("%Y-%m-%d %H:%M IST"),
        "symbol": orb_pos["symbol"],
        "qty": orb_pos["qty"],
        "entryPrice": orb_pos["entryPrice"],
        "exitPrice": exit_price,
        "exitReason": exit_reason,
        "closeSource": close_source,
        "grossPnl": gross,
        "charges": total_chg,
        "netPnl": net,
    })

    if store is not None:
        store.set_daily_lock(
            trade_date=td_str,
            status="CLOSED_HUMAN" if close_source in ("DASHBOARD", "BROKER_MANUAL", "API") else "CLOSED_AUTO",
            locked_for_day=lock_for_day,
            close_source=close_source,
            reason=exit_reason,
            symbol=orb_pos["symbol"],
            qty=int(orb_pos["qty"]),
            entry_order_id=orb_pos.get("entryOrderId"),
            exit_order_id=exit_order_id,
            closed_at=now_str,
            updated_at=now_str,
        )
        store.record_event(
            trade_date=td_str,
            event_type=exit_reason,
            mode=execution_mode,
            symbol=orb_pos["symbol"],
            action="SELL_TO_CLOSE" if close_source != "BROKER_MANUAL" else "RECONCILE_FLAT",
            qty=int(orb_pos["qty"]),
            price=exit_price,
            order_id=exit_order_id,
            order_tag=order_tag,
            details=f"close_source={close_source} net_pnl={net}",
            ts=now_str,
        )

    return {
        "engine": "ENGINE_B_ORB",
        "reason": exit_reason,
        "closeSource": close_source,
        "symbol": orb_pos["symbol"],
        "action": "SELL_TO_CLOSE" if close_source != "BROKER_MANUAL" else "NO_ORDER_ALREADY_FLAT",
        "qty": orb_pos["qty"],
        "entryPrice": orb_pos["entryPrice"],
        "exitPrice": exit_price,
        "exitOrderId": exit_order_id,
        "grossPnl": gross,
        "charges": total_chg,
        "netPnl": net,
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
    enable_engine_a: bool = True,
    store: Optional[EngineBStore] = None,
    broker_client: Optional[Any] = None,
    execution_mode: str = "PAPER",
    order_tag: str = ENGINE_B_ORDER_TAG,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Advance active Weekly & ORB positions, handle exits/locks, and return exitEvents."""
    exit_events: list[dict[str, Any]] = []
    t = now_ist.time()
    td_str = session_date.isoformat()
    mode = (execution_mode or "PAPER").upper()

    # ------------------------------------------------------------------
    # 1. ENGINE A: WEEKLY POSITIONAL VRP STRANGLE LIFECYCLE
    # ------------------------------------------------------------------
    wk = ledger.get("activeWeekly")
    if enable_engine_a and wk is None and vrp_qualified and is_nse_trading_day(now_ist.date()) and not is_expiry_today and time(9, 25) <= t <= time(15, 20):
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
    elif enable_engine_a and wk is not None:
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
            exit_events.append(
                _finalize_orb_close(
                    ledger=ledger,
                    orb_pos=orb_pos,
                    now_ist=now_ist,
                    td_str=str(orb_pos.get("tradeDate", td_str)),
                    exit_price=cur_px,
                    exit_reason="ORB_EOD_CARRY_CLEANUP",
                    close_source="AUTO_CARRY_CLEANUP",
                    store=store,
                    execution_mode=mode,
                    order_tag=order_tag,
                    lock_for_day=True,
                )
            )
        orb_pos = None
        ledger["activeOrb"] = None

    # Check persistent SQLite daily lock BEFORE any new entry (survives JSON wipes & restarts)
    locked_today = store.is_locked_today(td_str) if store is not None else False

    # Open ORB only before 14:45 IST so we never open an intraday trade right before 15:15 EOD square-off
    if orb_pos is None and not locked_today and t < time(14, 45) and orb_state.get("direction") and orb_state.get("qty", 0) > 0:
        can_enter = True
        entry_order_id: Optional[str] = None
        ent_px = float(orb_state["ltp"])
        qty = int(orb_state["qty"])
        sym = str(orb_state["symbol"])

        if mode == "LIVE":
            if broker_client is None:
                can_enter = False
                orb_state["status"] = f"LIVE_BLOCKED (Angel One not connected — waiting)"
            else:
                # Layer 3 re-entry protection: check broker Order Book for today's tag even if DB was wiped
                order_book = broker_client.fetch_order_book()
                if order_book is None:
                    can_enter = False
                    orb_state["status"] = "LIVE_BLOCKED (Broker orderBook check failed — retrying)"
                else:
                    existing_buy = has_filled_entry_today(order_book, order_tag)
                    if existing_buy is not None:
                        can_enter = False
                        locked_today = True
                        if store is not None:
                            store.set_daily_lock(
                                trade_date=td_str,
                                status="LOCKED_BROKER_RECONCILED",
                                locked_for_day=True,
                                close_source="BROKER_ORDERBOOK",
                                reason="EXISTING_ORDER_TAG_TODAY",
                                symbol=str(existing_buy.get("tradingsymbol", sym)),
                                qty=int(float(existing_buy.get("quantity", qty) or qty)),
                                entry_order_id=str(existing_buy.get("orderid", "")),
                                updated_at=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                            )
                        orb_state["status"] = f"LOCKED_TODAY (Existing broker BUY found for tag {order_tag})"
                    else:
                        order_res = broker_client.place_market_order(
                            tradingsymbol=sym,
                            qty=qty,
                            action="BUY",
                            product="MIS",
                            order_tag=order_tag,
                        )
                        if order_res.get("ok"):
                            entry_order_id = str(order_res.get("orderId") or "")
                        else:
                            can_enter = False
                            orb_state["status"] = f"LIVE_ORDER_FAILED ({order_res.get('error')})"
                            if store is not None:
                                store.record_event(
                                    trade_date=td_str,
                                    event_type="ORB_ENTRY_FAILED",
                                    mode=mode,
                                    symbol=sym,
                                    action="BUY",
                                    qty=qty,
                                    price=ent_px,
                                    order_tag=order_tag,
                                    details=str(order_res.get("error")),
                                    ts=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                                )

        if can_enter:
            c_ent = estimate_2026_order_charges(ent_px, qty, "BUY")
            now_str = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
            orb_pos = {
                "tradeDate": td_str,
                "status": "OPEN",
                "executionMode": mode,
                "orderTag": order_tag,
                "entryOrderId": entry_order_id,
                "exitOrderId": None,
                "lockedForDay": False,
                "closeSource": None,
                "direction": orb_state["direction"],
                "symbol": sym,
                "strike": int(orb_state["strike"]),
                "qty": qty,
                "lots": int(orb_state["lots"]),
                "capitalDeployed": round(ent_px * qty, 2),
                "entryTime": now_str,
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
            if store is not None:
                store.set_daily_lock(
                    trade_date=td_str,
                    status="OPEN",
                    locked_for_day=False,
                    symbol=sym,
                    qty=qty,
                    entry_order_id=entry_order_id,
                    updated_at=now_str,
                )
                store.record_event(
                    trade_date=td_str,
                    event_type="ORB_ENTRY",
                    mode=mode,
                    symbol=sym,
                    action="BUY",
                    qty=qty,
                    price=ent_px,
                    order_id=entry_order_id,
                    order_tag=order_tag,
                    details=f"lots={orb_state['lots']} capital={round(ent_px * qty, 2)}",
                    ts=now_str,
                )

    if orb_pos is not None and orb_pos.get("status") == "OPEN":
        # Reconcile with broker FIRST in LIVE mode so manual closes inside the broker app
        # immediately lock today and NEVER fire a duplicate SELL (naked short)!
        if mode == "LIVE" and broker_client is not None:
            actual_qty = broker_client.get_open_net_qty(orb_pos["symbol"], product="MIS")
            if actual_qty == 0:
                cur_px, _ = quote_fn(orb_pos["strike"], orb_pos["direction"])
                exit_events.append(
                    _finalize_orb_close(
                        ledger=ledger,
                        orb_pos=orb_pos,
                        now_ist=now_ist,
                        td_str=td_str,
                        exit_price=cur_px,
                        exit_reason="HUMAN_CLOSE_BROKER_MANUAL",
                        close_source="BROKER_MANUAL",
                        store=store,
                        execution_mode=mode,
                        order_tag=order_tag,
                        lock_for_day=True,
                    )
                )
                return ledger, exit_events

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
            exit_order_id: Optional[str] = None
            proceed_close = True
            close_src = "AUTO_RULE"

            if mode == "LIVE":
                if broker_client is None:
                    proceed_close = False
                else:
                    actual_qty = broker_client.get_open_net_qty(orb_pos["symbol"], product="MIS")
                    if actual_qty is None:
                        # Fail-safe: never guess netqty on API error
                        proceed_close = False
                    elif actual_qty <= 0:
                        close_src = "BROKER_MANUAL"
                        exit_reason = "HUMAN_CLOSE_BROKER_MANUAL"
                    else:
                        sell_qty = min(int(orb_pos["qty"]), int(actual_qty))
                        res = broker_client.place_market_order(
                            tradingsymbol=orb_pos["symbol"],
                            qty=sell_qty,
                            action="SELL",
                            product="MIS",
                            order_tag=order_tag,
                        )
                        if res.get("ok"):
                            exit_order_id = str(res.get("orderId") or "")
                        else:
                            proceed_close = False
                            if store is not None:
                                store.record_event(
                                    trade_date=td_str,
                                    event_type="ORB_EXIT_FAILED",
                                    mode=mode,
                                    symbol=orb_pos["symbol"],
                                    action="SELL",
                                    qty=sell_qty,
                                    price=cur_px,
                                    order_tag=order_tag,
                                    details=str(res.get("error")),
                                    ts=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                                )

            if proceed_close:
                exit_events.append(
                    _finalize_orb_close(
                        ledger=ledger,
                        orb_pos=orb_pos,
                        now_ist=now_ist,
                        td_str=td_str,
                        exit_price=cur_px,
                        exit_reason=exit_reason,
                        close_source=close_src,
                        store=store,
                        execution_mode=mode,
                        exit_order_id=exit_order_id,
                        order_tag=order_tag,
                        lock_for_day=True,
                    )
                )
        else:
            est_ex = estimate_2026_order_charges(cur_px, orb_pos["qty"], "SELL")
            gross_u = (cur_px - orb_pos["entryPrice"]) * orb_pos["qty"]
            orb_pos["unrealizedPnl"] = round(gross_u - orb_pos["entryCharges"] - est_ex, 2)

    return ledger, exit_events


def close_orb_position_by_human(
    positions_path: Path = POSITIONS_FILE,
    state_path: Path = STATE_FILE,
    db_path: Path = DEFAULT_DB_PATH,
    close_source: str = "DASHBOARD",
    execution_mode: Optional[str] = None,
    broker_client: Optional[Any] = None,
    quote_price_override: Optional[float] = None,
    now_ist: Optional[datetime] = None,
) -> dict[str, Any]:
    """Immediately close Engine B active position on human request and lock re-entry for today."""
    now = now_ist or datetime.now(IST).replace(tzinfo=None)
    td_str = now.date().isoformat()
    mode = (execution_mode or ENGINE_B_EXECUTION_MODE).upper()
    store = EngineBStore(db_path)
    ledger = load_positions_ledger(positions_path)
    orb_pos = ledger.get("activeOrb")

    # Always lock today immediately if no position is open yet (prevents bot from entering later today)
    if orb_pos is None or orb_pos.get("tradeDate") != td_str or orb_pos.get("status") != "OPEN":
        store.set_daily_lock(
            trade_date=td_str,
            status="CLOSED_HUMAN",
            locked_for_day=True,
            close_source=close_source,
            reason="HUMAN_LOCK_NO_OPEN_POSITION",
            closed_at=now.strftime("%Y-%m-%d %H:%M:%S IST"),
            updated_at=now.strftime("%Y-%m-%d %H:%M:%S IST"),
        )
        store.record_event(
            trade_date=td_str,
            event_type="HUMAN_LOCK_TODAY",
            mode=mode,
            action="LOCK_NO_ORDER",
            order_tag=ENGINE_B_ORDER_TAG,
            details=f"close_source={close_source} no open position",
            ts=now.strftime("%Y-%m-%d %H:%M:%S IST"),
        )
        # Update cached state JSON cleanly if present
        if state_path.exists():
            try:
                st = json.loads(state_path.read_text(encoding="utf-8"))
                st.setdefault("engineBConfig", {})["lockedForDay"] = True
                st["engineBConfig"]["closeSource"] = close_source
                st["engineBConfig"]["lockStatus"] = "CLOSED_HUMAN"
                st.setdefault("engineBOrb", {})["exitGuidance"] = "Locked by human for today — Engine B will NOT re-enter until next trading day."
                _atomic_write_json(state_path, st)
            except Exception:
                pass
        return {
            "ok": True,
            "closed": False,
            "alreadyFlat": True,
            "lockedForDay": True,
            "closeSource": close_source,
            "message": "No open Engine B position. Today is now LOCKED so Engine B will not buy again today.",
        }

    exit_price = float(quote_price_override if quote_price_override is not None else orb_pos.get("currentLtp", orb_pos["entryPrice"]))
    exit_order_id: Optional[str] = None
    actual_close_source = close_source
    exit_reason = "HUMAN_CLOSE_UI"

    if mode == "LIVE":
        client = _get_live_broker_client(broker_client, mode)
        if client is None:
            return {
                "ok": False,
                "closed": False,
                "lockedForDay": False,
                "error": "Angel One SmartAPI not connected — cannot verify broker netqty or place SELL safely.",
            }
        actual_qty = client.get_open_net_qty(orb_pos["symbol"], product="MIS")
        if actual_qty is None:
            return {
                "ok": False,
                "closed": False,
                "lockedForDay": False,
                "error": "Broker position API failed — aborting SELL to prevent naked short. Please check Angel One app.",
            }
        if quote_price_override is None:
            live_px = client.fetch_option_ltp(orb_pos["symbol"])
            if live_px is not None:
                exit_price = float(live_px)
        if actual_qty <= 0:
            # Already closed manually in broker app — do NOT double-sell!
            actual_close_source = "BROKER_MANUAL"
            exit_reason = "HUMAN_CLOSE_BROKER_MANUAL"
        else:
            sell_qty = min(int(orb_pos["qty"]), int(actual_qty))
            res = client.place_market_order(
                tradingsymbol=orb_pos["symbol"],
                qty=sell_qty,
                action="SELL",
                product="MIS",
                order_tag=ENGINE_B_ORDER_TAG,
            )
            if not res.get("ok"):
                return {
                    "ok": False,
                    "closed": False,
                    "lockedForDay": False,
                    "error": f"Broker SELL order rejected: {res.get('error')}",
                }
            exit_order_id = str(res.get("orderId") or "")

    evt = _finalize_orb_close(
        ledger=ledger,
        orb_pos=orb_pos,
        now_ist=now,
        td_str=td_str,
        exit_price=exit_price,
        exit_reason=exit_reason,
        close_source=actual_close_source,
        store=store,
        execution_mode=mode,
        exit_order_id=exit_order_id,
        order_tag=ENGINE_B_ORDER_TAG,
        lock_for_day=True,
    )
    save_positions_ledger(ledger, positions_path)

    # Immediately reflect closure + daily lock in dual_engine_state.json
    updated_state = None
    if state_path.exists():
        try:
            updated_state = json.loads(state_path.read_text(encoding="utf-8"))
            updated_state["activeOrbPosition"] = ledger.get("activeOrb")
            updated_state["closedTradesHistory"] = list(reversed(ledger.get("closedTrades", [])[-25:]))
            updated_state["pnlSummary"] = compute_pnl_summary(ledger, CAPITAL)
            updated_state["exitEvents"] = [evt]
            updated_state.setdefault("engineBConfig", {})["lockedForDay"] = True
            updated_state["engineBConfig"]["closeSource"] = actual_close_source
            updated_state["engineBConfig"]["lockStatus"] = "CLOSED_HUMAN"
            updated_state.setdefault("engineBOrb", {})["exitGuidance"] = (
                f"Closed by human ({actual_close_source}) @ ₹{exit_price:.2f} | "
                f"Net P&L: ₹{evt['netPnl']:,.2f} | LOCKED FOR TODAY (no re-entry)."
            )
            updated_state["updatedAt"] = now.strftime("%Y-%m-%d %H:%M:%S IST")
            _atomic_write_json(state_path, updated_state)
        except Exception:
            pass

    return {
        "ok": True,
        "closed": True,
        "lockedForDay": True,
        "closeSource": actual_close_source,
        "exitEvent": evt,
        "message": (
            f"Closed {evt['symbol']} ({evt['qty']} qty) via {actual_close_source} @ ₹{exit_price:.2f}. "
            "Engine B is now LOCKED for today and will NOT buy again."
            if actual_close_source != "BROKER_MANUAL"
            else f"{evt['symbol']} was already flat in broker — no SELL sent. Engine B is now LOCKED for today."
        ),
        "data": updated_state,
    }


def evaluate_dual_engine(
    positions_path: Path = POSITIONS_FILE,
    state_path: Path = STATE_FILE,
    db_path: Path = DEFAULT_DB_PATH,
    fast_tick: bool = False,
) -> dict[str, Any]:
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

    cached_daily = _load_daily_cache(now_ist.date().isoformat()) if fast_tick else None
    if cached_daily is not None:
        rv_20 = float(cached_daily["rv20"])
        prev_close = float(cached_daily["prevClose"])
        last_session_date = date.fromisoformat(str(cached_daily["lastSessionDate"]))
        last_open = float(cached_daily["lastOpen"])
    elif not daily_df.empty and len(daily_df) >= 21:
        closes = daily_df["Close"].astype(float)
        rets = np.log(closes / closes.shift(1)).dropna()
        rv_20 = float(rets.tail(20).std(ddof=1) * np.sqrt(252.0) * 100.0)
        prev_close = float(closes.iloc[-2]) if len(closes) >= 2 else spot
        last_session_date = pd.to_datetime(daily_df["Date"].iloc[-1]).date()
        last_open = float(daily_df["Open"].iloc[-1])
        _save_daily_cache(now_ist.date().isoformat(), rv_20, prev_close, last_session_date.isoformat(), last_open)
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
    if not ENABLE_ENGINE_A:
        weekly_status = "DISABLED (Engine B Only Mode)"
    else:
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
    orb_sizing_note = "Awaiting breakout signal"
    available_cash: Optional[float] = None

    # Resolve Angel One client for LIVE order execution / rmsLimit / reconciliation
    broker_client = _get_live_broker_client(angel, ENGINE_B_EXECUTION_MODE)
    if broker_client is not None:
        available_cash = broker_client.fetch_available_cash()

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
                # Amount-based sizing (NOT fixed lot count): floor(budget // (ltp * LOT_SIZE))
                orb_lots, orb_sizing_note = compute_amount_based_lots(
                    option_ltp=orb_ltp,
                    lot_size=LOT_SIZE,
                    max_capital=ENGINE_B_MAX_CAPITAL,
                    available_cash=available_cash if ENGINE_B_EXECUTION_MODE == "LIVE" else None,
                    safety_buffer=ENGINE_B_SAFETY_BUFFER,
                    min_valid_ltp=ENGINE_B_MIN_OPTION_LTP,
                    max_lots_guard=ENGINE_B_MAX_LOTS_GUARD,
                )
                if orb_lots == 0:
                    orb_signal = f"{orb_signal} — {orb_sizing_note}"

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
        "capitalDeployed": round((orb_ltp or 0.0) * orb_lots * LOT_SIZE, 2),
        "sizingNote": orb_sizing_note,
    }

    # --- Update Persistent Position Ledger, SQLite Lock & Exit Guidance ---
    store = EngineBStore(db_path)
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
        enable_engine_a=ENABLE_ENGINE_A,
        store=store,
        broker_client=broker_client,
        execution_mode=ENGINE_B_EXECUTION_MODE,
        order_tag=ENGINE_B_ORDER_TAG,
    )
    save_positions_ledger(ledger, positions_path)
    daily_lock = store.get_daily_lock(session_date.isoformat()) or {}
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
        lock_note = " | LOCKED FOR TODAY (no re-entry)" if daily_lock.get("lockedForDay") else ""
        orb_exit_rule = (
            f"Closed today ({active_orb['exitReason']}) @ ₹{active_orb['exitPrice']} | "
            f"Net P&L: ₹{active_orb['netPnl']:,.0f}{lock_note}"
        )
    elif daily_lock.get("lockedForDay"):
        orb_exit_rule = (
            f"LOCKED FOR TODAY ({daily_lock.get('closeSource') or 'HUMAN'}) — "
            "Engine B will NOT buy again until the next trading day."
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
        "engineBConfig": {
            "enableEngineA": ENABLE_ENGINE_A,
            "executionMode": ENGINE_B_EXECUTION_MODE,
            "maxCapitalPerTrade": ENGINE_B_MAX_CAPITAL,
            "safetyBuffer": ENGINE_B_SAFETY_BUFFER,
            "minOptionLtp": ENGINE_B_MIN_OPTION_LTP,
            "maxLotsGuard": ENGINE_B_MAX_LOTS_GUARD,
            "lotSize": LOT_SIZE,
            "orderTag": ENGINE_B_ORDER_TAG,
            "pollIntervalSec": ENGINE_B_POLL_SECONDS,
            "availableCash": available_cash,
            "lockedForDay": bool(daily_lock.get("lockedForDay")),
            "lockStatus": daily_lock.get("status"),
            "closeSource": daily_lock.get("closeSource"),
            "sizingNote": orb_sizing_note,
            "fastTick": fast_tick,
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

    _atomic_write_json(state_path, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dual-Engine Nifty Strategy Runner")
    parser.add_argument("--fast-tick", action="store_true", help="Lightweight 5-second live tick (uses cached daily stats)")
    parser.add_argument("--close-orb-human", action="store_true", help="Close active Engine B position and lock today")
    parser.add_argument("--close-source", default="DASHBOARD", help="Source label for human close")
    args = parser.parse_args()

    if args.close_orb_human:
        res = close_orb_position_by_human(close_source=args.close_source)
        print(json.dumps(res, indent=2))
    else:
        data = evaluate_dual_engine(fast_tick=args.fast_tick)
        print(json.dumps(data, indent=2))
