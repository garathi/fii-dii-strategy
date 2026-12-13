"""Honest In-Sample (2021-2023) & Out-Of-Sample (2024-2026) backtest across candidate strategies.

Uses real NIFTY 50 & India VIX daily historical CSVs with 2026 NSE charges
(Rs 20/order + STT + NSE + SEBI + Stamp + 18% GST + slippage). No look-ahead bias.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR.parent.parent / "nifty-core-satellite-algo" / "data"
REPORTS_DIR = BACKEND_DIR.parent.parent / "nifty-core-satellite-algo" / "reports"
OUT_FILE = BACKEND_DIR / "five_strategy_backtest_summary.json"

LOT_SIZE = 65


def _nse_futures_or_equity_charges(buy_val: float, sell_val: float, is_futures: bool = True) -> float:
    brokerage = 40.0  # Rs 20 entry + Rs 20 exit
    if is_futures:
        stt = sell_val * 0.0002  # 0.02% futures sell STT
        nse = (buy_val + sell_val) * 0.0000173
        stamp = buy_val * 0.00002
    else:
        stt = (buy_val + sell_val) * 0.001
        nse = (buy_val + sell_val) * 0.0000297
        stamp = buy_val * 0.00015
    sebi = (buy_val + sell_val) * 0.000001
    gst = 0.18 * (brokerage + nse + sebi)
    slippage = (buy_val + sell_val) * 0.0003  # 3 bps/side realistic slippage
    return round(brokerage + stt + nse + sebi + stamp + gst + slippage, 2)


def _nse_option_charges(price: float, qty: int, side: str) -> float:
    turnover = max(price, 0.0) * max(qty, 0)
    brokerage = 20.0
    stt = turnover * 0.0015 if side == "SELL" else 0.0
    nse = turnover * 0.0003553
    sebi = turnover * 0.000001
    stamp = turnover * 0.00003 if side == "BUY" else 0.0
    gst = 0.18 * (brokerage + nse + sebi)
    slippage = max(price * 0.005, 0.15) * qty
    return round(brokerage + stt + nse + sebi + stamp + gst + slippage, 2)


def _compute_rsi(close: pd.Series, period: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0).rolling(period).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period).mean()
    rs = gain / loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def _metrics_from_trades(trades: list[dict[str, Any]], initial_capital: float, start_d: str, end_d: str) -> dict[str, Any]:
    if not trades:
        return {
            "startDate": start_d,
            "endDate": end_d,
            "totalTrades": 0,
            "winningTrades": 0,
            "losingTrades": 0,
            "winRatePct": 0.0,
            "grossProfit": 0.0,
            "grossLoss": 0.0,
            "charges": 0.0,
            "netPnl": 0.0,
            "cagrPct": 0.0,
            "profitFactor": 0.0,
            "maxDrawdownPct": 0.0,
            "sharpe": 0.0,
            "avgRiskReward": 0.0,
        }
    pnls = [float(t["netPnl"]) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    eq = initial_capital
    peak = initial_capital
    max_dd = 0.0
    ret_series = []
    for p in pnls:
        prev = eq
        eq += p
        peak = max(peak, eq)
        dd = ((peak - eq) / peak * 100.0) if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        ret_series.append(p / max(prev, 1.0))

    years = max((pd.Timestamp(end_d) - pd.Timestamp(start_d)).days / 365.25, 0.25)
    cagr = ((max(eq, 1.0) / initial_capital) ** (1.0 / years) - 1.0) * 100.0
    pf = (sum(wins) / abs(sum(losses))) if losses else (99.0 if wins else 0.0)
    trades_per_yr = len(pnls) / years
    std_r = float(np.std(ret_series, ddof=1)) if len(ret_series) > 1 else 0.0
    sharpe = (float(np.mean(ret_series)) / std_r * math.sqrt(trades_per_yr)) if std_r > 1e-9 else 0.0
    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0
    avg_rr = round(avg_win / avg_loss, 2) if avg_loss > 0 else 0.0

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
        "avgRiskReward": avg_rr,
    }


def _backtest_swing_strategy(
    df: pd.DataFrame,
    mode: str,
    initial_capital: float = 300_000.0,
    start_filter: str = "2021-01-01",
    end_filter: str = "2026-12-04",
) -> dict[str, Any]:
    """No-lookahead daily bar backtest using prior-day close signals, executing at next open/close."""
    d = df.copy()
    d["sma5"] = d["Close"].rolling(5).mean()
    d["sma20"] = d["Close"].rolling(20).mean()
    d["sma50"] = d["Close"].rolling(50).mean()
    d["sma100"] = d["Close"].rolling(100).mean()
    d["sma200"] = d["Close"].rolling(200).mean()
    d["rsi14"] = _compute_rsi(d["Close"], 14)
    d["rsi2"] = _compute_rsi(d["Close"], 2)
    d["atr14"] = (d["High"] - d["Low"]).rolling(14).mean()
    d["high20"] = d["High"].rolling(20).max()

    trades: list[dict[str, Any]] = []
    pos: dict[str, Any] | None = None
    qty = LOT_SIZE  # 1 lot NIFTY Futures / ETF equivalent

    for i in range(205, len(d)):
        row = d.iloc[i]
        prev = d.iloc[i - 1]
        dt = str(row["Date"])[:10]
        if dt < start_filter or dt > end_filter:
            continue

        open_px = float(row["Open"])
        high_px = float(row["High"])
        low_px = float(row["Low"])
        close_px = float(row["Close"])

        # Exit logic checked intraday (SL first conservatively if both hit)
        if pos is not None:
            exit_px = None
            reason = None
            if low_px <= pos["sl"]:
                exit_px = min(open_px, pos["sl"]) if open_px < pos["sl"] else pos["sl"]
                reason = "STOP_LOSS"
            elif high_px >= pos["target"]:
                exit_px = max(open_px, pos["target"]) if open_px > pos["target"] else pos["target"]
                reason = "TARGET_HIT"
            elif mode == "TREND_20_50_RSI" and prev["Close"] < prev["sma20"]:
                exit_px = open_px
                reason = "BELOW_20DMA"
            elif mode == "PULLBACK_RSI2" and prev["rsi2"] >= 70.0:
                exit_px = open_px
                reason = "RSI2_RECOVERY"
            elif mode == "CONNORS_RSI2" and prev["Close"] > prev["sma5"]:
                exit_px = open_px
                reason = "ABOVE_5SMA"
            elif (i - pos["entryIdx"]) >= pos["maxHold"]:
                exit_px = close_px
                reason = "TIME_STOP"

            if exit_px is not None:
                buy_v = pos["entry"] * qty
                sell_v = exit_px * qty
                chg = _nse_futures_or_equity_charges(buy_v, sell_v, is_futures=True)
                gross = round(sell_v - buy_v, 2)
                trades.append({
                    "entryDate": pos["entryDate"],
                    "exitDate": dt,
                    "entry": pos["entry"],
                    "exit": round(exit_px, 2),
                    "charges": chg,
                    "grossPnl": gross,
                    "netPnl": round(gross - chg, 2),
                    "reason": reason,
                })
                pos = None
                continue

        # Entry signal uses strictly prior closed bar (prev) -> executes at today's Open (zero look-ahead)
        if pos is None:
            atr = float(prev["atr14"]) if not math.isnan(prev["atr14"]) else close_px * 0.01
            trigger = False
            sl_dist = max(atr * 1.5, open_px * 0.012)
            rr = 2.0
            max_hold = 15

            if mode == "PULLBACK_RSI2":
                # Uptrend pullback: Close > 50DMA & 50DMA > 100DMA, short-term oversold RSI(2) < 20
                trigger = (
                    prev["Close"] > prev["sma50"]
                    and prev["sma50"] > prev["sma100"]
                    and prev["rsi2"] < 20.0
                    and prev["rsi14"] > 42.0
                )
                sl_dist = max(atr * 1.5, open_px * 0.015)
                rr = 2.0
                max_hold = 8
            elif mode == "TREND_20_50_RSI":
                trigger = (
                    prev["Close"] > prev["sma20"]
                    and prev["sma20"] > prev["sma50"]
                    and 52.0 <= prev["rsi14"] <= 68.0
                )
                sl_dist = max(atr * 1.8, open_px * 0.015)
                rr = 2.0
                max_hold = 20
            elif mode == "CONNORS_RSI2":
                # Larry Connors RSI(2): Close > 200 SMA, RSI(2) < 15, exit Close > 5 SMA or -3.5% stop
                trigger = prev["Close"] > prev["sma200"] and prev["rsi2"] < 15.0
                sl_dist = open_px * 0.035
                rr = 2.0
                max_hold = 7
            elif mode == "ATH_BREAKOUT_20D":
                prev_high20 = float(d.iloc[i - 2]["high20"])
                trigger = prev["Close"] > prev_high20 and prev["rsi14"] > 60.0
                sl_dist = max(atr * 1.5, open_px * 0.015)
                rr = 2.0
                max_hold = 15

            if trigger:
                pos = {
                    "entryDate": dt,
                    "entryIdx": i,
                    "entry": round(open_px, 2),
                    "sl": round(open_px - sl_dist, 2),
                    "target": round(open_px + sl_dist * rr, 2),
                    "maxHold": max_hold,
                }

    return _metrics_from_trades(trades, initial_capital, start_filter, end_filter)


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


def _backtest_ratio_1x2(
    df: pd.DataFrame,
    vix_df: pd.DataFrame,
    initial_capital: float = 300_000.0,
    start_filter: str = "2021-01-01",
    end_filter: str = "2026-12-04",
    hedged_wing: bool = False,
) -> dict[str, Any]:
    """Weekly 1:2 Call Ratio (optional +550 protective wing -> 1:2:1) with VIX circuit & 50% TP."""
    merged = pd.merge(df, vix_df[["Date", "VixClose"]], on="Date", how="left")
    merged["VixClose"] = merged["VixClose"].ffill().fillna(15.0)
    merged["sma20"] = merged["Close"].rolling(20).mean()

    trades: list[dict[str, Any]] = []
    qty = LOT_SIZE * 2
    i = 25
    while i < len(merged) - 4:
        row = merged.iloc[i]
        dt = str(row["Date"])[:10]
        if dt < start_filter or dt > end_filter:
            i += 1
            continue
        wd = pd.Timestamp(dt).weekday()
        vix = float(row["VixClose"])
        if wd in (2, 3) and vix < 18.5 and float(row["Close"]) >= float(row["sma20"]) * 0.995:
            spot0 = float(row["Close"])
            k_buy = int(round(spot0 / 50.0) * 50)
            k_sell = k_buy + 250
            k_wing = k_buy + 550
            iv = max(vix / 100.0, 0.10)
            b0 = _bsm(spot0, k_buy, 4.0 / 252.0, iv, "CE")
            s0 = _bsm(spot0, k_sell, 4.0 / 252.0, iv * 0.95, "CE")
            w0 = _bsm(spot0, k_wing, 4.0 / 252.0, iv * 0.92, "CE") if hedged_wing else 0.0
            net_debit0 = b0 - 2.0 * s0 + w0
            max_prof = max((250.0 - net_debit0) * qty, 5000.0)
            target = max_prof * 0.50
            stop_loss = -initial_capital * 0.12 if hedged_wing else -initial_capital * 0.20

            exit_idx = min(i + 4, len(merged) - 1)
            final_gross = 0.0
            final_chg = _nse_option_charges(b0, qty, "BUY") + _nse_option_charges(s0, qty * 2, "SELL")
            if hedged_wing:
                final_chg += _nse_option_charges(w0, qty, "BUY")

            for j in range(i + 1, exit_idx + 1):
                rj = merged.iloc[j]
                sj = float(rj["Close"])
                vj = float(rj["VixClose"])
                rem_d = max(4 - (j - i), 0.1)
                ivj = max(vj / 100.0, 0.10)
                b_ex = _bsm(sj, k_buy, rem_d / 252.0, ivj, "CE")
                s_ex = _bsm(sj, k_sell, rem_d / 252.0, ivj * 0.95, "CE")
                w_ex = _bsm(sj, k_wing, rem_d / 252.0, ivj * 0.92, "CE") if hedged_wing else 0.0
                gross = (b_ex - b0) * qty + (s0 - s_ex) * (qty * 2) + ((w_ex - w0) * qty if hedged_wing else 0.0)
                if vj >= 18.5 or gross >= target or gross <= stop_loss or j == exit_idx:
                    final_gross = gross
                    final_chg += _nse_option_charges(b_ex, qty, "SELL") + _nse_option_charges(s_ex, qty * 2, "BUY")
                    if hedged_wing:
                        final_chg += _nse_option_charges(w_ex, qty, "SELL")
                    exit_idx = j
                    break

            trades.append({
                "entryDate": dt,
                "exitDate": str(merged.iloc[exit_idx]["Date"])[:10],
                "charges": round(final_chg, 2),
                "grossPnl": round(final_gross, 2),
                "netPnl": round(final_gross - final_chg, 2),
            })
            i = exit_idx + 1
        else:
            i += 1

    return _metrics_from_trades(trades, initial_capital, start_filter, end_filter)


def _backtest_bull_put_credit_spread(
    df: pd.DataFrame,
    vix_df: pd.DataFrame,
    initial_capital: float = 300_000.0,
    start_filter: str = "2021-01-01",
    end_filter: str = "2026-12-04",
) -> dict[str, Any]:
    """Weekly Bull Put Credit Spread when Close > 50DMA & VRP > 0.5%: Sell 1.5% OTM PE, Buy 3.5% OTM PE."""
    merged = pd.merge(df, vix_df[["Date", "VixClose"]], on="Date", how="left")
    merged["VixClose"] = merged["VixClose"].ffill().fillna(15.0)
    merged["sma50"] = merged["Close"].rolling(50).mean()
    rets = np.log(merged["Close"] / merged["Close"].shift(1))
    merged["rv20"] = rets.rolling(20).std() * math.sqrt(252.0) * 100.0

    trades: list[dict[str, Any]] = []
    qty = LOT_SIZE * 2
    i = 55
    while i < len(merged) - 4:
        row = merged.iloc[i]
        dt = str(row["Date"])[:10]
        if dt < start_filter or dt > end_filter:
            i += 1
            continue
        wd = pd.Timestamp(dt).weekday()
        vix = float(row["VixClose"])
        rv20 = float(row["rv20"]) if not math.isnan(row["rv20"]) else vix
        if wd == 2 and float(row["Close"]) > float(row["sma50"]) and (vix - rv20) >= 0.0 and vix <= 24.0:
            spot0 = float(row["Close"])
            k_sell = int(round((spot0 * 0.985) / 50.0) * 50)
            k_buy = int(round((spot0 * 0.965) / 50.0) * 50)
            iv = max(vix / 100.0, 0.10)
            s0 = _bsm(spot0, k_sell, 5.0 / 252.0, iv * 1.15, "PE")
            b0 = _bsm(spot0, k_buy, 5.0 / 252.0, iv * 1.25, "PE")
            credit = max(s0 - b0, 2.0)
            target = credit * 0.60 * qty
            sl = -credit * 1.5 * qty

            exit_idx = min(i + 4, len(merged) - 1)
            final_gross = 0.0
            final_chg = _nse_option_charges(s0, qty, "SELL") + _nse_option_charges(b0, qty, "BUY")
            for j in range(i + 1, exit_idx + 1):
                rj = merged.iloc[j]
                sj = float(rj["Close"])
                vj = float(rj["VixClose"])
                rem_d = max(5 - (j - i), 0.1)
                ivj = max(vj / 100.0, 0.10)
                s_ex = _bsm(sj, k_sell, rem_d / 252.0, ivj * 1.15, "PE")
                b_ex = _bsm(sj, k_buy, rem_d / 252.0, ivj * 1.25, "PE")
                gross = ((s0 - s_ex) + (b_ex - b0)) * qty
                if gross >= target or gross <= sl or j == exit_idx:
                    final_gross = gross
                    final_chg += _nse_option_charges(s_ex, qty, "BUY") + _nse_option_charges(b_ex, qty, "SELL")
                    exit_idx = j
                    break

            trades.append({
                "entryDate": dt,
                "exitDate": str(merged.iloc[exit_idx]["Date"])[:10],
                "charges": round(final_chg, 2),
                "grossPnl": round(final_gross, 2),
                "netPnl": round(final_gross - final_chg, 2),
            })
            i = exit_idx + 1
        else:
            i += 1
    return _metrics_from_trades(trades, initial_capital, start_filter, end_filter)


def _summarize_daily_csv(csv_path: Path, initial_capital: float, start_d: str, end_d: str) -> dict[str, Any]:
    df = pd.read_csv(csv_path)
    df = df[(df["date"] >= start_d) & (df["date"] <= end_d)].copy().reset_index(drop=True)
    if df.empty:
        return {}

    has_sat = "sat_net_pnl" in df.columns
    if has_sat:
        traded_df = df[df["traded"] == True] if "traded" in df.columns else df[df["orders"] > 0]
        trades = [
            {
                "netPnl": float(r["sat_net_pnl"]),
                "charges": float(r.get("brokerage", 0.0)) + float(r.get("statutory", 0.0)) + float(r.get("slippage", 0.0)),
            }
            for _, r in traded_df.iterrows()
        ]
    else:
        # Weekly equity curve: treat non-zero daily changes as trading days
        eq_diffs = df["equity"].diff()
        eq_diffs.iloc[0] = df["equity"].iloc[0] - initial_capital
        trades = [{"netPnl": float(x), "charges": 0.0} for x in eq_diffs if abs(float(x)) > 1.0]

    base_eq = float(df["equity"].iloc[0]) - float(df["sat_net_pnl"].iloc[0] + df.get("core_gain", pd.Series([0.0])).iloc[0]) if has_sat else initial_capital
    # Compute normalized equity curve starting at initial_capital using daily_return
    eq = initial_capital
    peak = initial_capital
    max_dd = 0.0
    rets = df["daily_return"].astype(float).tolist()
    for ret in rets:
        eq = eq * (1.0 + ret)
        peak = max(peak, eq)
        dd = ((peak - eq) / peak * 100.0) if peak > 0 else 0.0
        max_dd = max(max_dd, dd)

    m = _metrics_from_trades(trades, initial_capital, start_d, end_d)
    years = max((pd.Timestamp(end_d) - pd.Timestamp(start_d)).days / 365.25, 0.25)
    m["cagrPct"] = round(((max(eq, 1.0) / initial_capital) ** (1.0 / years) - 1.0) * 100.0, 2)
    m["maxDrawdownPct"] = round(max_dd, 2)
    std_r = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
    m["sharpe"] = round((float(np.mean(rets)) / std_r * math.sqrt(252.0)) if std_r > 1e-9 else 0.0, 2)
    return m


def run_all_candidate_backtests() -> dict[str, Any]:
    nifty_df = pd.read_csv(DATA_DIR / "nifty_daily.csv")
    vix_df = pd.read_csv(DATA_DIR / "india_vix_daily.csv").rename(columns={"Close": "VixClose"})

    candidates = {
        "Weekly VRP Hedged Strangle": {
            "full": _summarize_daily_csv(REPORTS_DIR / "weekly_full_daily.csv", 1_500_000.0, "2021-01-01", "2026-12-04"),
            "is": _summarize_daily_csv(REPORTS_DIR / "weekly_full_daily.csv", 1_500_000.0, "2021-01-01", "2023-12-31"),
            "oos": _summarize_daily_csv(REPORTS_DIR / "weekly_full_daily.csv", 1_500_000.0, "2024-01-01", "2026-12-04"),
        },
        "Intraday 15m ORB Option Buying": {
            "full": _summarize_daily_csv(REPORTS_DIR / "orb_full_daily.csv", 1_500_000.0, "2021-01-01", "2026-12-04"),
            "is": _summarize_daily_csv(REPORTS_DIR / "orb_full_daily.csv", 1_500_000.0, "2021-01-01", "2023-12-31"),
            "oos": _summarize_daily_csv(REPORTS_DIR / "orb_full_daily.csv", 1_500_000.0, "2024-01-01", "2026-12-04"),
        },
        "1:2 Institutional Ratio + VIX Circuit": {
            "full": _backtest_ratio_1x2(nifty_df, vix_df, 300_000.0, "2021-01-01", "2026-12-04"),
            "is": _backtest_ratio_1x2(nifty_df, vix_df, 300_000.0, "2021-01-01", "2023-12-31"),
            "oos": _backtest_ratio_1x2(nifty_df, vix_df, 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "Hedged 1:2:1 Ratio Butterfly (With Wing)": {
            "full": _backtest_ratio_1x2(nifty_df, vix_df, 300_000.0, "2021-01-01", "2026-12-04", hedged_wing=True),
            "is": _backtest_ratio_1x2(nifty_df, vix_df, 300_000.0, "2021-01-01", "2023-12-31", hedged_wing=True),
            "oos": _backtest_ratio_1x2(nifty_df, vix_df, 300_000.0, "2024-01-01", "2026-12-04", hedged_wing=True),
        },
        "Weekly Bull Put Credit Spread (Uptrend)": {
            "full": _backtest_bull_put_credit_spread(nifty_df, vix_df, 300_000.0, "2021-01-01", "2026-12-04"),
            "is": _backtest_bull_put_credit_spread(nifty_df, vix_df, 300_000.0, "2021-01-01", "2023-12-31"),
            "oos": _backtest_bull_put_credit_spread(nifty_df, vix_df, 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "Connors RSI(2) Mean-Reversion (200DMA)": {
            "full": _backtest_swing_strategy(nifty_df, "CONNORS_RSI2", 300_000.0, "2021-01-01", "2026-12-04"),
            "is": _backtest_swing_strategy(nifty_df, "CONNORS_RSI2", 300_000.0, "2021-01-01", "2023-12-31"),
            "oos": _backtest_swing_strategy(nifty_df, "CONNORS_RSI2", 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "Pullback Mean-Reversion (RSI2 in 50DMA Uptrend)": {
            "full": _backtest_swing_strategy(nifty_df, "PULLBACK_RSI2", 300_000.0, "2021-01-01", "2026-12-04"),
            "is": _backtest_swing_strategy(nifty_df, "PULLBACK_RSI2", 300_000.0, "2021-01-01", "2023-12-31"),
            "oos": _backtest_swing_strategy(nifty_df, "PULLBACK_RSI2", 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "Trend Following (20>50 DMA + RSI 52-68)": {
            "full": _backtest_swing_strategy(nifty_df, "TREND_20_50_RSI", 300_000.0, "2021-01-01", "2026-12-04"),
            "is": _backtest_swing_strategy(nifty_df, "TREND_20_50_RSI", 300_000.0, "2021-01-01", "2023-12-31"),
            "oos": _backtest_swing_strategy(nifty_df, "TREND_20_50_RSI", 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "ATH 20D Breakout": {
            "full": _backtest_swing_strategy(nifty_df, "ATH_BREAKOUT_20D", 300_000.0, "2021-01-01", "2026-12-04"),
            "is": _backtest_swing_strategy(nifty_df, "ATH_BREAKOUT_20D", 300_000.0, "2021-01-01", "2023-12-31"),
            "oos": _backtest_swing_strategy(nifty_df, "ATH_BREAKOUT_20D", 300_000.0, "2024-01-01", "2026-12-04"),
        },
        "Baseline Daily ATM Iron Fly (Rejected)": {
            "full": _summarize_daily_csv(REPORTS_DIR / "baseline_full_daily.csv", 1_500_000.0, "2021-01-01", "2026-12-04"),
            "is": _summarize_daily_csv(REPORTS_DIR / "baseline_full_daily.csv", 1_500_000.0, "2021-01-01", "2023-12-31"),
            "oos": _summarize_daily_csv(REPORTS_DIR / "baseline_full_daily.csv", 1_500_000.0, "2024-01-01", "2026-12-04"),
        },
    }

    summary = {
        "dataset": "nifty_daily.csv + india_vix_daily.csv (2021-01-01 to 2026-12-04, 1463 NSE days)",
        "inSamplePeriod": "2021-01-01 to 2023-12-31",
        "outOfSamplePeriod": "2024-01-01 to 2026-12-04",
        "candidates": candidates,
    }
    OUT_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_all_candidate_backtests()
    for name, d in res["candidates"].items():
        f = d["full"]
        oos = d["oos"]
        print(
            f"{name:48s} | FULL: CAGR={f.get('cagrPct')}% Sh={f.get('sharpe')} DD={f.get('maxDrawdownPct')}% "
            f"PF={f.get('profitFactor')} WR={f.get('winRatePct')}% N={f.get('totalTrades')} "
            f"|| OOS: CAGR={oos.get('cagrPct')}% Sh={oos.get('sharpe')} PF={oos.get('profitFactor')}"
        )
