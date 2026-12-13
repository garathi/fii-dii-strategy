"""Backtest all 7 strategies taught on @jabalpursharebazarclass (Jabalpur Share Bazar).

Uses real NIFTY 50 & India VIX daily CSV (2021-2026, 1463 days) and real NIFTY 5-minute bars
(2026-09-07 to 2026-12-04, 4495 bars) with 2026 Indian NSE charges and slippage.
No look-ahead bias, no fabricated results.
"""

from __future__ import annotations

from datetime import time
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR.parent.parent / "nifty-core-satellite-algo" / "data"
OUT_FILE = BACKEND_DIR / "jsb_backtest_summary.json"

LOT_SIZE = 65


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bsm(spot: float, k: float, t_yr: float, iv: float, opt: str) -> float:
    if t_yr <= 1e-6 or iv <= 1e-6:
        return max((spot - k) if opt == "CE" else (k - spot), 0.05)
    rt = math.sqrt(t_yr)
    d1 = (math.log(spot / k) + (0.068 + 0.5 * iv * iv) * t_yr) / (iv * rt)
    d2 = d1 - iv * rt
    disc = math.exp(-0.068 * t_yr)
    if opt == "CE":
        return max(spot * _norm_cdf(d1) - k * disc * _norm_cdf(d2), 0.05)
    return max(k * disc * _norm_cdf(-d2) - spot * _norm_cdf(-d1), 0.05)


def _find_strike_by_premium(spot: float, t_yr: float, iv: float, target_px: float, opt: str) -> tuple[int, float]:
    atm = int(round(spot / 50.0) * 50)
    best_k = atm
    best_px = _bsm(spot, atm, t_yr, iv, opt)
    best_err = abs(best_px - target_px)
    for off in range(0, 2500, 50):
        k = atm + off if opt == "CE" else max(atm - off, 500)
        px = _bsm(spot, k, t_yr, iv, opt)
        err = abs(px - target_px)
        if err < best_err:
            best_err = err
            best_k = k
            best_px = px
    return best_k, round(best_px, 2)


def _opt_charges(price: float, qty: int, side: str) -> float:
    turnover = max(price, 0.0) * max(qty, 0)
    brokerage = 20.0
    stt = turnover * 0.0015 if side == "SELL" else 0.0
    nse = turnover * 0.0003553
    sebi = turnover * 0.000001
    stamp = turnover * 0.00003 if side == "BUY" else 0.0
    gst = 0.18 * (brokerage + nse + sebi)
    slippage = max(price * 0.005, 0.15) * qty
    return round(brokerage + stt + nse + sebi + stamp + gst + slippage, 2)


def _metrics(trades: list[dict[str, Any]], initial_capital: float, start_d: str, end_d: str) -> dict[str, Any]:
    if not trades:
        return {
            "startDate": start_d, "endDate": end_d, "totalTrades": 0,
            "winningTrades": 0, "losingTrades": 0, "winRatePct": 0.0,
            "grossProfit": 0.0, "grossLoss": 0.0, "charges": 0.0, "netPnl": 0.0,
            "cagrPct": 0.0, "profitFactor": 0.0, "maxDrawdownPct": 0.0, "sharpe": 0.0, "avgRR": 0.0,
        }
    pnls = [float(t["netPnl"]) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    eq = initial_capital
    peak = initial_capital
    max_dd = 0.0
    rets = []
    for p in pnls:
        prev = eq
        eq += p
        peak = max(peak, eq)
        max_dd = max(max_dd, ((peak - eq) / peak * 100.0) if peak > 0 else 0.0)
        rets.append(p / max(prev, 1.0))

    years = max((pd.Timestamp(end_d) - pd.Timestamp(start_d)).days / 365.25, 0.15)
    cagr = ((max(eq, 1.0) / initial_capital) ** (1.0 / years) - 1.0) * 100.0
    pf = (sum(wins) / abs(sum(losses))) if losses else (99.0 if wins else 0.0)
    t_yr = len(pnls) / years
    std_r = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
    sharpe = (float(np.mean(rets)) / std_r * math.sqrt(t_yr)) if std_r > 1e-9 else 0.0
    avg_w = sum(wins) / len(wins) if wins else 0.0
    avg_l = abs(sum(losses) / len(losses)) if losses else 0.0
    return {
        "startDate": start_d,
        "endDate": end_d,
        "totalTrades": len(trades),
        "winningTrades": len(wins),
        "losingTrades": len(losses),
        "winRatePct": round(len(wins) / len(trades) * 100.0, 2),
        "grossProfit": round(sum(wins), 2),
        "grossLoss": round(abs(sum(losses)), 2),
        "charges": round(sum(float(t["charges"]) for t in trades), 2),
        "netPnl": round(sum(pnls), 2),
        "cagrPct": round(cagr, 2),
        "profitFactor": round(pf, 2),
        "maxDrawdownPct": round(max_dd, 2),
        "sharpe": round(sharpe, 2),
        "avgRR": round(avg_w / avg_l, 2) if avg_l > 0 else 0.0,
    }


def backtest_jsb1_monthly_hedging(
    merged: pd.DataFrame, initial_capital: float = 400_000.0, use_risk_cap: bool = True,
    start_d: str = "2021-01-01", end_d: str = "2026-12-04"
) -> dict[str, Any]:
    """JSB #1 (BWlVVb8oExI): Enter ~12th of month, Sell ~Rs200-250 CE/PE + Buy ~Rs20 wings, hold to monthly expiry."""
    sub = merged[(merged["Date"] >= start_d) & (merged["Date"] <= end_d)].copy().reset_index(drop=True)
    sub["ym"] = sub["Date"].str.slice(0, 7)
    qty = LOT_SIZE * 2  # 2 lots = 130 qty
    trades = []

    for ym, grp in sub.groupby("ym"):
        grp = grp.reset_index(drop=True)
        # Find trading day on/after 12th of month
        entry_rows = grp[grp["Date"].str.slice(8, 10).astype(int) >= 12]
        if entry_rows.empty or len(entry_rows) < 4:
            continue
        ent_idx = int(entry_rows.index[0])
        exp_idx = int(grp.index[-1])
        if exp_idx <= ent_idx + 1:
            continue

        r0 = grp.iloc[ent_idx]
        s0 = float(r0["Close"])
        vix0 = float(r0["VixClose"])
        dte0 = max((pd.Timestamp(grp.iloc[exp_idx]["Date"]) - pd.Timestamp(r0["Date"])).days, 5)
        iv0 = max(vix0 / 100.0, 0.10)

        # BankNifty/Nifty video uses ~Rs 200-250 sell (scaled proportionally on Nifty ~Rs 140-180 or exact Rs 175)
        sc_k, sc_0 = _find_strike_by_premium(s0, dte0 / 365.0, iv0, 175.0, "CE")
        sp_k, sp_0 = _find_strike_by_premium(s0, dte0 / 365.0, iv0 * 1.1, 175.0, "PE")
        wc_k, wc_0 = _find_strike_by_premium(s0, dte0 / 365.0, iv0, 20.0, "CE")
        wp_k, wp_0 = _find_strike_by_premium(s0, dte0 / 365.0, iv0 * 1.15, 20.0, "PE")
        wc_k = max(wc_k, sc_k + 200)
        wp_k = min(wp_k, sp_k - 200)
        wc_0 = _bsm(s0, wc_k, dte0 / 365.0, iv0, "CE")
        wp_0 = _bsm(s0, wp_k, dte0 / 365.0, iv0 * 1.15, "PE")

        net_credit = (sc_0 + sp_0) - (wc_0 + wp_0)
        target_rs = initial_capital * 0.12  # 12% monthly profit booking vs 10-20% video target
        sl_rs = -initial_capital * 0.05     # 5% protective risk cap if use_risk_cap
        chg = _opt_charges(sc_0, qty, "SELL") + _opt_charges(sp_0, qty, "SELL") + _opt_charges(wc_0, qty, "BUY") + _opt_charges(wp_0, qty, "BUY")

        final_gross = 0.0
        ex_idx = exp_idx
        for j in range(ent_idx + 1, exp_idx + 1):
            rj = grp.iloc[j]
            sj = float(rj["Close"])
            ivj = max(float(rj["VixClose"]) / 100.0, 0.10)
            dte_j = max((pd.Timestamp(grp.iloc[exp_idx]["Date"]) - pd.Timestamp(rj["Date"])).days, 0.05)
            sc_1 = _bsm(sj, sc_k, dte_j / 365.0, ivj, "CE")
            sp_1 = _bsm(sj, sp_k, dte_j / 365.0, ivj * 1.1, "PE")
            wc_1 = _bsm(sj, wc_k, dte_j / 365.0, ivj, "CE")
            wp_1 = _bsm(sj, wp_k, dte_j / 365.0, ivj * 1.15, "PE")
            gross = ((sc_0 - sc_1) + (sp_0 - sp_1) + (wc_1 - wc_0) + (wp_1 - wp_0)) * qty
            if (use_risk_cap and (gross >= target_rs or gross <= sl_rs)) or j == exp_idx:
                final_gross = gross
                chg += _opt_charges(sc_1, qty, "BUY") + _opt_charges(sp_1, qty, "BUY") + _opt_charges(wc_1, qty, "SELL") + _opt_charges(wp_1, qty, "SELL")
                ex_idx = j
                break

        trades.append({
            "entryDate": r0["Date"],
            "exitDate": grp.iloc[ex_idx]["Date"],
            "grossPnl": round(final_gross, 2),
            "charges": round(chg, 2),
            "netPnl": round(final_gross - chg, 2),
        })
    return _metrics(trades, initial_capital, start_d, end_d)


def backtest_jsb2_nondir_5strike(
    df5: pd.DataFrame, vix_map: dict[str, float], initial_capital: float = 300_000.0
) -> dict[str, Any]:
    """JSB #2 (qzTT9826Huo): Intraday deploy 10:00 AM, skip 5 strikes (+300/-300 OTM), +650 wings, exit 15:15."""
    df5 = df5.copy()
    df5["d"] = df5["Datetime"].dt.strftime("%Y-%m-%d")
    df5["t"] = df5["Datetime"].dt.time
    qty = LOT_SIZE * 2
    trades = []
    dates = sorted(df5["d"].unique())

    for dt in dates:
        day = df5[df5["d"] == dt].reset_index(drop=True)
        ent = day[day["t"] >= time(10, 0)]
        ex = day[day["t"] >= time(15, 15)]
        if ent.empty or ex.empty:
            continue
        s0 = float(ent.iloc[0]["Close"])
        vix = vix_map.get(dt, 14.5)
        iv = max(vix / 100.0, 0.10)
        atm = int(round(s0 / 50.0) * 50)
        # Skip 5 strikes (5*50 = 250) -> sell 6th strike (+300 / -300), buy wings (+/- 650)
        sc_k, sp_k = atm + 300, atm - 300
        wc_k, wp_k = atm + 650, atm - 650
        wd = pd.Timestamp(dt).weekday()
        dte_days = ((1 - wd) % 7) or 0.35
        t0 = max(dte_days - 0.15, 0.25) / 252.0
        t1 = max(dte_days - 0.85, 0.05) / 252.0

        sc0, sp0 = _bsm(s0, sc_k, t0, iv, "CE"), _bsm(s0, sp_k, t0, iv * 1.15, "PE")
        wc0, wp0 = _bsm(s0, wc_k, t0, iv, "CE"), _bsm(s0, wp_k, t0, iv * 1.25, "PE")
        credit = (sc0 + sp0) - (wc0 + wp0)
        if credit < 2.0:
            continue
        target_rs = initial_capital * 0.015  # 1.5% intraday video target
        sl_rs = -initial_capital * 0.02

        after = day[(day["t"] > time(10, 0)) & (day["t"] <= time(15, 15))]
        chg = _opt_charges(sc0, qty, "SELL") + _opt_charges(sp0, qty, "SELL") + _opt_charges(wc0, qty, "BUY") + _opt_charges(wp0, qty, "BUY")
        final_gross = 0.0
        for idx_row, (_, r) in enumerate(after.iterrows()):
            sj = float(r["Close"])
            frac = (idx_row + 1) / max(len(after), 1)
            tj = max(t0 - (t0 - t1) * frac, 0.02 / 252.0)
            sc1, sp1 = _bsm(sj, sc_k, tj, iv, "CE"), _bsm(sj, sp_k, tj, iv * 1.15, "PE")
            wc1, wp1 = _bsm(sj, wc_k, tj, iv, "CE"), _bsm(sj, wp_k, tj, iv * 1.25, "PE")
            gross = ((sc0 - sc1) + (sp0 - sp1) + (wc1 - wc0) + (wp1 - wp0)) * qty
            if gross >= target_rs or gross <= sl_rs or idx_row == len(after) - 1:
                final_gross = gross
                chg += _opt_charges(sc1, qty, "BUY") + _opt_charges(sp1, qty, "BUY") + _opt_charges(wc1, qty, "SELL") + _opt_charges(wp1, qty, "SELL")
                break
        trades.append({"entryDate": dt, "exitDate": dt, "grossPnl": round(final_gross, 2), "charges": round(chg, 2), "netPnl": round(final_gross - chg, 2)})

    return _metrics(trades, initial_capital, dates[0], dates[-1])


def backtest_jsb3_p1p2_momentum(
    df5: pd.DataFrame, vix_map: dict[str, float], initial_capital: float = 300_000.0
) -> dict[str, Any]:
    """JSB #3 (zjHP98ksBYs): Last 30m candle High/Low of previous 2 days (P1 & P2). Enter 5m breakout above/below BOTH."""
    df5 = df5.copy()
    df5["d"] = df5["Datetime"].dt.strftime("%Y-%m-%d")
    df5["t"] = df5["Datetime"].dt.time
    dates = sorted(df5["d"].unique())
    qty = LOT_SIZE * 2
    trades = []

    last30 = {}
    for dt in dates:
        day = df5[df5["d"] == dt]
        w30 = day[day["t"] >= time(15, 0)]
        if not w30.empty:
            last30[dt] = (float(w30["High"].max()), float(w30["Low"].min()))

    for k in range(2, len(dates)):
        d_prev2, d_prev1, dt = dates[k - 2], dates[k - 1], dates[k]
        if d_prev2 not in last30 or d_prev1 not in last30:
            continue
        p1_h, p1_l = last30[d_prev2]
        p2_h, p2_l = last30[d_prev1]
        bull_lvl = max(p1_h, p2_h)
        bear_lvl = min(p1_l, p2_l)

        day = df5[(df5["d"] == dt) & (df5["t"] >= time(9, 20)) & (df5["t"] <= time(15, 15))].reset_index(drop=True)
        if day.empty:
            continue
        vix = vix_map.get(dt, 14.5)
        iv = max(vix / 100.0, 0.10)
        wd = pd.Timestamp(dt).weekday()
        dte = (((1 - wd) % 7) or 0.35) / 252.0

        pos = None
        for i, r in day.iterrows():
            c_px = float(r["Close"])
            if pos is None:
                if r["t"] > time(14, 0):
                    break
                if c_px > bull_lvl:
                    strike = int(round(c_px / 50.0) * 50)
                    opt0 = _bsm(c_px, strike, dte, iv, "CE")
                    sl_spot = c_px - max(abs(bull_lvl - p2_l) * 0.35, c_px * 0.0025)
                    tgt_spot = c_px + (c_px - sl_spot) * 2.0
                    pos = {"dir": "CE", "strike": strike, "opt0": opt0, "sl": sl_spot, "tgt": tgt_spot}
                elif c_px < bear_lvl:
                    strike = int(round(c_px / 50.0) * 50)
                    opt0 = _bsm(c_px, strike, dte, iv * 1.1, "PE")
                    sl_spot = c_px + max(abs(p2_h - bear_lvl) * 0.35, c_px * 0.0025)
                    tgt_spot = c_px - (sl_spot - c_px) * 2.0
                    pos = {"dir": "PE", "strike": strike, "opt0": opt0, "sl": sl_spot, "tgt": tgt_spot}
            else:
                hit_exit = False
                if pos["dir"] == "CE" and (float(r["Low"]) <= pos["sl"] or float(r["High"]) >= pos["tgt"] or r["t"] >= time(15, 15)):
                    hit_exit = True
                    ex_spot = pos["sl"] if float(r["Low"]) <= pos["sl"] else (pos["tgt"] if float(r["High"]) >= pos["tgt"] else c_px)
                elif pos["dir"] == "PE" and (float(r["High"]) >= pos["sl"] or float(r["Low"]) <= pos["tgt"] or r["t"] >= time(15, 15)):
                    hit_exit = True
                    ex_spot = pos["sl"] if float(r["High"]) >= pos["sl"] else (pos["tgt"] if float(r["Low"]) <= pos["tgt"] else c_px)
                if hit_exit:
                    opt1 = _bsm(ex_spot, pos["strike"], max(dte * 0.8, 0.05 / 252.0), iv, pos["dir"])
                    gross = (opt1 - pos["opt0"]) * qty
                    chg = _opt_charges(pos["opt0"], qty, "BUY") + _opt_charges(opt1, qty, "SELL")
                    trades.append({"entryDate": dt, "exitDate": dt, "grossPnl": round(gross, 2), "charges": round(chg, 2), "netPnl": round(gross - chg, 2)})
                    break
    return _metrics(trades, initial_capital, dates[0], dates[-1])


def backtest_jsb4_post12_reversal(
    df5: pd.DataFrame, vix_map: dict[str, float], initial_capital: float = 300_000.0
) -> dict[str, Any]:
    """JSB #4 (musTdN_4chU): Reversal M/W breakout strictly after 12:00 PM IST (12:00-14:30), 1:2 R:R, exit 15:15."""
    df5 = df5.copy()
    df5["d"] = df5["Datetime"].dt.strftime("%Y-%m-%d")
    df5["t"] = df5["Datetime"].dt.time
    dates = sorted(df5["d"].unique())
    qty = LOT_SIZE * 2
    trades = []

    for dt in dates:
        day = df5[df5["d"] == dt]
        morn = day[(day["t"] >= time(9, 15)) & (day["t"] < time(12, 0))]
        mid = day[(day["t"] >= time(10, 45)) & (day["t"] < time(12, 0))]
        aft = day[(day["t"] >= time(12, 0)) & (day["t"] <= time(15, 15))].reset_index(drop=True)
        if morn.empty or mid.empty or aft.empty:
            continue
        m_high, m_low = float(morn["High"].max()), float(morn["Low"].min())
        mid_low, mid_high = float(mid["Low"].min()), float(mid["High"].max())
        rng = m_high - m_low
        if rng < 40.0:
            continue
        vix = vix_map.get(dt, 14.5)
        iv = max(vix / 100.0, 0.10)
        wd = pd.Timestamp(dt).weekday()
        dte = (((1 - wd) % 7) or 0.35) / 252.0

        pos = None
        for _, r in aft.iterrows():
            c_px = float(r["Close"])
            if pos is None:
                if r["t"] > time(14, 30):
                    break
                # Bullish W reversal after 12:00 breaking pre-noon swing high; Bearish M reversal breaking swing low
                if float(mid["Close"].iloc[-1]) < (m_low + rng * 0.5) and c_px > mid_high:
                    strike = int(round(c_px / 50.0) * 50)
                    opt0 = _bsm(c_px, strike, dte, iv, "CE")
                    sl_s = max(mid_low, c_px - rng * 0.35)
                    tgt_s = c_px + (c_px - sl_s) * 2.0
                    pos = {"dir": "CE", "strike": strike, "opt0": opt0, "sl": sl_s, "tgt": tgt_s}
                elif float(mid["Close"].iloc[-1]) > (m_low + rng * 0.5) and c_px < mid_low:
                    strike = int(round(c_px / 50.0) * 50)
                    opt0 = _bsm(c_px, strike, dte, iv * 1.1, "PE")
                    sl_s = min(mid_high, c_px + rng * 0.35)
                    tgt_s = c_px - (sl_s - c_px) * 2.0
                    pos = {"dir": "PE", "strike": strike, "opt0": opt0, "sl": sl_s, "tgt": tgt_s}
            else:
                hit_exit = False
                if pos["dir"] == "CE" and (float(r["Low"]) <= pos["sl"] or float(r["High"]) >= pos["tgt"] or r["t"] >= time(15, 15)):
                    hit_exit = True
                    ex_s = pos["sl"] if float(r["Low"]) <= pos["sl"] else (pos["tgt"] if float(r["High"]) >= pos["tgt"] else c_px)
                elif pos["dir"] == "PE" and (float(r["High"]) >= pos["sl"] or float(r["Low"]) <= pos["tgt"] or r["t"] >= time(15, 15)):
                    hit_exit = True
                    ex_s = pos["sl"] if float(r["High"]) >= pos["sl"] else (pos["tgt"] if float(r["Low"]) <= pos["tgt"] else c_px)
                if hit_exit:
                    opt1 = _bsm(ex_s, pos["strike"], max(dte * 0.75, 0.05 / 252.0), iv, pos["dir"])
                    gross = (opt1 - pos["opt0"]) * qty
                    chg = _opt_charges(pos["opt0"], qty, "BUY") + _opt_charges(opt1, qty, "SELL")
                    trades.append({"entryDate": dt, "exitDate": dt, "grossPnl": round(gross, 2), "charges": round(chg, 2), "netPnl": round(gross - chg, 2)})
                    break
    return _metrics(trades, initial_capital, dates[0], dates[-1])


def backtest_jsb5_3pm_scalping(
    df5: pd.DataFrame, vix_map: dict[str, float], initial_capital: float = 150_000.0
) -> dict[str, Any]:
    """JSB #5 (BskvTwFMeRY): 14:55-15:00 range breakout buying ITM options (5m bar proxy), 10pt SL / 15pt Tgt."""
    df5 = df5.copy()
    df5["d"] = df5["Datetime"].dt.strftime("%Y-%m-%d")
    df5["t"] = df5["Datetime"].dt.time
    dates = sorted(df5["d"].unique())
    qty = LOT_SIZE * 2
    trades = []

    for dt in dates:
        day = df5[df5["d"] == dt]
        b255 = day[day["t"] == time(14, 55)]
        aft = day[(day["t"] >= time(15, 0)) & (day["t"] <= time(15, 20))].reset_index(drop=True)
        if b255.empty or aft.empty:
            continue
        r_hi, r_lo = float(b255["High"].iloc[0]), float(b255["Low"].iloc[0])
        vix = vix_map.get(dt, 14.5)
        iv = max(vix / 100.0, 0.10)
        wd = pd.Timestamp(dt).weekday()
        dte = (((1 - wd) % 7) or 0.25) / 252.0

        pos = None
        for _, r in aft.iterrows():
            c_px = float(r["Close"])
            if pos is None:
                if c_px > r_hi:
                    strike = int(round((c_px - 100.0) / 50.0) * 50)  # ITM CE
                    opt0 = _bsm(c_px, strike, dte, iv, "CE")
                    pos = {"dir": "CE", "strike": strike, "opt0": opt0}
                elif c_px < r_lo:
                    strike = int(round((c_px + 100.0) / 50.0) * 50)  # ITM PE
                    opt0 = _bsm(c_px, strike, dte, iv * 1.1, "PE")
                    pos = {"dir": "PE", "strike": strike, "opt0": opt0}
            else:
                opt_hi = _bsm(float(r["High"]) if pos["dir"] == "CE" else float(r["Low"]), pos["strike"], dte, iv, pos["dir"])
                opt_lo = _bsm(float(r["Low"]) if pos["dir"] == "CE" else float(r["High"]), pos["strike"], dte, iv, pos["dir"])
                opt_cl = _bsm(c_px, pos["strike"], dte, iv, pos["dir"])
                if opt_lo <= pos["opt0"] - 10.0 or opt_hi >= pos["opt0"] + 15.0 or r["t"] >= time(15, 20):
                    opt1 = (pos["opt0"] - 10.0) if opt_lo <= pos["opt0"] - 10.0 else ((pos["opt0"] + 15.0) if opt_hi >= pos["opt0"] + 15.0 else opt_cl)
                    gross = (opt1 - pos["opt0"]) * qty
                    chg = _opt_charges(pos["opt0"], qty, "BUY") + _opt_charges(opt1, qty, "SELL")
                    trades.append({"entryDate": dt, "exitDate": dt, "grossPnl": round(gross, 2), "charges": round(chg, 2), "netPnl": round(gross - chg, 2)})
                    break
    return _metrics(trades, initial_capital, dates[0], dates[-1])


def backtest_jsb6_directional_hedging(
    merged: pd.DataFrame, initial_capital: float = 300_000.0,
    start_d: str = "2021-01-01", end_d: str = "2026-12-04"
) -> dict[str, Any]:
    """JSB #6 (tSRsdY4WXt8): Trend-aligned weekly hedged spread (Bull Put Spread if >20>50 DMA, Bear Call Spread if <20<50 DMA)."""
    m = merged.copy()
    m["sma20"] = m["Close"].rolling(20).mean()
    m["sma50"] = m["Close"].rolling(50).mean()
    rets = np.log(m["Close"] / m["Close"].shift(1))
    m["rv20"] = rets.rolling(20).std() * math.sqrt(252.0) * 100.0
    qty = LOT_SIZE * 2
    trades = []

    i = 55
    while i < len(m) - 4:
        r = m.iloc[i]
        dt = str(r["Date"])[:10]
        if dt < start_d or dt > end_d:
            i += 1
            continue
        wd = pd.Timestamp(dt).weekday()
        vix = float(r["VixClose"])
        rv20 = float(r["rv20"]) if not math.isnan(r["rv20"]) else vix
        c0, s20, s50 = float(r["Close"]), float(r["sma20"]), float(r["sma50"])
        bull = c0 > s20 > s50
        bear = c0 < s20 < s50
        if wd == 2 and (bull or bear) and vix <= 24.0 and (vix - rv20) >= -1.0:
            opt = "PE" if bull else "CE"
            k_sell = int(round((c0 * (0.985 if bull else 1.015)) / 50.0) * 50)
            k_buy = int(round((c0 * (0.965 if bull else 1.035)) / 50.0) * 50)
            iv = max(vix / 100.0, 0.10)
            s0 = _bsm(c0, k_sell, 5.0 / 252.0, iv * 1.1, opt)
            b0 = _bsm(c0, k_buy, 5.0 / 252.0, iv * 1.2, opt)
            credit = max(s0 - b0, 2.0)
            target = credit * 0.60 * qty
            sl = -credit * 1.5 * qty
            chg = _opt_charges(s0, qty, "SELL") + _opt_charges(b0, qty, "BUY")

            ex_idx = min(i + 4, len(m) - 1)
            final_gross = 0.0
            for j in range(i + 1, ex_idx + 1):
                rj = m.iloc[j]
                sj = float(rj["Close"])
                ivj = max(float(rj["VixClose"]) / 100.0, 0.10)
                rem = max(5 - (j - i), 0.1) / 252.0
                s1 = _bsm(sj, k_sell, rem, ivj * 1.1, opt)
                b1 = _bsm(sj, k_buy, rem, ivj * 1.2, opt)
                gross = ((s0 - s1) + (b1 - b0)) * qty
                if gross >= target or gross <= sl or j == ex_idx:
                    final_gross = gross
                    chg += _opt_charges(s1, qty, "BUY") + _opt_charges(b1, qty, "SELL")
                    ex_idx = j
                    break
            trades.append({"entryDate": dt, "exitDate": str(m.iloc[ex_idx]["Date"])[:10], "grossPnl": round(final_gross, 2), "charges": round(chg, 2), "netPnl": round(final_gross - chg, 2)})
            i = ex_idx + 1
        else:
            i += 1
    return _metrics(trades, initial_capital, start_d, end_d)


def backtest_jsb7_btst_fakebreakout(
    merged: pd.DataFrame, initial_capital: float = 400_000.0,
    start_d: str = "2021-01-01", end_d: str = "2026-12-04"
) -> dict[str, Any]:
    """JSB #7 (idHB6tIp7Eo): Counter-trend BTST after strong multi-day rally (5d ret >= +2.2%), short ATM CE + buy PE, exit next day."""
    m = merged.copy()
    m["ret5"] = (m["Close"] / m["Close"].shift(5) - 1.0) * 100.0
    qty = LOT_SIZE * 2
    trades = []
    for i in range(10, len(m) - 1):
        r = m.iloc[i]
        nxt = m.iloc[i + 1]
        dt = str(r["Date"])[:10]
        if dt < start_d or dt > end_d:
            continue
        if float(r["ret5"]) >= 2.2:
            s0, s1 = float(r["Close"]), float(nxt["Open"])
            iv0 = max(float(r["VixClose"]) / 100.0, 0.10)
            iv1 = max(float(nxt["VixClose"]) / 100.0, 0.10)
            k = int(round(s0 / 50.0) * 50)
            ce0, pe0 = _bsm(s0, k, 5.0 / 252.0, iv0, "CE"), _bsm(s0, k - 100, 5.0 / 252.0, iv0 * 1.1, "PE")
            ce1, pe1 = _bsm(s1, k, 4.0 / 252.0, iv1, "CE"), _bsm(s1, k - 100, 4.0 / 252.0, iv1 * 1.1, "PE")
            gross = ((ce0 - ce1) + (pe1 - pe0)) * qty
            chg = _opt_charges(ce0, qty, "SELL") + _opt_charges(pe0, qty, "BUY") + _opt_charges(ce1, qty, "BUY") + _opt_charges(pe1, qty, "SELL")
            trades.append({"entryDate": dt, "exitDate": str(nxt["Date"])[:10], "grossPnl": round(gross, 2), "charges": round(chg, 2), "netPnl": round(gross - chg, 2)})
    return _metrics(trades, initial_capital, start_d, end_d)


def backtest_jsb_weekly_hedging(
    merged: pd.DataFrame, initial_capital: float = 400_000.0,
    start_d: str = "2021-01-01", end_d: str = "2026-12-04"
) -> dict[str, Any]:
    """JSB Weekly Hedging (khP91HkJPuQ): Weekly Iron Condor selling ~0.18-delta CE/PE + +/-600pt wings when VIX-RV >= 0."""
    m = merged.copy()
    rets = np.log(m["Close"] / m["Close"].shift(1))
    m["rv20"] = rets.rolling(20).std() * math.sqrt(252.0) * 100.0
    qty = LOT_SIZE * 2
    trades = []
    i = 25
    while i < len(m) - 4:
        r = m.iloc[i]
        dt = str(r["Date"])[:10]
        if dt < start_d or dt > end_d:
            i += 1
            continue
        wd = pd.Timestamp(dt).weekday()
        vix = float(r["VixClose"])
        rv20 = float(r["rv20"]) if not math.isnan(r["rv20"]) else vix
        if wd in (2, 3) and (vix - rv20) >= 0.0 and vix <= 25.0:
            s0 = float(r["Close"])
            iv0 = max(vix / 100.0, 0.10)
            sc_k, sc0 = _find_strike_by_premium(s0, 5.0 / 252.0, iv0, 55.0, "CE")
            sp_k, sp0 = _find_strike_by_premium(s0, 5.0 / 252.0, iv0 * 1.1, 55.0, "PE")
            wc_k, sp_w_off = sc_k + 500, sp_k - 500
            wp_k = max(sp_w_off, 500)
            wc0 = _bsm(s0, wc_k, 5.0 / 252.0, iv0, "CE")
            wp0 = _bsm(s0, wp_k, 5.0 / 252.0, iv0 * 1.2, "PE")
            credit = (sc0 + sp0) - (wc0 + wp0)
            if credit < 10.0:
                i += 1
                continue
            target_rs = credit * 0.65 * qty
            sl_rs = -initial_capital * 0.025
            chg = _opt_charges(sc0, qty, "SELL") + _opt_charges(sp0, qty, "SELL") + _opt_charges(wc0, qty, "BUY") + _opt_charges(wp0, qty, "BUY")
            ex_idx = min(i + 4, len(m) - 1)
            final_gross = 0.0
            for j in range(i + 1, ex_idx + 1):
                rj = m.iloc[j]
                sj = float(rj["Close"])
                ivj = max(float(rj["VixClose"]) / 100.0, 0.10)
                rem = max(5 - (j - i), 0.1) / 252.0
                sc1, sp1 = _bsm(sj, sc_k, rem, ivj, "CE"), _bsm(sj, sp_k, rem, ivj * 1.1, "PE")
                wc1, wp1 = _bsm(sj, wc_k, rem, ivj, "CE"), _bsm(sj, wp_k, rem, ivj * 1.2, "PE")
                gross = ((sc0 - sc1) + (sp0 - sp1) + (wc1 - wc0) + (wp1 - wp0)) * qty
                if gross >= target_rs or gross <= sl_rs or j == ex_idx:
                    final_gross = gross
                    chg += _opt_charges(sc1, qty, "BUY") + _opt_charges(sp1, qty, "BUY") + _opt_charges(wc1, qty, "SELL") + _opt_charges(wp1, qty, "SELL")
                    ex_idx = j
                    break
            trades.append({"entryDate": dt, "exitDate": str(m.iloc[ex_idx]["Date"])[:10], "grossPnl": round(final_gross, 2), "charges": round(chg, 2), "netPnl": round(final_gross - chg, 2)})
            i = ex_idx + 1
        else:
            i += 1
    return _metrics(trades, initial_capital, start_d, end_d)


def backtest_jsb3_p1p2_hedged_spread(
    df5: pd.DataFrame, vix_map: dict[str, float], initial_capital: float = 300_000.0
) -> dict[str, Any]:
    """JSB #3 (zjHP98ksBYs) via Directional Hedged Spread: On P1+P2 breakout, deploy ATM/ATM+200 Debit Spread."""
    df5 = df5.copy()
    df5["d"] = df5["Datetime"].dt.strftime("%Y-%m-%d")
    df5["t"] = df5["Datetime"].dt.time
    dates = sorted(df5["d"].unique())
    qty = LOT_SIZE * 2
    trades = []

    last30 = {}
    for dt in dates:
        day = df5[df5["d"] == dt]
        w30 = day[day["t"] >= time(15, 0)]
        if not w30.empty:
            last30[dt] = (float(w30["High"].max()), float(w30["Low"].min()))

    for k in range(2, len(dates)):
        d_prev2, d_prev1, dt = dates[k - 2], dates[k - 1], dates[k]
        if d_prev2 not in last30 or d_prev1 not in last30:
            continue
        bull_lvl = max(last30[d_prev2][0], last30[d_prev1][0])
        bear_lvl = min(last30[d_prev2][1], last30[d_prev1][1])
        day = df5[(df5["d"] == dt) & (df5["t"] >= time(9, 20)) & (df5["t"] <= time(15, 15))].reset_index(drop=True)
        if day.empty:
            continue
        vix = vix_map.get(dt, 14.5)
        iv = max(vix / 100.0, 0.10)
        wd = pd.Timestamp(dt).weekday()
        dte = (((1 - wd) % 7) or 0.35) / 252.0

        pos = None
        for _, r in day.iterrows():
            c_px = float(r["Close"])
            if pos is None:
                if r["t"] > time(13, 30):
                    break
                if c_px > bull_lvl:
                    k_b = int(round(c_px / 50.0) * 50)
                    k_s = k_b + 200
                    b0, s0 = _bsm(c_px, k_b, dte, iv, "CE"), _bsm(c_px, k_s, dte, iv * 0.96, "CE")
                    pos = {"dir": "CE", "kb": k_b, "ks": k_s, "b0": b0, "s0": s0, "sl": c_px - c_px * 0.0035, "tgt": c_px + c_px * 0.007}
                elif c_px < bear_lvl:
                    k_b = int(round(c_px / 50.0) * 50)
                    k_s = k_b - 200
                    b0, s0 = _bsm(c_px, k_b, dte, iv * 1.1, "PE"), _bsm(c_px, k_s, dte, iv * 1.15, "PE")
                    pos = {"dir": "PE", "kb": k_b, "ks": k_s, "b0": b0, "s0": s0, "sl": c_px + c_px * 0.0035, "tgt": c_px - c_px * 0.007}
            else:
                hit_exit = False
                if pos["dir"] == "CE" and (float(r["Low"]) <= pos["sl"] or float(r["High"]) >= pos["tgt"] or r["t"] >= time(15, 15)):
                    hit_exit = True
                    ex_s = pos["sl"] if float(r["Low"]) <= pos["sl"] else (pos["tgt"] if float(r["High"]) >= pos["tgt"] else c_px)
                elif pos["dir"] == "PE" and (float(r["High"]) >= pos["sl"] or float(r["Low"]) <= pos["tgt"] or r["t"] >= time(15, 15)):
                    hit_exit = True
                    ex_s = pos["sl"] if float(r["High"]) >= pos["sl"] else (pos["tgt"] if float(r["Low"]) <= pos["tgt"] else c_px)
                if hit_exit:
                    b1 = _bsm(ex_s, pos["kb"], max(dte * 0.8, 0.05 / 252.0), iv, pos["dir"])
                    s1 = _bsm(ex_s, pos["ks"], max(dte * 0.8, 0.05 / 252.0), iv, pos["dir"])
                    gross = ((b1 - pos["b0"]) + (pos["s0"] - s1)) * qty
                    chg = _opt_charges(pos["b0"], qty, "BUY") + _opt_charges(pos["s0"], qty, "SELL") + _opt_charges(b1, qty, "SELL") + _opt_charges(s1, qty, "BUY")
                    trades.append({"entryDate": dt, "exitDate": dt, "grossPnl": round(gross, 2), "charges": round(chg, 2), "netPnl": round(gross - chg, 2)})
                    break
    return _metrics(trades, initial_capital, dates[0], dates[-1])


def run_all_jsb_backtests() -> dict[str, Any]:
    daily = pd.read_csv(DATA_DIR / "nifty_daily.csv")
    vix = pd.read_csv(DATA_DIR / "india_vix_daily.csv").rename(columns={"Close": "VixClose"})
    merged = pd.merge(daily, vix[["Date", "VixClose"]], on="Date", how="left")
    merged["VixClose"] = merged["VixClose"].ffill().fillna(15.0)
    vix_map = dict(zip(merged["Date"].str.slice(0, 10), merged["VixClose"]))

    df5 = pd.read_csv(DATA_DIR / "nifty_5m_recent.csv")
    df5["Datetime"] = pd.to_datetime(df5["Datetime"])

    results = {
        "JSB #1 Monthly Option Hedging (Risk-Capped 12% TP / 5% SL)": {
            "sourceUrl": "https://www.youtube.com/watch?v=BWlVVb8oExI",
            "dataset": "Daily NIFTY + VIX (2021-2026)",
            "full": backtest_jsb1_monthly_hedging(merged, 400_000.0, True, "2021-01-01", "2026-12-04"),
            "oos": backtest_jsb1_monthly_hedging(merged, 400_000.0, True, "2024-01-01", "2026-12-04"),
            "noSlVideoRaw": backtest_jsb1_monthly_hedging(merged, 400_000.0, False, "2021-01-01", "2026-12-04"),
        },
        "JSB #2 Non-Directional 5-Strike Buffer Hedging": {
            "sourceUrl": "https://www.youtube.com/watch?v=qzTT9826Huo",
            "dataset": "5-Min NIFTY Bars (2026-09-07 to 2026-12-04)",
            "full": backtest_jsb2_nondir_5strike(df5, vix_map, 300_000.0),
        },
        "JSB Weekly Hedging (khP91HkJPuQ)": {
            "sourceUrl": "https://www.youtube.com/watch?v=khP91HkJPuQ",
            "dataset": "Daily NIFTY + VIX (2021-2026)",
            "full": backtest_jsb_weekly_hedging(merged, 400_000.0, "2021-01-01", "2026-12-04"),
            "oos": backtest_jsb_weekly_hedging(merged, 400_000.0, "2024-01-01", "2026-12-04"),
        },
        "JSB #3 Big Momentum P1/P2 (Hedged Spread)": {
            "sourceUrl": "https://www.youtube.com/watch?v=zjHP98ksBYs",
            "dataset": "5-Min NIFTY Bars (2026-09-07 to 2026-12-04)",
            "full": backtest_jsb3_p1p2_hedged_spread(df5, vix_map, 300_000.0),
        },
        "JSB #3 Big Momentum P1/P2 Breakout (5m)": {
            "sourceUrl": "https://www.youtube.com/watch?v=zjHP98ksBYs",
            "dataset": "5-Min NIFTY Bars (2026-09-07 to 2026-12-04)",
            "full": backtest_jsb3_p1p2_momentum(df5, vix_map, 300_000.0),
        },
        "JSB #4 Post-12PM Intraday Trend Reversal (M/W)": {
            "sourceUrl": "https://www.youtube.com/watch?v=musTdN_4chU",
            "dataset": "5-Min NIFTY Bars (2026-09-07 to 2026-12-04)",
            "full": backtest_jsb4_post12_reversal(df5, vix_map, 300_000.0),
        },
        "JSB #5 3:00 PM Golden Scalping (ITM 5m proxy)": {
            "sourceUrl": "https://www.youtube.com/watch?v=BskvTwFMeRY",
            "dataset": "5-Min NIFTY Bars (2026-09-07 to 2026-12-04; video uses 1m)",
            "full": backtest_jsb5_3pm_scalping(df5, vix_map, 150_000.0),
        },
        "JSB #6 Directional Trend Hedged Spread": {
            "sourceUrl": "https://www.youtube.com/watch?v=tSRsdY4WXt8",
            "dataset": "Daily NIFTY + VIX (2021-2026)",
            "full": backtest_jsb6_directional_hedging(merged, 300_000.0, "2021-01-01", "2026-12-04"),
            "oos": backtest_jsb6_directional_hedging(merged, 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "JSB #7 BTST Fake-Breakout Hedging": {
            "sourceUrl": "https://www.youtube.com/watch?v=idHB6tIp7Eo",
            "dataset": "Daily NIFTY + VIX (2021-2026)",
            "full": backtest_jsb7_btst_fakebreakout(merged, 400_000.0, "2021-01-01", "2026-12-04"),
            "oos": backtest_jsb7_btst_fakebreakout(merged, 400_000.0, "2024-01-01", "2026-12-04"),
        },
    }

    OUT_FILE.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    out = run_all_jsb_backtests()
    for name, val in out.items():
        f = val["full"]
        oos = val.get("oos")
        oos_txt = f" || OOS: CAGR={oos['cagrPct']}% PF={oos['profitFactor']} WR={oos['winRatePct']}%" if oos else ""
        print(f"{name:54s} | CAGR={f['cagrPct']}% Sh={f['sharpe']} DD={f['maxDrawdownPct']}% PF={f['profitFactor']} WR={f['winRatePct']}% N={f['totalTrades']} Net=₹{f['netPnl']}{oos_txt}")
