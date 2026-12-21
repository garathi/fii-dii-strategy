"""NSE F&O Screener: Hourly RSI(14) < 15 + Positive Earnings + Clean News Filter.

Scans active NSE F&O stocks using Yahoo Finance 1d + 1h OHLCV, then verifies
positive earnings and scans latest news headlines for negative catalysts only on
oversold candidates so the scan remains fast and lightweight.
"""

from __future__ import annotations

import csv
from datetime import datetime
import io
import json
from pathlib import Path
import re
from typing import Any
import zoneinfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

BACKEND_DIR = Path(__file__).resolve().parent
FNO_LIST_FILE = BACKEND_DIR / "fno_stocks_list.json"
OUT_STATE_FILE = BACKEND_DIR / "fno_rsi15_state.json"
IST = zoneinfo.ZoneInfo("Asia/Kolkata")

NEGATIVE_NEWS_PATTERNS = [
    r"\bfraud\b",
    r"\bscam\b",
    r"\bsebi\b",
    r"\braid\b",
    r"\benforcement\b",
    r"\bdefault\b",
    r"\binsolvency\b",
    r"\bbankrupt",
    r"\bdowngrade",
    r"\bnet loss\b",
    r"\bloss widens\b",
    r"\bprofit plunges\b",
    r"\bprofit drops\b",
    r"\bresign",
    r"\bsacked\b",
    r"\bpenalty\b",
    r"\bprobe\b",
    r"\binvestigation\b",
    r"\bbanned\b",
    r"\bmisses estimates\b",
    r"\bfalls after results\b",
    r"\bslumps after q[1-4]\b",
    r"\bshow[- ]cause\b",
]
_NEG_RE = re.compile("|".join(NEGATIVE_NEWS_PATTERNS), re.IGNORECASE)


def compute_wilder_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.astype(float).diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta.clip(upper=0.0))
    avg_g = gain.ewm(alpha=1.0 / period, adjust=False).mean()
    avg_l = loss.ewm(alpha=1.0 / period, adjust=False).mean()
    rs = avg_g / avg_l.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def load_fno_universe(refresh_live: bool = False) -> list[str]:
    if refresh_live:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        for url in (
            "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv",
            "https://archives.nseindia.com/content/fo/fo_mktlots.csv",
        ):
            try:
                resp = requests.get(url, headers=headers, timeout=6)
                if resp.status_code == 200 and "SYMBOL" in resp.text.upper():
                    rows = list(csv.reader(io.StringIO(resp.text)))
                    syms = sorted({
                        r[1].strip()
                        for r in rows[1:]
                        if len(r) > 1
                        and r[1].strip()
                        and r[1].strip().upper() not in ("SYMBOL", "UNDERLYING")
                        and "NIFTY" not in r[1].upper()
                    })
                    if len(syms) >= 100:
                        FNO_LIST_FILE.write_text(json.dumps(syms, indent=2), encoding="utf-8")
                        return syms
            except Exception:
                pass
    if FNO_LIST_FILE.exists():
        try:
            data = json.loads(FNO_LIST_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                return [str(s).strip() for s in data if str(s).strip()]
        except Exception:
            pass
    return ["RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "INFY", "TCS", "HDFCLIFE", "AXISBANK", "LT", "BAJFINANCE"]


def evaluate_price_and_rsi(symbol: str, d1: pd.DataFrame, h1: pd.DataFrame) -> dict[str, Any] | None:
    d1 = d1.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    h1 = h1.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if len(d1) < 20 or len(h1) < 20:
        return None

    d_rsi_s = compute_wilder_rsi(d1["Close"], 14)
    h_rsi_s = compute_wilder_rsi(h1["Close"], 14)
    daily_rsi = float(d_rsi_s.iloc[-1]) if pd.notna(d_rsi_s.iloc[-1]) else None
    hourly_rsi = float(h_rsi_s.iloc[-1]) if pd.notna(h_rsi_s.iloc[-1]) else None
    if daily_rsi is None or hourly_rsi is None:
        return None

    cur = h1.iloc[-1]
    prev = h1.iloc[-2]
    cur_close = float(cur["Close"])
    cur_open = float(cur["Open"])
    prev_close = float(prev["Close"])
    prev_open = float(prev["Open"])
    prev_high = float(prev["High"])
    prev_low = float(prev["Low"])

    prev_is_red = prev_close < prev_open
    cur_is_green = cur_close > cur_open
    has_green_breakout = bool(prev_is_red and cur_is_green and cur_close > prev_high)

    # Identify nearest recent hourly red candle for SL / trigger guidance
    ref_red = prev if prev_is_red else cur
    for back in range(len(h1) - 1, max(len(h1) - 8, -1), -1):
        rb = h1.iloc[back]
        if float(rb["Close"]) < float(rb["Open"]):
            ref_red = rb
            break

    entry_trigger = round(float(ref_red["High"]), 2)
    stop_loss = round(float(ref_red["Low"]), 2)
    target_3_5 = round((cur_close if has_green_breakout else entry_trigger) * 1.035, 2)
    day_chg_pct = 0.0
    if len(d1) >= 2 and float(d1["Close"].iloc[-2]) > 0:
        day_chg_pct = round((float(d1["Close"].iloc[-1]) / float(d1["Close"].iloc[-2]) - 1.0) * 100.0, 2)

    return {
        "symbol": symbol,
        "yfSymbol": f"{symbol}.NS",
        "price": round(cur_close, 2),
        "dayChangePct": day_chg_pct,
        "dailyRsi": round(daily_rsi, 2),
        "hourlyRsi": round(hourly_rsi, 2),
        "hasGreenBreakout": has_green_breakout,
        "entryTrigger": entry_trigger,
        "stopLoss": stop_loss,
        "targetPrice": target_3_5,
    }


def analyze_news_headlines(headlines: list[dict[str, Any]]) -> dict[str, Any]:
    flags: list[dict[str, str]] = []
    latest_title = None
    latest_link = None
    for item in headlines[:8]:
        content = item.get("content") if isinstance(item.get("content"), dict) else item
        title = str(content.get("title") or item.get("title") or "").strip()
        if not title:
            continue
        link = None
        if isinstance(content.get("canonicalUrl"), dict):
            link = content["canonicalUrl"].get("url")
        elif item.get("link"):
            link = item.get("link")
        if latest_title is None:
            latest_title = title
            latest_link = link
        m = _NEG_RE.search(title)
        if m:
            flags.append({"keyword": m.group(0), "headline": title})

    return {
        "cleanNews": len(flags) == 0,
        "headlineCount": len(headlines[:8]),
        "latestHeadline": latest_title or "No recent breaking headline",
        "latestLink": latest_link,
        "negativeFlags": flags,
    }


def check_earnings_and_news_live(symbol: str) -> dict[str, Any]:
    tk = yf.Ticker(f"{symbol}.NS")
    info: dict[str, Any] = {}
    try:
        info = tk.info or {}
    except Exception:
        info = {}

    trailing_eps = info.get("trailingEps")
    forward_eps = info.get("forwardEps")
    net_income = info.get("netIncomeToCommon")
    profit_margin = info.get("profitMargins")
    earnings_growth = info.get("earningsGrowth")

    # Fallback check to quarterly income statement if info omits netIncomeToCommon
    q_net_positive = None
    if net_income is None and trailing_eps is None:
        try:
            q_inc = tk.quarterly_income_stmt
            if q_inc is not None and not q_inc.empty and "Net Income" in q_inc.index:
                val = q_inc.loc["Net Income"].dropna().iloc[0]
                net_income = float(val)
                q_net_positive = net_income > 0
        except Exception:
            pass

    pos_checks = []
    if trailing_eps is not None:
        pos_checks.append(float(trailing_eps) > 0)
    if net_income is not None:
        pos_checks.append(float(net_income) > 0)
    if q_net_positive is not None:
        pos_checks.append(bool(q_net_positive))

    positive_earnings = bool(pos_checks) and all(pos_checks)
    if trailing_eps is None and net_income is None:
        earnings_status = "UNAVAILABLE"
    elif positive_earnings:
        earnings_status = "POSITIVE"
    else:
        earnings_status = "NEGATIVE"

    news_raw: list[dict[str, Any]] = []
    try:
        news_raw = tk.news or []
    except Exception:
        news_raw = []
    news_res = analyze_news_headlines(news_raw)

    return {
        "positiveEarnings": positive_earnings,
        "earningsStatus": earnings_status,
        "trailingEps": round(float(trailing_eps), 2) if trailing_eps is not None else None,
        "forwardEps": round(float(forward_eps), 2) if forward_eps is not None else None,
        "profitMarginPct": round(float(profit_margin) * 100.0, 2) if profit_margin is not None else None,
        "earningsGrowthPct": round(float(earnings_growth) * 100.0, 2) if earnings_growth is not None else None,
        **news_res,
    }


def classify_candidate(tech: dict[str, Any], fund: dict[str, Any]) -> str:
    h_rsi = float(tech["hourlyRsi"])
    d_rsi = float(tech["dailyRsi"])
    if not fund.get("positiveEarnings") or not fund.get("cleanNews"):
        return "REJECTED_RISK"
    if h_rsi < 15.0:
        return "GOLDMINE_READY" if tech.get("hasGreenBreakout") else "GOLDMINE_WATCH"
    if h_rsi < 22.0 or d_rsi < 30.0:
        return "OVERSOLD_WATCH"
    return "NONE"


def run_fno_rsi15_scan(out_path: Path = OUT_STATE_FILE, refresh_universe: bool = True) -> dict[str, Any]:
    now_ist = datetime.now(IST).replace(tzinfo=None)
    universe = load_fno_universe(refresh_live=refresh_universe)
    yf_tickers = [f"{s}.NS" for s in universe]

    d1_batch = yf.download(yf_tickers, period="45d", interval="1d", group_by="ticker", progress=False, threads=True)
    h1_batch = yf.download(yf_tickers, period="14d", interval="1h", group_by="ticker", progress=False, threads=True)

    shortlisted: list[dict[str, Any]] = []
    scanned_count = 0
    for sym in universe:
        yf_sym = f"{sym}.NS"
        try:
            d1_s = d1_batch[yf_sym] if yf_sym in d1_batch.columns.get_level_values(0) else pd.DataFrame()
            h1_s = h1_batch[yf_sym] if yf_sym in h1_batch.columns.get_level_values(0) else pd.DataFrame()
        except Exception:
            continue
        row = evaluate_price_and_rsi(sym, d1_s, h1_s)
        if row is None:
            continue
        scanned_count += 1
        if row["hourlyRsi"] < 22.0 or row["dailyRsi"] < 30.0:
            shortlisted.append(row)

    shortlisted.sort(key=lambda x: (x["hourlyRsi"], x["dailyRsi"]))

    goldmine_matches: list[dict[str, Any]] = []
    oversold_watch: list[dict[str, Any]] = []
    rejected_risk: list[dict[str, Any]] = []

    for cand in shortlisted:
        fund = check_earnings_and_news_live(cand["symbol"])
        tier = classify_candidate(cand, fund)
        merged = {**cand, **fund, "tier": tier}
        if tier in ("GOLDMINE_READY", "GOLDMINE_WATCH"):
            goldmine_matches.append(merged)
        elif tier == "OVERSOLD_WATCH":
            oversold_watch.append(merged)
        elif tier == "REJECTED_RISK":
            rejected_risk.append(merged)

    output = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "universeCount": len(universe),
        "scannedCount": scanned_count,
        "criteria": {
            "universe": "NSE F&O Equities",
            "hourlyRsiThreshold": 15.0,
            "watchHourlyRsi": 22.0,
            "watchDailyRsi": 30.0,
            "earningsFilter": "Trailing EPS > 0 & Net Income > 0",
            "newsFilter": "Headline scan excluding fraud/SEBI/downgrade/net-loss catalysts",
        },
        "summary": {
            "goldmineCount": len(goldmine_matches),
            "readyBreakoutCount": sum(1 for g in goldmine_matches if g["tier"] == "GOLDMINE_READY"),
            "oversoldWatchCount": len(oversold_watch),
            "rejectedRiskCount": len(rejected_risk),
        },
        "goldmineMatches": goldmine_matches,
        "oversoldWatch": oversold_watch[:20],
        "rejectedRisk": rejected_risk[:15],
    }
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    return output


if __name__ == "__main__":
    res = run_fno_rsi15_scan(refresh_universe=False)
    print(json.dumps({"updatedAt": res["updatedAt"], "scanned": res["scannedCount"], **res["summary"]}, indent=2))
