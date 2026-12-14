"""5 Independent Strategy Runners sourced from @jabalpursharebazarclass (PAPER mode, 2026 NSE charges)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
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
from dual_engine_runner import (
    _angel_option_symbol,
    _bsm_price_and_delta,
    _iv_with_skew,
    estimate_2026_order_charges,
)
from nse_calendar import is_nse_trading_day, next_tuesday_expiry, prev_nse_trading_day

LOT_SIZE = int(os.getenv("DUAL_ENGINE_LOT_SIZE", "65"))
LOTS = 2
QTY = LOT_SIZE * LOTS

JSB1_POS = BACKEND_DIR / "jsb1_monthly_positions.json"
JSB2_POS = BACKEND_DIR / "jsb2_weekly_positions.json"
JSB3_POS = BACKEND_DIR / "jsb3_nondir_positions.json"
JSB4_POS = BACKEND_DIR / "jsb4_p1p2_positions.json"
JSB5_POS = BACKEND_DIR / "jsb5_directional_positions.json"


def _load_pos(path: Path) -> dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"activePosition": None, "closedTrades": []}


def _save_pos(ledger: dict[str, Any], path: Path) -> None:
    ledger["closedTrades"] = ledger.get("closedTrades", [])[-200:]
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def _last_tuesday_of_month(d: date) -> date:
    if d.month == 12:
        last_day = date(d.year + 1, 1, 1) - timedelta(days=1)
    else:
        last_day = date(d.year, d.month + 1, 1) - timedelta(days=1)
    while last_day.weekday() != 1:  # Tuesday
        last_day -= timedelta(days=1)
    return prev_nse_trading_day(last_day, inclusive=True)


def _find_strike_by_prem(spot: float, dte_yr: float, atm_iv: float, dte_days: float, target_px: float, opt: str) -> tuple[int, float]:
    atm = int(round(spot / 50.0) * 50)
    best_k, best_px, best_err = atm, 0.0, float("inf")
    for off in range(0, 2200, 50):
        k = atm + off if opt == "CE" else max(atm - off, 500)
        iv = _iv_with_skew(atm_iv, spot, k, dte_days)
        px, _ = _bsm_price_and_delta(spot, k, dte_yr, iv, opt)
        err = abs(px - target_px)
        if err < best_err:
            best_err, best_k, best_px = err, k, px
    return best_k, best_px


def fmt_nifty_contract(strike: int, opt_type: str, expiry: Optional[date] = None) -> str:
    exp_txt = f" ({expiry.strftime('%d %b')})" if expiry else ""
    return f"Nifty {int(strike)} {opt_type.upper()}{exp_txt}"


def _make_quote_fn(snap: dict[str, Any], expiry: date, spot: float, vix: float, dte_days: float):
    angel = snap.get("angelClient")
    nse_ltps = snap.get("nseOptionLtps") or {}
    nse_by_exp = snap.get("nseOptionLtpsByExpiry") or {}
    live_src = "LIVE_UPSTOX" if snap.get("feedSource") == "UPSTOX_API_V2_LIVE" else "LIVE_NSE_OPTION_CHAIN"
    dte_years = max(dte_days, 0.05) / 252.0
    atm_iv = max(vix / 100.0, 0.08)

    def _q(strike: int, opt_type: str) -> tuple[float, str]:
        sym = _angel_option_symbol(expiry, strike, opt_type)
        if angel is not None:
            px = angel.fetch_option_ltp(sym)
            if px is not None:
                return float(px), "LIVE_ANGELONE"
        exp_key = (expiry.isoformat(), int(strike), opt_type)
        if exp_key in nse_by_exp:
            return float(nse_by_exp[exp_key]), live_src
        if (int(strike), opt_type) in nse_ltps:
            return float(nse_ltps[(int(strike), opt_type)]), live_src
        iv = _iv_with_skew(atm_iv, spot, strike, dte_days)
        px, _ = _bsm_price_and_delta(spot, strike, dte_years, iv, opt_type)
        return float(px), "BSM_FROM_LIVE_1M_SPOT_VIX"

    return _q


# ---------------------------------------------------------------------------
# JSB #1: Monthly Option Hedging (12th of month -> Monthly Expiry, Rs 4L Cap)
# ---------------------------------------------------------------------------
def update_jsb1_for_tick(
    ledger: dict[str, Any], now_ist: datetime, spot: float, vix: float, monthly_exp: date, quote_fn: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    exits: list[dict[str, Any]] = []
    today, t = now_ist.date(), now_ist.time()
    cap = 400_000.0
    active = ledger.get("activePosition")
    is_live = is_nse_trading_day(today) and time(11, 55) <= t <= time(15, 20)

    if active is None and is_live and 12 <= today.day <= 18 and today < monthly_exp:
        dte_d = max((monthly_exp - today).days * 5.0 / 7.0, 2.0)
        atm_iv = max(vix / 100.0, 0.10)
        sc_k, sc0 = _find_strike_by_prem(spot, dte_d / 252.0, atm_iv, dte_d, 175.0, "CE")
        sp_k, sp0 = _find_strike_by_prem(spot, dte_d / 252.0, atm_iv, dte_d, 175.0, "PE")
        wc_k, _ = _find_strike_by_prem(spot, dte_d / 252.0, atm_iv, dte_d, 20.0, "CE")
        wp_k, _ = _find_strike_by_prem(spot, dte_d / 252.0, atm_iv, dte_d, 20.0, "PE")
        wc_k = max(wc_k, sc_k + 200)
        wp_k = min(wp_k, sp_k - 200)
        sc0, _ = quote_fn(sc_k, "CE")
        sp0, _ = quote_fn(sp_k, "PE")
        wc0, _ = quote_fn(wc_k, "CE")
        wp0, _ = quote_fn(wp_k, "PE")

        net_cr = round((sc0 + sp0) - (wc0 + wp0), 2)
        ent_chg = round(
            estimate_2026_order_charges(sc0, QTY, "SELL")
            + estimate_2026_order_charges(sp0, QTY, "SELL")
            + estimate_2026_order_charges(wc0, QTY, "BUY")
            + estimate_2026_order_charges(wp0, QTY, "BUY"),
            2,
        )
        tp_rs, sl_rs = round(cap * 0.12, 2), round(cap * 0.05, 2)
        active = {
            "tradeId": f"JSB1-{today.strftime('%Y%m')}",
            "strategyId": 1,
            "strategyName": "JSB #1 Monthly Option Hedging",
            "executionMode": "PAPER",
            "instrument": f"Nifty {sc_k} CE / Nifty {sp_k} PE Condor ({monthly_exp.strftime('%d %b')})",
            "side": "SELL (4-Leg Iron Condor)",
            "qty": QTY,
            "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "expiryDate": monthly_exp.isoformat(),
            "legs": {"scK": sc_k, "spK": sp_k, "wcK": wc_k, "wpK": wp_k, "sc0": sc0, "sp0": sp0, "wc0": wc0, "wp0": wp0},
            "legDetails": [
                {"order": 1, "action": "SELL", "role": "Short Call", "instrument": fmt_nifty_contract(sc_k, "CE", monthly_exp), "strike": sc_k, "optionType": "CE", "qty": QTY, "entryPrice": sc0, "currentPrice": sc0},
                {"order": 2, "action": "SELL", "role": "Short Put", "instrument": fmt_nifty_contract(sp_k, "PE", monthly_exp), "strike": sp_k, "optionType": "PE", "qty": QTY, "entryPrice": sp0, "currentPrice": sp0},
                {"order": 3, "action": "BUY", "role": "Call Hedge Wing", "instrument": fmt_nifty_contract(wc_k, "CE", monthly_exp), "strike": wc_k, "optionType": "CE", "qty": QTY, "entryPrice": wc0, "currentPrice": wc0},
                {"order": 4, "action": "BUY", "role": "Put Hedge Wing", "instrument": fmt_nifty_contract(wp_k, "PE", monthly_exp), "strike": wp_k, "optionType": "PE", "qty": QTY, "entryPrice": wp0, "currentPrice": wp0},
            ],
            "entryPrice": net_cr,
            "currentPrice": net_cr,
            "stopLoss": f"-Rs {sl_rs:,.0f} (-5% cap)",
            "target": f"+Rs {tp_rs:,.0f} (+12% monthly)",
            "targetRs": tp_rs,
            "stopLossRs": sl_rs,
            "riskRewardRatio": "1 : 2.40",
            "reason": f"Monthly Hedged Condor: Sell {fmt_nifty_contract(sc_k, 'CE')} & {fmt_nifty_contract(sp_k, 'PE')}, hedge with {fmt_nifty_contract(wc_k, 'CE')} & {fmt_nifty_contract(wp_k, 'PE')}",
            "entryCharges": ent_chg,
            "charges": round(ent_chg * 2, 2),
            "unrealizedGrossPnl": 0.0,
            "unrealizedNetPnl": round(-ent_chg * 2, 2),
            "status": "OPEN",
        }
        ledger["activePosition"] = active

    elif active is not None:
        lg = active["legs"]
        sc1, _ = quote_fn(int(lg["scK"]), "CE")
        sp1, _ = quote_fn(int(lg["spK"]), "PE")
        wc1, _ = quote_fn(int(lg["wcK"]), "CE")
        wp1, _ = quote_fn(int(lg["wpK"]), "PE")
        active["currentPrice"] = round((sc1 + sp1) - (wc1 + wp1), 2)
        for ld, px in zip(active.get("legDetails", []), (sc1, sp1, wc1, wp1)):
            ld["currentPrice"] = px
        gross = round(((lg["sc0"] - sc1) + (lg["sp0"] - sp1) + (wc1 - lg["wc0"]) + (wp1 - lg["wp0"])) * QTY, 2)
        ex_chg = round(
            estimate_2026_order_charges(sc1, QTY, "BUY")
            + estimate_2026_order_charges(sp1, QTY, "BUY")
            + estimate_2026_order_charges(wc1, QTY, "SELL")
            + estimate_2026_order_charges(wp1, QTY, "SELL"),
            2,
        )
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        net = round(gross - tot_chg, 2)
        active["charges"] = tot_chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        exp_d = date.fromisoformat(active["expiryDate"])
        reason = None
        if net >= float(active["targetRs"]):
            reason = "JSB1_TARGET_12PCT"
        elif net <= -float(active["stopLossRs"]):
            reason = "JSB1_STOP_5PCT"
        elif today > exp_d or (today == exp_d and t >= time(15, 15)):
            reason = "JSB1_MONTHLY_EXPIRY"
        if reason:
            closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": active["currentPrice"], "exitReason": reason, "grossPnl": gross, "charges": tot_chg, "netPnl": net}
            ledger.setdefault("closedTrades", []).append(closed)
            exits.append(closed)
            ledger["activePosition"] = None

    return ledger, exits


# ---------------------------------------------------------------------------
# JSB #2: Weekly Expiry Hedging (VRP >= 0 & VIX <= 25, Rs 4L Cap)
# ---------------------------------------------------------------------------
def update_jsb2_for_tick(
    ledger: dict[str, Any], now_ist: datetime, spot: float, vix: float, vrp: float, weekly_exp: date, quote_fn: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    exits: list[dict[str, Any]] = []
    today, t = now_ist.date(), now_ist.time()
    cap = 400_000.0
    active = ledger.get("activePosition")
    is_live = is_nse_trading_day(today) and time(9, 25) <= t <= time(15, 15) and today != weekly_exp

    if active is None and is_live and vrp >= 0.0 and vix <= 25.0:
        dte_d = max((weekly_exp - today).days * 5.0 / 7.0, 0.5)
        atm_iv = max(vix / 100.0, 0.10)
        sc_k, _ = _find_strike_by_prem(spot, dte_d / 252.0, atm_iv, dte_d, 55.0, "CE")
        sp_k, _ = _find_strike_by_prem(spot, dte_d / 252.0, atm_iv, dte_d, 55.0, "PE")
        wc_k, wp_k = sc_k + 500, max(sp_k - 500, 500)
        sc0, _ = quote_fn(sc_k, "CE")
        sp0, _ = quote_fn(sp_k, "PE")
        wc0, _ = quote_fn(wc_k, "CE")
        wp0, _ = quote_fn(wp_k, "PE")
        credit = round((sc0 + sp0) - (wc0 + wp0), 2)
        if credit >= 10.0:
            ent_chg = round(
                estimate_2026_order_charges(sc0, QTY, "SELL")
                + estimate_2026_order_charges(sp0, QTY, "SELL")
                + estimate_2026_order_charges(wc0, QTY, "BUY")
                + estimate_2026_order_charges(wp0, QTY, "BUY"),
                2,
            )
            tp_rs = round(credit * 0.65 * QTY, 2)
            sl_rs = round(cap * 0.025, 2)
            active = {
                "tradeId": f"JSB2-{today.strftime('%Y%m%d')}",
                "strategyId": 2,
                "strategyName": "JSB #2 Weekly Expiry Hedging",
                "executionMode": "PAPER",
                "instrument": f"Nifty {sc_k} CE / Nifty {sp_k} PE Weekly Condor ({weekly_exp.strftime('%d %b')})",
                "side": "SELL (4-Leg Weekly Condor)",
                "qty": QTY,
                "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "expiryDate": weekly_exp.isoformat(),
                "legs": {"scK": sc_k, "spK": sp_k, "wcK": wc_k, "wpK": wp_k, "sc0": sc0, "sp0": sp0, "wc0": wc0, "wp0": wp0},
                "legDetails": [
                    {"order": 1, "action": "SELL", "role": "Short Call", "instrument": fmt_nifty_contract(sc_k, "CE", weekly_exp), "strike": sc_k, "optionType": "CE", "qty": QTY, "entryPrice": sc0, "currentPrice": sc0},
                    {"order": 2, "action": "SELL", "role": "Short Put", "instrument": fmt_nifty_contract(sp_k, "PE", weekly_exp), "strike": sp_k, "optionType": "PE", "qty": QTY, "entryPrice": sp0, "currentPrice": sp0},
                    {"order": 3, "action": "BUY", "role": "Call Hedge Wing", "instrument": fmt_nifty_contract(wc_k, "CE", weekly_exp), "strike": wc_k, "optionType": "CE", "qty": QTY, "entryPrice": wc0, "currentPrice": wc0},
                    {"order": 4, "action": "BUY", "role": "Put Hedge Wing", "instrument": fmt_nifty_contract(wp_k, "PE", weekly_exp), "strike": wp_k, "optionType": "PE", "qty": QTY, "entryPrice": wp0, "currentPrice": wp0},
                ],
                "entryPrice": credit,
                "currentPrice": credit,
                "stopLoss": f"-Rs {sl_rs:,.0f} (-2.5% SL)",
                "target": f"+Rs {tp_rs:,.0f} (65% credit)",
                "targetRs": tp_rs,
                "stopLossRs": sl_rs,
                "riskRewardRatio": "1 : 0.75 (70% WR)",
                "reason": f"Weekly Condor (VRP {vrp:+.2f}%, VIX {vix:.2f}%): Sell {fmt_nifty_contract(sc_k, 'CE')} & {fmt_nifty_contract(sp_k, 'PE')}, hedge +/-500pt wings",
                "entryCharges": ent_chg,
                "charges": round(ent_chg * 2, 2),
                "unrealizedGrossPnl": 0.0,
                "unrealizedNetPnl": round(-ent_chg * 2, 2),
                "status": "OPEN",
            }
            ledger["activePosition"] = active

    elif active is not None:
        lg = active["legs"]
        sc1, _ = quote_fn(int(lg["scK"]), "CE")
        sp1, _ = quote_fn(int(lg["spK"]), "PE")
        wc1, _ = quote_fn(int(lg["wcK"]), "CE")
        wp1, _ = quote_fn(int(lg["wpK"]), "PE")
        active["currentPrice"] = round((sc1 + sp1) - (wc1 + wp1), 2)
        for ld, px in zip(active.get("legDetails", []), (sc1, sp1, wc1, wp1)):
            ld["currentPrice"] = px
        gross = round(((lg["sc0"] - sc1) + (lg["sp0"] - sp1) + (wc1 - lg["wc0"]) + (wp1 - lg["wp0"])) * QTY, 2)
        ex_chg = round(
            estimate_2026_order_charges(sc1, QTY, "BUY")
            + estimate_2026_order_charges(sp1, QTY, "BUY")
            + estimate_2026_order_charges(wc1, QTY, "SELL")
            + estimate_2026_order_charges(wp1, QTY, "SELL"),
            2,
        )
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        net = round(gross - tot_chg, 2)
        active["charges"] = tot_chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        exp_d = date.fromisoformat(active["expiryDate"])
        reason = None
        if net >= float(active["targetRs"]):
            reason = "JSB2_TARGET_65PCT_CREDIT"
        elif net <= -float(active["stopLossRs"]):
            reason = "JSB2_STOP_2_5PCT"
        elif today > exp_d or (today == exp_d and t >= time(15, 15)):
            reason = "JSB2_EXPIRY_EXIT"
        if reason:
            closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": active["currentPrice"], "exitReason": reason, "grossPnl": gross, "charges": tot_chg, "netPnl": net}
            ledger.setdefault("closedTrades", []).append(closed)
            exits.append(closed)
            ledger["activePosition"] = None

    return ledger, exits


# ---------------------------------------------------------------------------
# JSB #3: Intraday Non-Directional 5-Strike Buffer (10:00 AM -> 15:15 IST)
# ---------------------------------------------------------------------------
def update_jsb3_for_tick(
    ledger: dict[str, Any], now_ist: datetime, spot: float, weekly_exp: date, quote_fn: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    exits: list[dict[str, Any]] = []
    today, t = now_ist.date(), now_ist.time()
    td_str = today.isoformat()
    cap = 300_000.0
    active = ledger.get("activePosition")

    if active is not None and active.get("tradeDate") != td_str:
        # Stale previous-day intraday cleanup
        lg = active["legs"]
        sc1, _ = quote_fn(int(lg["scK"]), "CE")
        sp1, _ = quote_fn(int(lg["spK"]), "PE")
        wc1, _ = quote_fn(int(lg["wcK"]), "CE")
        wp1, _ = quote_fn(int(lg["wpK"]), "PE")
        gross = round(((lg["sc0"] - sc1) + (lg["sp0"] - sp1) + (wc1 - lg["wc0"]) + (wp1 - lg["wp0"])) * QTY, 2)
        ex_chg = round(estimate_2026_order_charges(sc1, QTY, "BUY") + estimate_2026_order_charges(sp1, QTY, "BUY") + estimate_2026_order_charges(wc1, QTY, "SELL") + estimate_2026_order_charges(wp1, QTY, "SELL"), 2)
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": round((sc1 + sp1) - (wc1 + wp1), 2), "exitReason": "JSB3_CARRY_CLEANUP", "grossPnl": gross, "charges": tot_chg, "netPnl": round(gross - tot_chg, 2)}
        ledger.setdefault("closedTrades", []).append(closed)
        exits.append(closed)
        active = None
        ledger["activePosition"] = None

    already_traded_today = any(c.get("tradeDate") == td_str for c in ledger.get("closedTrades", []))
    if active is None and not already_traded_today and is_nse_trading_day(today) and time(10, 0) <= t <= time(14, 15):
        atm = int(round(spot / 50.0) * 50)
        sc_k, sp_k = atm + 300, atm - 300  # Skip 5 strikes (250pts) around ATM
        wc_k, wp_k = atm + 650, max(atm - 650, 500)
        sc0, _ = quote_fn(sc_k, "CE")
        sp0, _ = quote_fn(sp_k, "PE")
        wc0, _ = quote_fn(wc_k, "CE")
        wp0, _ = quote_fn(wp_k, "PE")
        credit = round((sc0 + sp0) - (wc0 + wp0), 2)
        if credit >= 2.0:
            ent_chg = round(estimate_2026_order_charges(sc0, QTY, "SELL") + estimate_2026_order_charges(sp0, QTY, "SELL") + estimate_2026_order_charges(wc0, QTY, "BUY") + estimate_2026_order_charges(wp0, QTY, "BUY"), 2)
            tp_rs, sl_rs = round(cap * 0.015, 2), round(cap * 0.02, 2)
            active = {
                "tradeId": f"JSB3-{td_str}",
                "tradeDate": td_str,
                "strategyId": 3,
                "strategyName": "JSB #3 Non-Directional 5-Strike Buffer",
                "executionMode": "PAPER",
                "instrument": f"Nifty {sc_k} CE & Nifty {sp_k} PE (Intraday Iron Condor {weekly_exp.strftime('%d %b')})",
                "side": "SELL (4-Leg Non-Directional Iron Condor)",
                "qty": QTY,
                "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "legs": {"scK": sc_k, "spK": sp_k, "wcK": wc_k, "wpK": wp_k, "sc0": sc0, "sp0": sp0, "wc0": wc0, "wp0": wp0},
                "legDetails": [
                    {"order": 1, "action": "SELL", "role": "Short OTM Call (+300)", "instrument": fmt_nifty_contract(sc_k, "CE", weekly_exp), "strike": sc_k, "optionType": "CE", "qty": QTY, "entryPrice": sc0, "currentPrice": sc0},
                    {"order": 2, "action": "SELL", "role": "Short OTM Put (-300)", "instrument": fmt_nifty_contract(sp_k, "PE", weekly_exp), "strike": sp_k, "optionType": "PE", "qty": QTY, "entryPrice": sp0, "currentPrice": sp0},
                    {"order": 3, "action": "BUY", "role": "Call Hedge Wing (+650)", "instrument": fmt_nifty_contract(wc_k, "CE", weekly_exp), "strike": wc_k, "optionType": "CE", "qty": QTY, "entryPrice": wc0, "currentPrice": wc0},
                    {"order": 4, "action": "BUY", "role": "Put Hedge Wing (-650)", "instrument": fmt_nifty_contract(wp_k, "PE", weekly_exp), "strike": wp_k, "optionType": "PE", "qty": QTY, "entryPrice": wp0, "currentPrice": wp0},
                ],
                "entryPrice": credit,
                "currentPrice": credit,
                "stopLoss": f"-Rs {sl_rs:,.0f} (-2% SL)",
                "target": f"+Rs {tp_rs:,.0f} (+1.5% intraday)",
                "targetRs": tp_rs,
                "stopLossRs": sl_rs,
                "riskRewardRatio": "1 : 0.75 (74% WR)",
                "reason": f"Range-bound Intraday Theta (skip 5 ATM strikes): Profit if Nifty stays between {sp_k} and {sc_k} until 3:15 PM; {wc_k}/{wp_k} wings cap max loss.",
                "entryCharges": ent_chg,
                "charges": round(ent_chg * 2, 2),
                "unrealizedGrossPnl": 0.0,
                "unrealizedNetPnl": round(-ent_chg * 2, 2),
                "status": "OPEN",
            }
            ledger["activePosition"] = active

    elif active is not None:
        lg = active["legs"]
        sc1, _ = quote_fn(int(lg["scK"]), "CE")
        sp1, _ = quote_fn(int(lg["spK"]), "PE")
        wc1, _ = quote_fn(int(lg["wcK"]), "CE")
        wp1, _ = quote_fn(int(lg["wpK"]), "PE")
        active["currentPrice"] = round((sc1 + sp1) - (wc1 + wp1), 2)
        for ld, px in zip(active.get("legDetails", []), (sc1, sp1, wc1, wp1)):
            ld["currentPrice"] = px
        gross = round(((lg["sc0"] - sc1) + (lg["sp0"] - sp1) + (wc1 - lg["wc0"]) + (wp1 - lg["wp0"])) * QTY, 2)
        ex_chg = round(estimate_2026_order_charges(sc1, QTY, "BUY") + estimate_2026_order_charges(sp1, QTY, "BUY") + estimate_2026_order_charges(wc1, QTY, "SELL") + estimate_2026_order_charges(wp1, QTY, "SELL"), 2)
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        net = round(gross - tot_chg, 2)
        active["charges"] = tot_chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        reason = None
        if net >= float(active["targetRs"]):
            reason = "JSB3_TARGET_1_5PCT"
        elif net <= -float(active["stopLossRs"]):
            reason = "JSB3_STOP_2PCT"
        elif t >= time(15, 15):
            reason = "JSB3_EOD_EXIT"
        if reason:
            closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": active["currentPrice"], "exitReason": reason, "grossPnl": gross, "charges": tot_chg, "netPnl": net}
            ledger.setdefault("closedTrades", []).append(closed)
            exits.append(closed)
            ledger["activePosition"] = None

    return ledger, exits


# ---------------------------------------------------------------------------
# JSB #4: Big Momentum P1/P2 Breakout via Hedged Debit Spread (30m/5m, Rs 3L)
# ---------------------------------------------------------------------------
def update_jsb4_for_tick(
    ledger: dict[str, Any], now_ist: datetime, spot: float, bull_lvl: Optional[float], bear_lvl: Optional[float], weekly_exp: date, quote_fn: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    exits: list[dict[str, Any]] = []
    today, t = now_ist.date(), now_ist.time()
    td_str = today.isoformat()
    active = ledger.get("activePosition")

    if active is not None and active.get("tradeDate") != td_str:
        lg = active["legs"]
        b1, _ = quote_fn(int(lg["kb"]), lg["dir"])
        s1, _ = quote_fn(int(lg["ks"]), lg["dir"])
        gross = round(((b1 - lg["b0"]) + (lg["s0"] - s1)) * QTY, 2)
        ex_chg = round(estimate_2026_order_charges(b1, QTY, "SELL") + estimate_2026_order_charges(s1, QTY, "BUY"), 2)
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": round(b1 - s1, 2), "exitReason": "JSB4_CARRY_CLEANUP", "grossPnl": gross, "charges": tot_chg, "netPnl": round(gross - tot_chg, 2)}
        ledger.setdefault("closedTrades", []).append(closed)
        exits.append(closed)
        active = None
        ledger["activePosition"] = None

    already_traded_today = any(c.get("tradeDate") == td_str for c in ledger.get("closedTrades", []))
    if active is None and not already_traded_today and is_nse_trading_day(today) and time(9, 20) <= t <= time(13, 30) and bull_lvl and bear_lvl:
        direction = None
        if spot > bull_lvl:
            direction = "CE"
            kb = int(round(spot / 50.0) * 50)
            ks = kb + 200
            sl_spot, tgt_spot = round(spot * (1 - 0.0035), 2), round(spot * (1 + 0.007), 2)
            lvl_txt = f"Spot {spot:,.1f} > max(P1,P2) {bull_lvl:,.1f}"
        elif spot < bear_lvl:
            direction = "PE"
            kb = int(round(spot / 50.0) * 50)
            ks = kb - 200
            sl_spot, tgt_spot = round(spot * (1 + 0.0035), 2), round(spot * (1 - 0.007), 2)
            lvl_txt = f"Spot {spot:,.1f} < min(P1,P2) {bear_lvl:,.1f}"

        if direction:
            b0, _ = quote_fn(kb, direction)
            s0, _ = quote_fn(ks, direction)
            debit = round(b0 - s0, 2)
            ent_chg = round(estimate_2026_order_charges(b0, QTY, "BUY") + estimate_2026_order_charges(s0, QTY, "SELL"), 2)
            active = {
                "tradeId": f"JSB4-{td_str}",
                "tradeDate": td_str,
                "strategyId": 4,
                "strategyName": "JSB #4 Big Momentum P1/P2 Spread",
                "executionMode": "PAPER",
                "instrument": f"{fmt_nifty_contract(kb, direction, weekly_exp)} / {fmt_nifty_contract(ks, direction, weekly_exp)} Debit Spread",
                "side": f"BUY ({'Bull Call' if direction == 'CE' else 'Bear Put'} Debit Spread)",
                "qty": QTY,
                "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "legs": {"dir": direction, "kb": kb, "ks": ks, "b0": b0, "s0": s0},
                "legDetails": [
                    {"order": 1, "action": "BUY", "role": "Main Directional Leg", "instrument": fmt_nifty_contract(kb, direction, weekly_exp), "strike": kb, "optionType": direction, "qty": QTY, "entryPrice": b0, "currentPrice": b0},
                    {"order": 2, "action": "SELL", "role": "Hedge / Cost Reducer", "instrument": fmt_nifty_contract(ks, direction, weekly_exp), "strike": ks, "optionType": direction, "qty": QTY, "entryPrice": s0, "currentPrice": s0},
                ],
                "entryPrice": debit,
                "currentPrice": debit,
                "stopLoss": sl_spot,
                "target": tgt_spot,
                "riskRewardRatio": "1 : 2.0",
                "reason": f"JSB Big Momentum P1/P2: {lvl_txt} (30m close levels broken on 5m)",
                "entryCharges": ent_chg,
                "charges": round(ent_chg * 2, 2),
                "unrealizedGrossPnl": 0.0,
                "unrealizedNetPnl": round(-ent_chg * 2, 2),
                "status": "OPEN",
            }
            ledger["activePosition"] = active

    elif active is not None:
        lg = active["legs"]
        b1, _ = quote_fn(int(lg["kb"]), lg["dir"])
        s1, _ = quote_fn(int(lg["ks"]), lg["dir"])
        active["currentPrice"] = round(b1 - s1, 2)
        for ld, px in zip(active.get("legDetails", []), (b1, s1)):
            ld["currentPrice"] = px
        gross = round(((b1 - lg["b0"]) + (lg["s0"] - s1)) * QTY, 2)
        ex_chg = round(estimate_2026_order_charges(b1, QTY, "SELL") + estimate_2026_order_charges(s1, QTY, "BUY"), 2)
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        net = round(gross - tot_chg, 2)
        active["charges"] = tot_chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        reason = None
        if t >= time(15, 15):
            reason = "JSB4_EOD_EXIT"
        elif lg["dir"] == "CE":
            if spot <= float(active["stopLoss"]):
                reason = "JSB4_STOP_LOSS"
            elif spot >= float(active["target"]):
                reason = "JSB4_TARGET_HIT"
        else:
            if spot >= float(active["stopLoss"]):
                reason = "JSB4_STOP_LOSS"
            elif spot <= float(active["target"]):
                reason = "JSB4_TARGET_HIT"

        if reason:
            closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": active["currentPrice"], "exitReason": reason, "grossPnl": gross, "charges": tot_chg, "netPnl": net}
            ledger.setdefault("closedTrades", []).append(closed)
            exits.append(closed)
            ledger["activePosition"] = None

    return ledger, exits


# ---------------------------------------------------------------------------
# JSB #5: Directional Trend Hedged Credit Spread (20/50 DMA, Rs 3L)
# ---------------------------------------------------------------------------
def update_jsb5_for_tick(
    ledger: dict[str, Any], now_ist: datetime, spot: float, sma20: float, sma50: float, vix: float, vrp: float, weekly_exp: date, quote_fn: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    exits: list[dict[str, Any]] = []
    today, t = now_ist.date(), now_ist.time()
    active = ledger.get("activePosition")
    is_live = is_nse_trading_day(today) and time(9, 25) <= t <= time(15, 15) and today != weekly_exp
    bull = spot > sma20 > sma50
    bear = spot < sma20 < sma50

    if active is None and is_live and (bull or bear) and vix <= 24.0 and vrp >= -1.0:
        opt = "PE" if bull else "CE"
        k_sell = int(round((spot * (0.985 if bull else 1.015)) / 50.0) * 50)
        k_buy = int(round((spot * (0.965 if bull else 1.035)) / 50.0) * 50)
        s0, _ = quote_fn(k_sell, opt)
        b0, _ = quote_fn(k_buy, opt)
        credit = round(s0 - b0, 2)
        if credit >= 3.0:
            ent_chg = round(estimate_2026_order_charges(s0, QTY, "SELL") + estimate_2026_order_charges(b0, QTY, "BUY"), 2)
            tp_rs, sl_rs = round(credit * 0.60 * QTY, 2), round(credit * 1.50 * QTY, 2)
            active = {
                "tradeId": f"JSB5-{today.strftime('%Y%m%d')}",
                "strategyId": 5,
                "strategyName": "JSB #5 Directional Trend Spread",
                "executionMode": "PAPER",
                "instrument": f"{fmt_nifty_contract(k_sell, opt, weekly_exp)} / {fmt_nifty_contract(k_buy, opt, weekly_exp)} Credit Spread",
                "side": f"SELL ({'Bull Put' if opt == 'PE' else 'Bear Call'} Credit Spread)",
                "qty": QTY,
                "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "expiryDate": weekly_exp.isoformat(),
                "legs": {"opt": opt, "ks": k_sell, "kb": k_buy, "s0": s0, "b0": b0},
                "legDetails": [
                    {"order": 1, "action": "SELL", "role": "Short Income Leg", "instrument": fmt_nifty_contract(k_sell, opt, weekly_exp), "strike": k_sell, "optionType": opt, "qty": QTY, "entryPrice": s0, "currentPrice": s0},
                    {"order": 2, "action": "BUY", "role": "Hedge Protection Leg", "instrument": fmt_nifty_contract(k_buy, opt, weekly_exp), "strike": k_buy, "optionType": opt, "qty": QTY, "entryPrice": b0, "currentPrice": b0},
                ],
                "entryPrice": credit,
                "currentPrice": credit,
                "stopLoss": f"-Rs {sl_rs:,.0f} (1.5x credit)",
                "target": f"+Rs {tp_rs:,.0f} (60% credit)",
                "targetRs": tp_rs,
                "stopLossRs": sl_rs,
                "riskRewardRatio": "1 : 0.40 (80.5% WR)",
                "reason": f"JSB Directional Hedging: {'Bullish' if bull else 'Bearish'} 20/50 DMA alignment, VIX {vix:.2f}%",
                "entryCharges": ent_chg,
                "charges": round(ent_chg * 2, 2),
                "unrealizedGrossPnl": 0.0,
                "unrealizedNetPnl": round(-ent_chg * 2, 2),
                "status": "OPEN",
            }
            ledger["activePosition"] = active

    elif active is not None:
        lg = active["legs"]
        s1, _ = quote_fn(int(lg["ks"]), lg["opt"])
        b1, _ = quote_fn(int(lg["kb"]), lg["opt"])
        active["currentPrice"] = round(s1 - b1, 2)
        for ld, px in zip(active.get("legDetails", []), (s1, b1)):
            ld["currentPrice"] = px
        gross = round(((lg["s0"] - s1) + (b1 - lg["b0"])) * QTY, 2)
        ex_chg = round(estimate_2026_order_charges(s1, QTY, "BUY") + estimate_2026_order_charges(b1, QTY, "SELL"), 2)
        tot_chg = round(float(active["entryCharges"]) + ex_chg, 2)
        net = round(gross - tot_chg, 2)
        active["charges"] = tot_chg
        active["unrealizedGrossPnl"] = gross
        active["unrealizedNetPnl"] = net

        exp_d = date.fromisoformat(active["expiryDate"])
        reason = None
        if net >= float(active["targetRs"]):
            reason = "JSB5_TARGET_60PCT_CREDIT"
        elif net <= -float(active["stopLossRs"]):
            reason = "JSB5_STOP_150PCT_CREDIT"
        elif today > exp_d or (today == exp_d and t >= time(15, 15)):
            reason = "JSB5_EXPIRY_EXIT"
        if reason:
            closed = {**active, "status": "CLOSED", "exitTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "exitPrice": active["currentPrice"], "exitReason": reason, "grossPnl": gross, "charges": tot_chg, "netPnl": net}
            ledger.setdefault("closedTrades", []).append(closed)
            exits.append(closed)
            ledger["activePosition"] = None

    return ledger, exits


def evaluate_all_jsb_strategies() -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot, vix, now_ist = float(snap["spot"]), float(snap["vix"]), snap["nowIst"]
    daily_df: pd.DataFrame = snap["dailyNifty"]
    intraday_df: pd.DataFrame = snap["intraday5m"]

    if not daily_df.empty and len(daily_df) >= 21:
        closes = daily_df["Close"].astype(float)
        sma20 = float(closes.tail(20).mean())
        sma50 = float(closes.tail(50).mean()) if len(closes) >= 50 else sma20
        rets = np.log(closes / closes.shift(1)).dropna()
        rv20 = float(rets.tail(20).std(ddof=1) * np.sqrt(252.0) * 100.0)
    else:
        sma20, sma50, rv20 = spot, spot, max(vix - 1.0, 10.0)
    vrp = round(vix - rv20, 2)

    weekly_exp = next_tuesday_expiry(now_ist.date())
    if now_ist.date() == weekly_exp and now_ist.time() >= time(15, 15):
        weekly_exp = next_tuesday_expiry(now_ist.date() + timedelta(days=1))
    monthly_exp = _last_tuesday_of_month(now_ist.date())
    if now_ist.date() > monthly_exp or (now_ist.date() == monthly_exp and now_ist.time() >= time(15, 15)):
        nxt_m = (now_ist.date().replace(day=28) + timedelta(days=5))
        monthly_exp = _last_tuesday_of_month(nxt_m)

    # P1 / P2 levels from previous 2 trading days' last 30m bars (>= 15:00)
    bull_lvl = bear_lvl = None
    if not intraday_df.empty:
        tmp = intraday_df.copy()
        tmp["d"] = pd.to_datetime(tmp["Datetime"]).dt.date
        tmp["t"] = pd.to_datetime(tmp["Datetime"]).dt.time
        prev_days = sorted({d for d in tmp["d"] if d < now_ist.date()})[-2:]
        if len(prev_days) == 2:
            b1 = tmp[(tmp["d"] == prev_days[0]) & (tmp["t"] >= time(15, 0))]
            b2 = tmp[(tmp["d"] == prev_days[1]) & (tmp["t"] >= time(15, 0))]
            if not b1.empty and not b2.empty:
                bull_lvl = max(float(b1["High"].max()), float(b2["High"].max()))
                bear_lvl = min(float(b1["Low"].min()), float(b2["Low"].min()))

    dte_w = max((weekly_exp - now_ist.date()).days * 5.0 / 7.0, 0.5)
    dte_m = max((monthly_exp - now_ist.date()).days * 5.0 / 7.0, 1.0)
    q_w = _make_quote_fn(snap, weekly_exp, spot, vix, dte_w)
    q_m = _make_quote_fn(snap, monthly_exp, spot, vix, dte_m)

    l1, e1 = update_jsb1_for_tick(_load_pos(JSB1_POS), now_ist, spot, vix, monthly_exp, q_m)
    _save_pos(l1, JSB1_POS)
    l2, e2 = update_jsb2_for_tick(_load_pos(JSB2_POS), now_ist, spot, vix, vrp, weekly_exp, q_w)
    _save_pos(l2, JSB2_POS)
    l3, e3 = update_jsb3_for_tick(_load_pos(JSB3_POS), now_ist, spot, weekly_exp, q_w)
    _save_pos(l3, JSB3_POS)
    l4, e4 = update_jsb4_for_tick(_load_pos(JSB4_POS), now_ist, spot, bull_lvl, bear_lvl, weekly_exp, q_w)
    _save_pos(l4, JSB4_POS)
    l5, e5 = update_jsb5_for_tick(_load_pos(JSB5_POS), now_ist, spot, sma20, sma50, vix, vrp, weekly_exp, q_w)
    _save_pos(l5, JSB5_POS)

    return {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "feedSource": snap["feedSource"],
        "angelOneConnected": bool((snap.get("angelOneStatus") or {}).get("connected")),
        "market": {"spot": round(spot, 2), "vix": round(vix, 2), "vrp": vrp, "sma20": round(sma20, 2), "sma50": round(sma50, 2), "bullP1P2": bull_lvl, "bearP1P2": bear_lvl},
        "exitsCount": len(e1) + len(e2) + len(e3) + len(e4) + len(e5),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate_all_jsb_strategies(), indent=2))
