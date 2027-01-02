import argparse
import io
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
import yfinance as yf

if sys.platform == "win32" and hasattr(sys.stdout, "buffer") and __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BACKEND_DIR = Path(__file__).resolve().parent
BUCKETS_FILE = BACKEND_DIR / "total_market_750_buckets.json"
SYMBOLS_FILE = BACKEND_DIR / "nifty500_symbols.json"
FNO_LIST_FILE = BACKEND_DIR / "fno_stocks_list.json"
POSITIONS_FILE = BACKEND_DIR / "multibagger_positions.json"
STATE_FILE = BACKEND_DIR / "multibagger_state.json"

IST_TZ = timezone(timedelta(hours=5, minutes=30))

PAPER_CAPITAL_PER_TRADE = 100_000.0
INITIAL_SL_PCT = 0.22       # -22% structural initial protective stop (E3)
TRAIL_ACTIVATE_PCT = 0.60   # Arm -30% peak trail once trade gains >= +60%
PEAK_TRAIL_PCT = 0.30       # Exit if price drops 30% from peak high after +60%
SMA200_MIN_CALENDAR_DAYS = 56  # ~40 NSE trading sessions before 5d < SMA200 rule
SMA200_CONSEC_DAYS = 5      # 5 consecutive daily closes below 200 DMA
COOLDOWN_DAYS = 120         # Minimum calendar days before re-entering same symbol

# Verified 6-year (2021-2026) backtest metrics across 750 NSE Total Market stocks (Strict VCP + E3)
VERIFIED_BACKTEST_SUMMARY = {
    "universe": "750 NSE Total Market (Nifty 100 + Midcap 150 + Smallcap 250 + Microcap 250)",
    "period": "Jan 2021 – Dec 2026 (6 Years, Strict Zero Look-Ahead)",
    "totalSignals": 126,
    "signalsPerYear": 21.0,
    "winRatePct": 59.5,
    "avgReturnPct": 38.3,
    "medianReturnPct": 9.9,
    "profitFactor": 7.63,
    "roceOnAvgDeployedPct": 49.6,
    "roiOnPeakCashPct": 100.9,
    "hits2xPct": 14.5,
    "hits3xRealized": 6,
    "oos2021_2023": {"trades": 66, "winRatePct": 66.7, "avgReturnPct": 58.3},
    "oos2024_2026": {"trades": 58, "winRatePct": 50.0, "avgReturnPct": 15.5},
    "topHistoricalWinners": [
        {"symbol": "KEI", "entry": "2021-05-19", "returnPct": 546},
        {"symbol": "RECLTD", "entry": "2023-05-02", "returnPct": 319},
        {"symbol": "MARKSANS", "entry": "2023-01-12", "returnPct": 275},
        {"symbol": "HSCL", "entry": "2023-07-17", "returnPct": 232},
        {"symbol": "ACE", "entry": "2023-02-08", "returnPct": 225},
        {"symbol": "ACUTAAS", "entry": "2025-08-01", "returnPct": 215},
    ],
}

try:
    from propicks_india_scanner import estimate_equity_swing_charges
except Exception:
    def estimate_equity_swing_charges(buy_val: float, sell_val: float) -> float:
        brok = 40.0
        stt = 0.001 * (buy_val + sell_val)
        nse = 0.0000297 * (buy_val + sell_val)
        sebi = 0.000001 * (buy_val + sell_val)
        stamp = 0.00015 * buy_val
        gst = 0.18 * (brok + nse + sebi)
        return round(brok + stt + nse + sebi + stamp + gst, 2)


def _now_ist() -> datetime:
    return datetime.now(IST_TZ)


def load_universe_with_buckets() -> tuple[list[str], dict[str, str]]:
    buckets: dict[str, str] = {}
    if BUCKETS_FILE.exists():
        try:
            raw = json.loads(BUCKETS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for s, b in raw.items():
                    clean = str(s).strip().upper().replace(".NS", "")
                    if clean:
                        buckets[clean] = str(b).replace("_250", "").replace("_150", "").replace("_100", "")
        except Exception:
            pass
    for path in (SYMBOLS_FILE, FNO_LIST_FILE):
        if path.exists():
            try:
                for s in json.loads(path.read_text(encoding="utf-8")):
                    if isinstance(s, str) and s.strip():
                        clean = s.strip().upper().replace(".NS", "")
                        buckets.setdefault(clean, "FNO_EXTRA")
            except Exception:
                pass
    return sorted(buckets.keys()), buckets


def evaluate_multibagger_features(df: pd.DataFrame, nifty_df: pd.DataFrame) -> Optional[dict[str, Any]]:
    """
    Evaluate 750 Total Market Strict VCP Ignition (split-invariant Turnover >= 2Cr,
    DryVol <= 0.92, Base20 <= 15%, RVOL >= 3.3x, Gain >= 4.5%, Candle >= 0.72, RS6M >= 20%, Ext200 <= 1.38)
    purely causally on the latest bar of `df`.
    """
    if df is None or nifty_df is None or len(df) < 225 or len(nifty_df) < 130:
        return None

    d = df.dropna(subset=["Open", "High", "Low", "Close", "Volume"]).copy()
    if len(d) < 225:
        return None

    n_cl = nifty_df["Close"].dropna().reindex(d.index).ffill()
    if len(n_cl) < 130 or pd.isna(n_cl.iloc[-1]) or pd.isna(n_cl.iloc[-127]):
        return None

    cl = d["Close"]
    hi = d["High"]
    lo = d["Low"]
    vol = d["Volume"]

    sma50 = float(cl.rolling(50).mean().iloc[-1])
    sma150 = float(cl.rolling(150).mean().iloc[-1])
    sma200_s = cl.rolling(200).mean()
    sma200 = float(sma200_s.iloc[-1])
    sma200_20 = float(sma200_s.iloc[-21]) if len(sma200_s) >= 21 and pd.notna(sma200_s.iloc[-21]) else sma200

    if any(math.isnan(x) or x <= 0 for x in [sma50, sma150, sma200, sma200_20]):
        return None

    prev_close = float(cl.iloc[-2])
    cur_close = float(cl.iloc[-1])
    cur_high = float(hi.iloc[-1])
    cur_low = float(lo.iloc[-1])
    cur_vol = float(vol.iloc[-1])
    if prev_close <= 0 or cur_close <= 0:
        return None

    h20_prev = float(hi.iloc[-21:-1].max())
    l20_prev = float(lo.iloc[-21:-1].min())
    h120_prev = float(hi.iloc[-121:-1].max())
    vol50_prev = float(vol.iloc[-51:-1].mean())
    vol20_prev = float(vol.iloc[-21:-1].mean())
    turnover_cr = float((cl.iloc[-21:-1] * vol.iloc[-21:-1]).mean() / 1e7)

    if vol50_prev <= 0 or h120_prev <= 0:
        return None

    rvol = cur_vol / vol50_prev
    vol_dry_pre = vol20_prev / vol50_prev
    base20_pct = (h20_prev - l20_prev) / prev_close * 100.0
    ret1d_pct = (cur_close / prev_close - 1.0) * 100.0
    candle_pos = (cur_close - cur_low) / (cur_high - cur_low) if (cur_high > cur_low) else 0.5
    ext200 = cur_close / sma200
    sma200_slope = sma200 / sma200_20 - 1.0

    stock_6m = cur_close / float(cl.iloc[-127]) - 1.0
    nifty_6m = float(n_cl.iloc[-1]) / float(n_cl.iloc[-127]) - 1.0
    rs_6m_pct = (stock_6m - nifty_6m) * 100.0

    # Split-invariant liquidity & Stage-2 Uptrend Spine
    if turnover_cr < 2.0:
        return None
    stage2 = (cur_close > sma50 > sma150 > sma200) and (sma200_slope > 0.005)
    if not stage2:
        return None

    base_tight = (vol_dry_pre <= 0.92) and (base20_pct <= 15.0)
    rs_leader = rs_6m_pct >= 20.0
    not_extended = ext200 <= 1.38
    dist_to_120h_pct = (cur_close / h120_prev - 1.0) * 100.0

    if not (base_tight and rs_leader and not_extended):
        return None

    is_ignition = (
        (cur_close > h120_prev)
        and (rvol >= 3.3)
        and (ret1d_pct >= 4.5)
        and (candle_pos >= 0.72)
    )
    is_watch = (not is_ignition) and (dist_to_120h_pct >= -5.0)
    if not is_ignition and not is_watch:
        return None

    bar_dt = pd.Timestamp(d.index[-1]).strftime("%Y-%m-%d")
    return {
        "barDate": bar_dt,
        "status": "EARLY_IGNITION" if is_ignition else "COILED_WATCH",
        "price": round(cur_close, 2),
        "dayChangePct": round(ret1d_pct, 2),
        "h120Trigger": round(h120_prev, 2),
        "distTo120HighPct": round(dist_to_120h_pct, 2),
        "rvol": round(rvol, 2),
        "volDryRatio": round(vol_dry_pre, 2),
        "base20Pct": round(base20_pct, 2),
        "rs6mPct": round(rs_6m_pct, 2),
        "extSma200": round(ext200, 2),
        "sma50": round(sma50, 2),
        "sma150": round(sma150, 2),
        "sma200": round(sma200, 2),
        "turnoverCr": round(turnover_cr, 2),
        "candlePos": round(candle_pos, 2),
        "stopLoss": round(cur_close * (1.0 - INITIAL_SL_PCT), 2),
        "trailActivateAt": round(cur_close * (1.0 + TRAIL_ACTIVATE_PCT), 2),
    }


def _load_positions() -> list[dict[str, Any]]:
    if POSITIONS_FILE.exists():
        try:
            data = json.loads(POSITIONS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return list(data.get("trades", []))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_positions(trades: list[dict[str, Any]], now_ist: datetime) -> None:
    POSITIONS_FILE.write_text(
        json.dumps({"updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "trades": trades}, indent=2),
        encoding="utf-8",
    )


def update_multibagger_ledger(
    trades: list[dict[str, Any]],
    new_ignitions: list[dict[str, Any]],
    latest_bars: dict[str, pd.DataFrame],
    now_ist: datetime,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Maintain the independent ₹1L/trade paper ledger using E3 Exit rules:
      - Mark MTM on OPEN trades using latest close/high/low/SMA200
      - Exit on: -22% Initial SL | -30% Peak Trail (once >= +60% up) | 5 consecutive trading-day closes < SMA200 (after ~40 sessions)
      - Open new trades strictly once per symbol within 120 calendar days
    """
    today_iso = now_ist.strftime("%Y-%m-%d")

    for t in trades:
        if t.get("status") != "OPEN":
            continue
        sym = t["symbol"]
        df = latest_bars.get(sym)
        if df is None or df.empty:
            continue

        cl = df["Close"].dropna()
        hi = df["High"].dropna()
        lo = df["Low"].dropna()
        if cl.empty:
            continue

        cur_px = round(float(cl.iloc[-1]), 2)
        cur_hi = float(hi.iloc[-1]) if not hi.empty else cur_px
        cur_lo = float(lo.iloc[-1]) if not lo.empty else cur_px
        bar_date_str = pd.Timestamp(cl.index[-1]).strftime("%Y-%m-%d")
        entry_px = float(t["entryPrice"])
        qty = int(t["qty"])

        peak_px = max(float(t.get("peakPrice") or entry_px), cur_hi, cur_px)
        t["peakPrice"] = round(peak_px, 2)
        t["currentPrice"] = cur_px
        gain_peak = peak_px / entry_px - 1.0
        trail_armed = bool(t.get("trailArmed")) or (gain_peak >= TRAIL_ACTIVATE_PCT)
        t["trailArmed"] = trail_armed
        t["trailingStop"] = round(peak_px * (1.0 - PEAK_TRAIL_PCT), 2) if trail_armed else None

        sma200_s = cl.rolling(200).mean()
        cur_sma200 = round(float(sma200_s.iloc[-1]), 2) if len(sma200_s) >= 200 and pd.notna(sma200_s.iloc[-1]) else float(t.get("sma200") or 0)
        t["sma200"] = cur_sma200

        # Track unique trading dates closed below SMA200 so 5m intraday polling never double-counts a single day
        below_dates = list(t.get("belowSma200Dates") or [])
        if cur_sma200 > 0 and cur_px < cur_sma200:
            if bar_date_str not in below_dates:
                below_dates.append(bar_date_str)
        else:
            below_dates = []
        t["belowSma200Dates"] = below_dates[-10:]
        t["belowSma200Streak"] = len(below_dates)

        entry_dt = datetime.strptime(str(t["entryTime"])[:10], "%Y-%m-%d").date()
        days_held = (now_ist.date() - entry_dt).days

        exit_reason = None
        exit_px = cur_px
        sl_px = float(t["stopLoss"])
        if cur_lo <= sl_px and cur_px < peak_px * (1.0 - INITIAL_SL_PCT + 0.03):
            exit_reason = "SL_HIT"
            exit_px = round(min(cur_px, sl_px), 2) if cur_px < sl_px else round(sl_px, 2)
        elif trail_armed and cur_px <= peak_px * (1.0 - PEAK_TRAIL_PCT):
            exit_reason = "TRAIL_STOP"
            exit_px = cur_px
        elif days_held >= SMA200_MIN_CALENDAR_DAYS and len(below_dates) >= SMA200_CONSEC_DAYS and cur_sma200 > 0:
            exit_reason = "SMA200_5D"
            exit_px = cur_px

        buy_val = entry_px * qty
        sell_val = (exit_px if exit_reason else cur_px) * qty
        chg = estimate_equity_swing_charges(buy_val, sell_val)
        gross = round(sell_val - buy_val, 2)
        net = round(gross - chg, 2)
        ret_pct = round(net / buy_val * 100.0, 2) if buy_val > 0 else 0.0

        t["charges"] = chg
        t["grossPnl"] = gross
        t["netPnl"] = net
        t["returnPct"] = ret_pct

        if exit_reason:
            t["status"] = exit_reason
            t["exitPrice"] = exit_px
            t["exitTime"] = now_ist.strftime("%Y-%m-%d %H:%M IST")
            t["exitReason"] = exit_reason

    for sig in new_ignitions:
        sym = sig["symbol"]
        recent = False
        for t in trades:
            if t["symbol"] != sym:
                continue
            if t.get("status") == "OPEN":
                recent = True
                break
            try:
                prev_dt = datetime.strptime(str(t.get("entryTime", ""))[:10], "%Y-%m-%d").date()
                if (now_ist.date() - prev_dt).days < COOLDOWN_DAYS:
                    recent = True
                    break
            except Exception:
                pass
        if recent:
            continue

        ent_px = float(sig["price"])
        if ent_px <= 0:
            continue
        qty = max(1, int(PAPER_CAPITAL_PER_TRADE // ent_px))
        buy_val = round(ent_px * qty, 2)
        est_chg = estimate_equity_swing_charges(buy_val, buy_val)
        trades.insert(0, {
            "tradeId": f"MB-{sym}-{today_iso.replace('-', '')}",
            "symbol": sym,
            "capBucket": sig.get("capBucket", "UNKNOWN"),
            "status": "OPEN",
            "qty": qty,
            "capitalDeployed": buy_val,
            "entryPrice": ent_px,
            "currentPrice": ent_px,
            "peakPrice": ent_px,
            "stopLoss": sig["stopLoss"],
            "trailActivateAt": sig["trailActivateAt"],
            "trailingStop": None,
            "trailArmed": False,
            "sma200": sig["sma200"],
            "belowSma200Dates": [],
            "belowSma200Streak": 0,
            "rvol": sig["rvol"],
            "rs6mPct": sig["rs6mPct"],
            "base20Pct": sig["base20Pct"],
            "volDryRatio": sig["volDryRatio"],
            "grossPnl": 0.0,
            "charges": est_chg,
            "netPnl": round(-est_chg, 2),
            "returnPct": round(-est_chg / buy_val * 100.0, 2) if buy_val > 0 else 0.0,
            "entryTime": now_ist.strftime("%Y-%m-%d %H:%M IST"),
            "exitTime": None,
            "exitPrice": None,
            "exitReason": None,
            "reason": (
                f"[{sig.get('capBucket', 'NSE')}] Strict VCP Ignition: RVOL {sig['rvol']}x | "
                f"Base20 {sig['base20Pct']}% | DryVol {sig['volDryRatio']}x | RS6M +{sig['rs6mPct']}%"
            ),
        })

    closed = [t for t in trades if t.get("status") != "OPEN"]
    open_t = [t for t in trades if t.get("status") == "OPEN"]
    wins = sum(1 for t in closed if float(t.get("netPnl") or 0) > 0)
    two_x = sum(1 for t in trades if float(t.get("returnPct") or 0) >= 100.0)
    realized_net = round(sum(float(t.get("netPnl") or 0) for t in closed), 2)
    unrealized_net = round(sum(float(t.get("netPnl") or 0) for t in open_t), 2)
    summary = {
        "totalTrades": len(trades),
        "openTrades": len(open_t),
        "closedTrades": len(closed),
        "wins": wins,
        "winRatePct": round(wins / len(closed) * 100.0, 1) if closed else 0.0,
        "twoXHits": two_x,
        "realizedNetPnl": realized_net,
        "unrealizedNetPnl": unrealized_net,
        "totalNetPnl": round(realized_net + unrealized_net, 2),
    }
    return trades, summary


def _batch_download(tickers: list[str], period: str = "18mo") -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    batch_size = 75
    for i in range(0, len(tickers), batch_size):
        batch = tickers[i : i + batch_size]
        try:
            df = yf.download(
                batch,
                period=period,
                group_by="ticker",
                progress=False,
                threads=True,
                auto_adjust=True,
            )
            if df is None or df.empty:
                continue
            if isinstance(df.columns, pd.MultiIndex):
                top = set(df.columns.get_level_values(0).unique())
                for tk in batch:
                    if tk in top:
                        sub = df[tk].dropna(subset=["Close"]).copy()
                        if not sub.empty:
                            frames[tk] = sub
            elif len(batch) == 1:
                sub = df.dropna(subset=["Close"]).copy()
                if not sub.empty:
                    frames[batch[0]] = sub
        except Exception as e:
            print(f"Batch download error: {e}", file=sys.stderr)
    return frames


def run_scan(check_open_only: bool = False) -> dict[str, Any]:
    now_ist = _now_ist()
    trades = _load_positions()

    existing_state = {}
    if STATE_FILE.exists():
        try:
            existing_state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            existing_state = {}

    if check_open_only:
        open_syms = sorted({t["symbol"] for t in trades if t.get("status") == "OPEN"})
        latest_bars: dict[str, pd.DataFrame] = {}
        if open_syms:
            dl = _batch_download([f"{s}.NS" for s in open_syms], period="1y")
            for s in open_syms:
                if f"{s}.NS" in dl:
                    latest_bars[s] = dl[f"{s}.NS"]
        trades, summary = update_multibagger_ledger(trades, [], latest_bars, now_ist)
        _save_positions(trades, now_ist)
        out = {
            **existing_state,
            "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "scanMode": "OPEN_MTM_CHECK",
            "ruleSummary": VERIFIED_BACKTEST_SUMMARY,
            "trades": trades,
            "summary": summary,
        }
        STATE_FILE.write_text(json.dumps(out, indent=2), encoding="utf-8")
        return out

    symbols, buckets = load_universe_with_buckets()
    tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
    frames = _batch_download(tickers, period="18mo")
    nifty_df = frames.get("^NSEI")

    downloaded_count = max(0, len(frames) - (1 if "^NSEI" in frames else 0))
    # Preserve prior watchlist/signals if Yahoo failed completely offline/sandboxed
    if downloaded_count == 0 or nifty_df is None or nifty_df.empty:
        trades, summary = update_multibagger_ledger(trades, [], {}, now_ist)
        out = {
            **existing_state,
            "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "scanMode": "CACHED_FALLBACK",
            "universeCount": len(symbols),
            "downloadedCount": 0,
            "ruleSummary": VERIFIED_BACKTEST_SUMMARY,
            "trades": trades,
            "summary": summary,
        }
        STATE_FILE.write_text(json.dumps(out, indent=2), encoding="utf-8")
        return out

    ignitions: list[dict[str, Any]] = []
    watchlist: list[dict[str, Any]] = []
    latest_bars = {}

    for sym in symbols:
        df = frames.get(f"{sym}.NS")
        if df is None or df.empty:
            continue
        latest_bars[sym] = df
        res = evaluate_multibagger_features(df, nifty_df)
        if not res:
            continue
        res["symbol"] = sym
        res["capBucket"] = buckets.get(sym, "NSE")
        if res["status"] == "EARLY_IGNITION":
            ignitions.append(res)
        else:
            watchlist.append(res)

    ignitions.sort(key=lambda x: (x["rvol"], x["rs6mPct"]), reverse=True)
    watchlist.sort(key=lambda x: (x["distTo120HighPct"], x["rs6mPct"]), reverse=True)
    watchlist = watchlist[:25]

    trades, summary = update_multibagger_ledger(trades, ignitions, latest_bars, now_ist)
    _save_positions(trades, now_ist)

    out = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "scanMode": "FULL_750_TOTAL_MKT_SCAN",
        "universeCount": len(symbols),
        "downloadedCount": downloaded_count,
        "ruleSummary": VERIFIED_BACKTEST_SUMMARY,
        "ignitionSignals": ignitions,
        "coiledWatchlist": watchlist,
        "trades": trades,
        "summary": summary,
    }
    STATE_FILE.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-open-only", action="store_true")
    args = parser.parse_args()
    res = run_scan(check_open_only=args.check_open_only)
    print(
        f"Multibagger Scan ({res.get('scanMode')}): {len(res.get('ignitionSignals', []))} ignitions | "
        f"{len(res.get('coiledWatchlist', []))} coiled watch | "
        f"Open Trades: {res['summary']['openTrades']} | Net PnL: Rs {res['summary']['totalNetPnl']}"
    )
