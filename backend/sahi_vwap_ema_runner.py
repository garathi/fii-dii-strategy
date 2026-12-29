"""Sahi HQ Intraday VWAP + Fresh 9/21 EMA Strategy Runner (Mod D & Mod E).

Runs two backtest-validated modifications of @Sahi_HQ's VWAP + 9/21 EMA strategy
(https://www.youtube.com/watch?v=Hwq7wsAHjZo) independently on 5m NIFTY + NSE
NIFTYBEES real-volume VWAP:

1. MOD_D (High-Conviction Daily Trend + Non-Expiry):
   - Skips weekly expiry days (no Tuesday expiry whipsaws).
   - Trades WITH prior day's Daily 20 EMA (CE if Spot > Daily20EMA, PE if < Daily20EMA).
2. MOD_E (Tight-VWAP All-Days):
   - Trades all NSE trading days when crossover occurs close to Session VWAP
     (|Spot - VWAP| / Spot <= 0.35%) so extended breakouts are avoided.

Shared Exit & Risk Rules (~Rs 9,700 avg / Rs 10,780 peak per 1-lot trade):
- Option: 2+ DTE weekly/monthly expiry closest to Rs 150 premium (65 qty)
- Stop-Loss: -20% | Target: +60% | Breakeven Lock: move SL to Cost +2% once >= +30%
- Hard Intraday Exit: 15:15 IST | VIX <= 24 | Entry Window: 09:15 - 14:15 IST
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import os
from pathlib import Path
from typing import Any, Optional
import zoneinfo

import numpy as np
import pandas as pd
import yfinance as yf

from dual_engine_runner import (
    LOT_SIZE,
    _angel_option_symbol,
    _bsm_price_and_delta,
    _iv_with_skew,
    _next_tuesday_expiry,
    estimate_2026_order_charges,
    fetch_market_snapshot_with_fallback,
)
from nse_calendar import is_nse_trading_day

BACKEND_DIR = Path(__file__).resolve().parent
STATE_FILE = BACKEND_DIR / "sahi_vwap_ema_state.json"
POSITIONS_FILE = BACKEND_DIR / "sahi_vwap_ema_positions.json"
IST = zoneinfo.ZoneInfo("Asia/Kolkata")

TARGET_PREM = 150.0
MIN_DTE = 2
SL_PCT = 0.20
TP_PCT = 0.60
BE_TRIGGER_PCT = 0.30
BE_LOCK_PCT = 0.02
MAX_VWAP_DIST_PCT = 0.35
VIX_MAX = 24.0


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def pick_2plus_dte_expiry(ref_date: date) -> date:
    exp = _next_tuesday_expiry(ref_date)
    while (exp - ref_date).days < MIN_DTE:
        exp = _next_tuesday_expiry(exp + timedelta(days=1))
    return exp


def pick_strike_near_premium(
    spot: float,
    expiry: date,
    now_d: date,
    atm_iv: float,
    opt_type: str,
    target_prem: float = TARGET_PREM,
) -> tuple[int, float]:
    dte_days = max(float((expiry - now_d).days), 1.0)
    t_years = dte_days / 252.0
    atm = int(round(spot / 50.0) * 50)
    best_k, best_px, best_diff = atm, target_prem, 1e9
    for off in range(-600, 650, 50):
        k = atm + off
        if k <= 0:
            continue
        iv = _iv_with_skew(atm_iv, spot, k, dte_days)
        px, _ = _bsm_price_and_delta(spot, k, t_years, iv, opt_type)
        diff = abs(px - target_prem)
        if diff < best_diff:
            best_diff, best_k, best_px = diff, k, px
    return best_k, float(best_px)


def _fetch_niftybees_5m_volumes() -> pd.DataFrame:
    """Fetch real NSE 5m NIFTYBEES volume for true intraday VWAP weighting."""
    try:
        df = yf.download("NIFTYBEES.NS", period="5d", interval="5m", progress=False, auto_adjust=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if df.empty:
            return pd.DataFrame()
        df = df.reset_index()
        dt_col = "Datetime" if "Datetime" in df.columns else "Date"
        dt = pd.to_datetime(df[dt_col])
        if dt.dt.tz is not None:
            dt = dt.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        df["Datetime"] = dt
        return df[["Datetime", "Volume"]].rename(columns={"Volume": "RealVol"})
    except Exception:
        return pd.DataFrame()


def compute_daily_ema20(daily_df: pd.DataFrame, today_d: date) -> Optional[float]:
    if daily_df is None or daily_df.empty:
        return None
    d_df = daily_df.dropna(subset=["Close"]).copy()
    d_df["DateOnly"] = pd.to_datetime(d_df["Date"]).dt.date
    prior = d_df[d_df["DateOnly"] < today_d].sort_values("DateOnly")
    if len(prior) < 5:
        return None
    ema20 = float(prior["Close"].astype(float).ewm(span=20, adjust=False).mean().iloc[-1])
    return round(ema20, 2)


def evaluate_sahi_signals(
    intraday_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    now_ist: datetime,
    vix: float,
    bees_vol_df: Optional[pd.DataFrame] = None,
) -> dict[str, Any]:
    """Evaluate Mod D and Mod E conditions from 5m NIFTY + real-volume VWAP + Daily 20 EMA."""
    td = now_ist.date()
    is_trading = is_nse_trading_day(td)
    exp_today = _next_tuesday_expiry(td) == td
    daily_ema20 = compute_daily_ema20(daily_df, td)

    if intraday_df is None or intraday_df.empty:
        return {
            "dailyEma20": daily_ema20,
            "isExpiryToday": exp_today,
            "vixBlocked": vix > VIX_MAX,
            "modD": {"signal": None, "technicalMatch": None, "status": "NO_MARKET_DATA"},
            "modE": {"signal": None, "technicalMatch": None, "status": "NO_MARKET_DATA"},
            "overlapConsensus": False,
        }

    bar_df = intraday_df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    bar_df["Datetime"] = pd.to_datetime(bar_df["Datetime"])
    if bar_df["Datetime"].dt.tz is not None:
        bar_df["Datetime"] = bar_df["Datetime"].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    bar_df = bar_df.sort_values("Datetime").drop_duplicates("Datetime").reset_index(drop=True)

    if bees_vol_df is not None and not bees_vol_df.empty:
        bdf = bees_vol_df.copy()
        bdf["Datetime"] = pd.to_datetime(bdf["Datetime"])
        bar_df = pd.merge(bar_df, bdf[["Datetime", "RealVol"]], on="Datetime", how="left")
    if "RealVol" not in bar_df.columns:
        bar_df["RealVol"] = bar_df["Volume"] if "Volume" in bar_df.columns else 1.0
    bar_df["RealVol"] = pd.to_numeric(bar_df["RealVol"], errors="coerce").fillna(1.0).clip(lower=1.0)

    bar_df["DateOnly"] = bar_df["Datetime"].dt.date
    bar_df["Typ"] = (bar_df["High"].astype(float) + bar_df["Low"].astype(float) + bar_df["Close"].astype(float)) / 3.0
    bar_df["PV"] = bar_df["Typ"] * bar_df["RealVol"]
    bar_df["VWAP"] = bar_df.groupby("DateOnly")["PV"].cumsum() / bar_df.groupby("DateOnly")["RealVol"].cumsum()
    bar_df["EMA9"] = bar_df["Close"].astype(float).ewm(span=9, adjust=False).mean()
    bar_df["EMA21"] = bar_df["Close"].astype(float).ewm(span=21, adjust=False).mean()

    today_bars = bar_df[bar_df["DateOnly"] == td].reset_index(drop=True)
    ref_bars = today_bars if not today_bars.empty else bar_df[bar_df["DateOnly"] == bar_df["DateOnly"].iloc[-1]].reset_index(drop=True)

    cur = ref_bars.iloc[-1]
    prv = ref_bars.iloc[-2] if len(ref_bars) >= 2 else cur
    spot = round(float(cur["Close"]), 2)
    vwap = round(float(cur["VWAP"]), 2)
    vwap_dist_pct = round(abs(spot - vwap) / max(spot, 1.0) * 100.0, 2)
    e9 = round(float(cur["EMA9"]), 2)
    e21 = round(float(cur["EMA21"]), 2)
    e9_prv = float(prv["EMA9"])
    e21_prv = float(prv["EMA21"])

    cross_bull = (e9_prv <= e21_prv) and (e9 > e21) and (spot > vwap)
    cross_bear = (e9_prv >= e21_prv) and (e9 < e21) and (spot < vwap)
    raw_dir = "CE" if cross_bull else ("PE" if cross_bear else None)

    in_window = is_trading and (not today_bars.empty) and (time(9, 15) <= now_ist.time() <= time(14, 15))
    vix_blocked = vix > VIX_MAX

    # MOD_D rules: fresh 9/21 + VWAP + Daily 20 EMA align + non-expiry day
    d_match = None
    if raw_dir == "CE" and (not exp_today) and (daily_ema20 is None or spot > daily_ema20):
        d_match = "CE"
    elif raw_dir == "PE" and (not exp_today) and (daily_ema20 is None or spot < daily_ema20):
        d_match = "PE"

    if vix_blocked:
        d_status = f"BLOCKED_VIX ({vix:.2f}% > {VIX_MAX}%)"
    elif exp_today:
        d_status = "SKIPPED_EXPIRY_DAY (Mod D skips weekly expiry)"
    elif not is_trading or today_bars.empty:
        d_status = "MARKET_CLOSED"
    elif d_match and in_window:
        d_status = f"TRIGGERED_{d_match} (9/21 Cross + VWAP + Daily 20EMA)"
    else:
        bias = "BULL (> Daily20EMA)" if (daily_ema20 is None or spot > daily_ema20) else "BEAR (< Daily20EMA)"
        d_status = f"WATCHING ({bias} • 9EMA {e9} / 21EMA {e21})"

    # MOD_E rules: fresh 9/21 + VWAP + |Spot - VWAP| <= 0.35% (all trading days)
    e_match = raw_dir if (raw_dir is not None and vwap_dist_pct <= MAX_VWAP_DIST_PCT) else None
    if vix_blocked:
        e_status = f"BLOCKED_VIX ({vix:.2f}% > {VIX_MAX}%)"
    elif not is_trading or today_bars.empty:
        e_status = "MARKET_CLOSED"
    elif e_match and in_window:
        e_status = f"TRIGGERED_{e_match} (9/21 Cross within {vwap_dist_pct:.2f}% of VWAP)"
    elif raw_dir and vwap_dist_pct > MAX_VWAP_DIST_PCT:
        e_status = f"REJECTED_EXTENDED ({vwap_dist_pct:.2f}% > {MAX_VWAP_DIST_PCT}% VWAP cap)"
    else:
        e_status = f"WATCHING (VWAP Dist {vwap_dist_pct:.2f}% / cap {MAX_VWAP_DIST_PCT}%)"

    sig_d = d_match if (in_window and not vix_blocked) else None
    sig_e = e_match if (in_window and not vix_blocked) else None

    return {
        "spot": spot,
        "vwap": vwap,
        "vwapDistPct": vwap_dist_pct,
        "ema9": e9,
        "ema21": e21,
        "dailyEma20": daily_ema20,
        "isExpiryToday": exp_today,
        "vixBlocked": vix_blocked,
        "inEntryWindow": in_window,
        "rawCrossDir": raw_dir,
        "overlapConsensus": bool(d_match and e_match and d_match == e_match),
        "modD": {
            "code": "MOD_D",
            "name": "Mod D (Daily 20EMA + Non-Expiry)",
            "signal": sig_d,
            "technicalMatch": d_match,
            "status": d_status,
            "dailyTrendOk": True if daily_ema20 is None else ((spot > daily_ema20) if raw_dir == "CE" else (spot < daily_ema20 if raw_dir == "PE" else None)),
            "skipExpiryOk": not exp_today,
        },
        "modE": {
            "code": "MOD_E",
            "name": "Mod E (VWAP <= 0.35% All-Days)",
            "signal": sig_e,
            "technicalMatch": e_match,
            "status": e_status,
            "vwapCapOk": vwap_dist_pct <= MAX_VWAP_DIST_PCT,
        },
    }


def _load_positions(path: Path = POSITIONS_FILE) -> dict[str, Any]:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("trades"), list):
                return data
        except Exception:
            pass
    return {"updatedAt": None, "trades": []}


def _summarize_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    open_t = [t for t in trades if t.get("status") == "OPEN"]
    closed_t = [t for t in trades if t.get("status") != "OPEN"]
    wins = sum(1 for t in closed_t if float(t.get("netPnl") or 0.0) > 0)
    realized_net = round(sum(float(t.get("netPnl") or 0.0) for t in closed_t), 2)
    unrealized_net = round(sum(float(t.get("netPnl") or 0.0) for t in open_t), 2)
    total_chg = round(sum(float(t.get("charges") or 0.0) for t in trades), 2)
    return {
        "totalTrades": len(trades),
        "openTrades": len(open_t),
        "closedTrades": len(closed_t),
        "wins": wins,
        "losses": len(closed_t) - wins,
        "winRatePct": round((wins / len(closed_t)) * 100.0, 1) if closed_t else 0.0,
        "realizedNetPnl": realized_net,
        "unrealizedNetPnl": unrealized_net,
        "totalNetPnl": round(realized_net + unrealized_net, 2),
        "totalCharges": total_chg,
    }


def update_sahi_positions_lifecycle(
    sig_pack: dict[str, Any],
    now_ist: datetime,
    quote_fn: Any,
    positions_path: Path = POSITIONS_FILE,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Advance OPEN Mod D / Mod E positions independently and log new entries with locked buyPrice."""
    ledger = _load_positions(positions_path)
    trades: list[dict[str, Any]] = list(ledger.get("trades") or [])
    td_str = now_ist.date().isoformat()
    now_str = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    new_events: list[dict[str, Any]] = []

    for t in trades:
        if t.get("status") != "OPEN":
            t.setdefault("buyPrice", round(float(t.get("entryPrice") or 0.0), 2))
            t.setdefault("buyValue", round(float(t.get("capitalDeployed") or (float(t["buyPrice"]) * int(t.get("qty") or 0))), 2))
            t.setdefault("currentValue", round(float(t.get("exitPrice") or t.get("currentPrice") or 0.0) * int(t.get("qty") or 0), 2))
            t["unrealizedPnl"] = 0.0
            t["realizedPnl"] = round(float(t.get("netPnl") or 0.0), 2)
            continue

        cur_ltp, _ = quote_fn(t["expiryDate"], int(t["strike"]), t["optType"])
        if cur_ltp is None or float(cur_ltp) <= 0:
            continue
        cur_ltp = float(cur_ltp)
        qty = int(t["qty"])
        entry_px = float(t["entryPrice"])
        peak_px = max(float(t.get("peakPrice") or entry_px), cur_ltp)
        t["peakPrice"] = round(peak_px, 2)

        # +30% -> Lock SL at Cost +2%
        sl_px = float(t["stopLoss"])
        if peak_px >= entry_px * (1.0 + BE_TRIGGER_PCT):
            be_sl = round(entry_px * (1.0 + BE_LOCK_PCT), 2)
            if be_sl > sl_px:
                sl_px = be_sl
                t["stopLoss"] = be_sl
                t["breakevenLocked"] = True

        tp_px = float(t["targetPrice"])
        entry_day = str(t["entryTime"])[:10]

        exit_status = None
        exit_px = cur_ltp
        exit_reason = None
        if cur_ltp <= sl_px:
            if t.get("breakevenLocked"):
                exit_status, exit_px, exit_reason = "BE_STOP", cur_ltp, "Breakeven (+2%) Stop Hit after +30% Run"
            else:
                exit_status, exit_px, exit_reason = "SL_HIT", cur_ltp, "Option -20% Stop-Loss Hit"
        elif cur_ltp >= tp_px:
            exit_status, exit_px, exit_reason = "TARGET_HIT", cur_ltp, "Option +60% Target Hit"
        elif now_ist.time() >= time(15, 15) or entry_day < td_str:
            exit_status, exit_px, exit_reason = "EOD_EXIT", cur_ltp, "Intraday 15:15 IST Exit"

        c_ent = float(t.get("entryCharges") or estimate_2026_order_charges(entry_px, qty, "BUY"))
        c_ex = estimate_2026_order_charges(exit_px, qty, "SELL")
        gross = round((exit_px - entry_px) * qty, 2)
        chg = round(c_ent + c_ex, 2)
        net = round(gross - chg, 2)
        ret_pct = round((net / max(entry_px * qty, 1.0)) * 100.0, 2)

        t["side"] = t.get("side") or "BUY"
        t["buyPrice"] = round(entry_px, 2)
        t["buyValue"] = round(entry_px * qty, 2)
        t["currentPrice"] = round(cur_ltp, 2)
        t["currentValue"] = round(cur_ltp * qty, 2)
        t["grossPnl"] = gross
        t["charges"] = chg
        t["netPnl"] = net
        t["returnPct"] = ret_pct

        if exit_status is not None:
            t["status"] = exit_status
            t["exitPrice"] = round(exit_px, 2)
            t["exitTime"] = now_str
            t["exitReason"] = exit_reason
            t["unrealizedPnl"] = 0.0
            t["realizedPnl"] = net
            new_events.append({"event": "EXIT", **t})
        else:
            t["unrealizedPnl"] = net
            t["realizedPnl"] = 0.0

    # Evaluate new entries independently for MOD_D and MOD_E (max 2 trades/day per strategy, 1 open at a time per strategy)
    is_overlap_now = bool(sig_pack.get("overlapConsensus"))
    for strat_key, strat_code in (("modD", "MOD_D"), ("modE", "MOD_E")):
        sub_sig = sig_pack.get(strat_key) or {}
        opt_t = sub_sig.get("signal")
        if opt_t not in ("CE", "PE"):
            continue
        has_open_s = any(t.get("strategyCode") == strat_code and t.get("status") == "OPEN" for t in trades)
        today_count_s = sum(1 for t in trades if t.get("strategyCode") == strat_code and str(t.get("entryTime") or "").startswith(td_str))
        if has_open_s or today_count_s >= 2:
            continue

        expiry = pick_2plus_dte_expiry(now_ist.date())
        strike, _ = quote_fn(expiry.isoformat(), 0, opt_t, pick_strike=True)
        entry_px, src = quote_fn(expiry.isoformat(), strike, opt_t)
        if entry_px is None or float(entry_px) <= 0:
            continue
        entry_px = float(entry_px)
        qty = LOT_SIZE
        c_ent = estimate_2026_order_charges(entry_px, qty, "BUY")
        c_est_ex = estimate_2026_order_charges(entry_px, qty, "SELL")
        est_chg = round(c_ent + c_est_ex, 2)

        new_t: dict[str, Any] = {
            "tradeId": f"{strat_code}-{now_ist.strftime('%Y%m%d-%H%M')}-{opt_t}",
            "strategyCode": strat_code,
            "strategyName": sub_sig.get("name", strat_code),
            "isOverlapConsensus": is_overlap_now,
            "side": "BUY",
            "symbol": _angel_option_symbol(expiry, strike, opt_t),
            "optType": opt_t,
            "expiryDate": expiry.isoformat(),
            "strike": int(strike),
            "qty": qty,
            "priceSource": src,
            "status": "OPEN",
            "entryTime": now_str,
            "entrySpot": sig_pack.get("spot"),
            "entryPrice": round(entry_px, 2),
            "buyPrice": round(entry_px, 2),
            "buyValue": round(entry_px * qty, 2),
            "currentPrice": round(entry_px, 2),
            "currentValue": round(entry_px * qty, 2),
            "peakPrice": round(entry_px, 2),
            "stopLoss": round(entry_px * (1.0 - SL_PCT), 2),
            "targetPrice": round(entry_px * (1.0 + TP_PCT), 2),
            "breakevenLocked": False,
            "capitalDeployed": round(entry_px * qty, 2),
            "entryCharges": c_ent,
            "charges": est_chg,
            "grossPnl": 0.0,
            "netPnl": round(-est_chg, 2),
            "unrealizedPnl": round(-est_chg, 2),
            "realizedPnl": 0.0,
            "returnPct": round((-est_chg / max(entry_px * qty, 1.0)) * 100.0, 2),
            "exitPrice": None,
            "exitTime": None,
            "exitReason": None,
            "reason": f"Sahi {strat_code}: 9/21 EMA {opt_t} cross + VWAP ({sig_pack.get('vwapDistPct')}% dist)" + (" [A+ OVERLAP]" if is_overlap_now else ""),
        }
        trades.insert(0, new_t)
        new_events.append({"event": "ENTRY", **new_t})

    trades.sort(key=lambda x: str(x.get("entryTime") or ""), reverse=True)
    updated_ledger = {"updatedAt": now_str, "trades": trades[:160]}
    _atomic_write_json(positions_path, updated_ledger)

    d_trades = [t for t in updated_ledger["trades"] if t.get("strategyCode") == "MOD_D"]
    e_trades = [t for t in updated_ledger["trades"] if t.get("strategyCode") == "MOD_E"]
    summaries = {
        "combined": _summarize_trades(updated_ledger["trades"]),
        "modD": _summarize_trades(d_trades),
        "modE": _summarize_trades(e_trades),
    }
    return updated_ledger, summaries, new_events


def evaluate_sahi_vwap_ema(
    out_path: Path = STATE_FILE,
    positions_path: Path = POSITIONS_FILE,
) -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot = float(snap["spot"])
    vix = float(snap["vix"])
    now_ist: datetime = snap["nowIst"]
    daily_df: pd.DataFrame = snap["dailyNifty"]
    intraday_df: pd.DataFrame = snap["intraday5m"]
    angel = snap.get("angelClient")
    nse_by_exp: dict[tuple[str, int, str], float] = snap.get("nseOptionLtpsByExpiry") or {}
    nse_ltps: dict[tuple[int, str], float] = snap.get("nseOptionLtps") or {}
    atm_iv = max(vix / 100.0, 0.08)
    live_src = "UPSTOX_API_V2_LIVE" if snap.get("feedSource") == "UPSTOX_API_V2_LIVE" else "BSM_LIVE_SPOT"
    bees_df = _fetch_niftybees_5m_volumes()

    def _quote(exp_iso: str, strike: int, opt_t: str, pick_strike: bool = False) -> tuple[Any, str]:
        exp_d = date.fromisoformat(exp_iso)
        if pick_strike:
            k, _ = pick_strike_near_premium(spot, exp_d, now_ist.date(), atm_iv, opt_t, TARGET_PREM)
            return k, "PICKED"
        sym = _angel_option_symbol(exp_d, strike, opt_t)
        if angel is not None:
            px = angel.fetch_option_ltp(sym)
            if px is not None:
                return float(px), "LIVE_ANGELONE"
        if (exp_iso, int(strike), opt_t) in nse_by_exp:
            return float(nse_by_exp[(exp_iso, int(strike), opt_t)]), live_src
        if (int(strike), opt_t) in nse_ltps:
            return float(nse_ltps[(int(strike), opt_t)]), live_src
        dte = max(float((exp_d - now_ist.date()).days), 0.25)
        iv = _iv_with_skew(atm_iv, spot, strike, dte)
        px, _ = _bsm_price_and_delta(spot, strike, dte / 252.0, iv, opt_t)
        return float(px), "BSM_FROM_LIVE_SPOT_VIX"

    sig_pack = evaluate_sahi_signals(intraday_df, daily_df, now_ist, vix, bees_vol_df=bees_df)
    ledger, summaries, new_events = update_sahi_positions_lifecycle(sig_pack, now_ist, _quote, positions_path=positions_path)

    next_exp = pick_2plus_dte_expiry(now_ist.date())
    pk_ce, _ = pick_strike_near_premium(spot, next_exp, now_ist.date(), atm_iv, "CE", TARGET_PREM)
    ce_px, prev_src = _quote(next_exp.isoformat(), pk_ce, "CE")
    pk_pe, _ = pick_strike_near_premium(spot, next_exp, now_ist.date(), atm_iv, "PE", TARGET_PREM)
    pe_px, _ = _quote(next_exp.isoformat(), pk_pe, "PE")

    output = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "feedSource": snap.get("feedSource", "YAHOO_FALLBACK"),
        "vwapSource": "NIFTYBEES_REAL_VOL" if not bees_df.empty else "EQUAL_BAR_VOL",
        "spot": round(spot, 2),
        "vix": round(vix, 2),
        "strategyMeta": {
            "sourceUrl": "https://www.youtube.com/watch?v=Hwq7wsAHjZo",
            "lotSize": LOT_SIZE,
            "marginPerLot": 10000,
            "rules": {
                "modD": "9/21 EMA Fresh Cross + Session VWAP + Daily 20 EMA Align + Skip Expiry Day (2+ DTE ~Rs 150)",
                "modE": "9/21 EMA Fresh Cross + Within 0.35% of Session VWAP + All Trading Days (2+ DTE ~Rs 150)",
                "exit": "-20% SL | +30% -> Lock SL at Cost (+2%) | +60% Target | 15:15 IST Intraday Square-Off",
            },
        },
        "signals": sig_pack,
        "previewContracts": {
            "expiry": next_exp.isoformat(),
            "dteDays": (next_exp - now_ist.date()).days,
            "source": prev_src,
            "ce": {"symbol": _angel_option_symbol(next_exp, pk_ce, "CE"), "strike": pk_ce, "ltp": round(ce_px, 2), "costPerLot": round(ce_px * LOT_SIZE, 0)},
            "pe": {"symbol": _angel_option_symbol(next_exp, pk_pe, "PE"), "strike": pk_pe, "ltp": round(pe_px, 2), "costPerLot": round(pe_px * LOT_SIZE, 0)},
        },
        "summary": summaries,
        "newEvents": new_events,
        "trades": ledger["trades"][:80],
    }
    _atomic_write_json(out_path, output)
    return output


if __name__ == "__main__":
    res = evaluate_sahi_vwap_ema()
    print(json.dumps({
        "updatedAt": res["updatedAt"],
        "spot": res["spot"],
        "modD": res["signals"]["modD"]["status"],
        "modE": res["signals"]["modE"]["status"],
        "summary": res["summary"]["combined"],
    }, indent=2))
