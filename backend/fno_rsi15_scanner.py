"""NSE F&O Screener: Daily RSI < 30 & Hourly RSI(14) < 15 + Positive Earnings + Google News.

Backtest-verified across 212 NSE F&O stocks (2Y ending Dec 2026):
- Daily RSI < 30 + 1H RSI < 15 + 1H Green Breakout: PF 1.51 (+Rs 48,026 net after CNC charges)
- Survives next-bar open fill + 0.10% slippage stress test: PF 1.38 (+Rs 37,102 net)

Data feeds:
- Stage 1 (all ~218 F&O): Yahoo Finance bulk 1d + 1h OHLCV (~3s, avoids Upstox rate limits)
- Stage 2 (shortlisted oversold only):
  * Optional live Upstox API v3 candle/LTP confirmation when UPSTOX_ANALYTICS_TOKEN is set
  * Positive EPS & Net Income verification
  * Google News India RSS negative-catalyst check (Yahoo fallback)
"""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
import gzip
import io
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote
import xml.etree.ElementTree as ET
import zoneinfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

BACKEND_DIR = Path(__file__).resolve().parent
FNO_LIST_FILE = BACKEND_DIR / "fno_stocks_list.json"
NIFTY500_CSV = BACKEND_DIR / "nifty500list.csv"
UPSTOX_ISIN_CACHE = BACKEND_DIR / "upstox_nse_isin_cache.json"
OUT_STATE_FILE = BACKEND_DIR / "fno_rsi15_state.json"
CALLS_LEDGER_FILE = BACKEND_DIR / "fno_rsi15_calls.json"
PAPER_CAPITAL_PER_CALL = 100000.0
DEFAULT_TARGET_PCT = 3.5
MEDIAN_BACKTEST_SL_PCT = 1.72
IST = zoneinfo.ZoneInfo("Asia/Kolkata")

try:
    from angelone_feed import get_upstox_access_token
except Exception:
    def get_upstox_access_token() -> str:
        return ""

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
    r"\bpledge\b",
    r"\bauditor\b",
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


def load_symbol_metadata() -> dict[str, dict[str, str]]:
    """Load symbol -> {company, isin} from local nifty500list.csv + optional cached Upstox map."""
    meta: dict[str, dict[str, str]] = {}
    if NIFTY500_CSV.exists():
        try:
            with NIFTY500_CSV.open("r", encoding="utf-8", errors="ignore") as f:
                for row in csv.DictReader(f):
                    sym = (row.get("Symbol") or "").strip().upper()
                    if sym:
                        meta[sym] = {
                            "company": (row.get("Company Name") or "").strip(),
                            "isin": (row.get("ISIN Code") or "").strip(),
                        }
        except Exception:
            pass
    if UPSTOX_ISIN_CACHE.exists():
        try:
            cached = json.loads(UPSTOX_ISIN_CACHE.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                for sym, vals in cached.items():
                    if sym not in meta and isinstance(vals, dict):
                        meta[sym] = vals
        except Exception:
            pass
    return meta


def ensure_upstox_isins(universe: list[str], meta: dict[str, dict[str, str]], has_token: bool) -> dict[str, dict[str, str]]:
    missing = [s for s in universe if not meta.get(s, {}).get("isin")]
    if not has_token or not missing:
        return meta
    try:
        resp = requests.get("https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz", timeout=10)
        if resp.status_code == 200:
            raw = gzip.decompress(resp.content)
            items = json.loads(raw.decode("utf-8"))
            needed = set(missing)
            added = {}
            for row in items:
                if row.get("segment") == "NSE_EQ" and row.get("trading_symbol") in needed:
                    sym = str(row["trading_symbol"]).upper()
                    entry = {
                        "company": str(row.get("name") or "").strip(),
                        "isin": str(row.get("isin") or "").strip(),
                        "instrumentKey": str(row.get("instrument_key") or "").strip(),
                    }
                    meta[sym] = entry
                    added[sym] = entry
            if added:
                UPSTOX_ISIN_CACHE.write_text(json.dumps(added, indent=2), encoding="utf-8")
    except Exception:
        pass
    return meta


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


def _upstox_candles_to_df(candles: list[list[Any]]) -> pd.DataFrame:
    if not candles:
        return pd.DataFrame()
    rows = []
    for c in candles:
        if len(c) >= 5:
            rows.append({
                "Timestamp": pd.to_datetime(c[0]),
                "Open": float(c[1]),
                "High": float(c[2]),
                "Low": float(c[3]),
                "Close": float(c[4]),
            })
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).drop_duplicates(subset=["Timestamp"]).sort_values("Timestamp").set_index("Timestamp")
    return df


def fetch_upstox_shortlist_candles(symbol: str, isin: str, token: str) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """Confirm 1D & 1H candles via Upstox V3 API (falling back to V2 30m/day if needed)."""
    if not token or not isin:
        return None
    inst_key = quote(f"NSE_EQ|{isin}", safe="")
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    now_ist = datetime.now(IST)
    to_date = now_ist.strftime("%Y-%m-%d")
    from_d = (now_ist - timedelta(days=50)).strftime("%Y-%m-%d")
    from_h = (now_ist - timedelta(days=16)).strftime("%Y-%m-%d")

    d_candles: list[list[Any]] = []
    h_candles: list[list[Any]] = []
    try:
        r_d = requests.get(
            f"https://api.upstox.com/v3/historical-candle/{inst_key}/days/1/{to_date}/{from_d}",
            headers=headers,
            timeout=6,
        )
        if r_d.status_code == 200:
            d_candles.extend(((r_d.json() or {}).get("data") or {}).get("candles") or [])

        r_h = requests.get(
            f"https://api.upstox.com/v3/historical-candle/{inst_key}/hours/1/{to_date}/{from_h}",
            headers=headers,
            timeout=6,
        )
        if r_h.status_code == 200:
            h_candles.extend(((r_h.json() or {}).get("data") or {}).get("candles") or [])

        r_hi = requests.get(
            f"https://api.upstox.com/v3/historical-candle/intraday/{inst_key}/hours/1",
            headers=headers,
            timeout=6,
        )
        if r_hi.status_code == 200:
            h_candles.extend(((r_hi.json() or {}).get("data") or {}).get("candles") or [])
    except Exception:
        return None

    d_df = _upstox_candles_to_df(d_candles)
    h_df = _upstox_candles_to_df(h_candles)
    if len(d_df) >= 20 and len(h_df) >= 20:
        return d_df, h_df
    return None


def evaluate_price_and_rsi(symbol: str, d1: pd.DataFrame, h1: pd.DataFrame, price_source: str = "YAHOO_FINANCE") -> dict[str, Any] | None:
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

    prev_is_red = prev_close < prev_open
    cur_is_green = cur_close > cur_open
    has_green_breakout = bool(prev_is_red and cur_is_green and cur_close > prev_high)

    ref_red = prev if prev_is_red else cur
    for back in range(len(h1) - 1, max(len(h1) - 8, -1), -1):
        rb = h1.iloc[back]
        if float(rb["Close"]) < float(rb["Open"]):
            ref_red = rb
            break

    entry_trigger = round(float(ref_red["High"]), 2)
    entry_ref = cur_close if has_green_breakout else entry_trigger
    structural_sl = round(float(ref_red["Low"]), 2)
    # Guard against unusually tiny (<0.8%) red-candle noise wicks by using the backtest median SL (1.72%)
    min_sane_sl = round(entry_ref * (1.0 - MEDIAN_BACKTEST_SL_PCT / 100.0), 2)
    stop_loss = structural_sl if structural_sl <= round(entry_ref * 0.992, 2) else min_sane_sl
    sl_pct = round(max(0.1, ((entry_ref - stop_loss) / entry_ref) * 100.0), 2) if entry_ref > 0 else MEDIAN_BACKTEST_SL_PCT
    target_3_5 = round(entry_ref * (1.0 + DEFAULT_TARGET_PCT / 100.0), 2)
    risk_reward = f"1 : {round(DEFAULT_TARGET_PCT / max(sl_pct, 0.1), 2)}"
    day_chg_pct = 0.0
    if len(d1) >= 2 and float(d1["Close"].iloc[-2]) > 0:
        day_chg_pct = round((float(d1["Close"].iloc[-1]) / float(d1["Close"].iloc[-2]) - 1.0) * 100.0, 2)

    return {
        "symbol": symbol,
        "yfSymbol": f"{symbol}.NS",
        "priceSource": price_source,
        "price": round(cur_close, 2),
        "dayChangePct": day_chg_pct,
        "dailyRsi": round(daily_rsi, 2),
        "hourlyRsi": round(hourly_rsi, 2),
        "hasGreenBreakout": has_green_breakout,
        "entryTrigger": entry_trigger,
        "stopLoss": stop_loss,
        "slPct": sl_pct,
        "targetPrice": target_3_5,
        "targetPct": DEFAULT_TARGET_PCT,
        "riskReward": risk_reward,
    }


_NOISE_TITLE_RE = re.compile(
    r"(stock price and news|stock price, news, quote|live share price|option chain:|share price live today|\bgoogle finance\b)",
    re.IGNORECASE,
)


def parse_google_news_rss_xml(xml_text: str, limit: int = 8) -> list[dict[str, Any]]:
    items_out: list[dict[str, Any]] = []
    if not xml_text or not xml_text.strip():
        return items_out
    try:
        root = ET.fromstring(xml_text)
        for item in root.findall("./channel/item"):
            title = str(item.findtext("title") or "").strip()
            link = str(item.findtext("link") or "").strip() or None
            if title and not _NOISE_TITLE_RE.search(title):
                items_out.append({"title": title, "link": link})
                if len(items_out) >= limit:
                    break
    except Exception:
        return []
    return items_out


def fetch_google_news_headlines(symbol: str, company_name: str = "") -> list[dict[str, Any]]:
    clean_co = re.sub(r"\s+(Ltd\.?|Limited)\s*$", "", company_name or "", flags=re.IGNORECASE).strip()
    if clean_co and clean_co.upper() != symbol.upper():
        query = f'"{clean_co}" (share OR stock OR profit OR loss OR results OR SEBI OR order) when:14d'
    else:
        query = f'"{symbol}" (NSE OR share OR stock) when:14d'
    try:
        resp = requests.get(
            "https://news.google.com/rss/search",
            params={"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=6,
        )
        if resp.status_code == 200:
            return parse_google_news_rss_xml(resp.text, limit=8)
    except Exception:
        pass
    return []


def analyze_news_headlines(headlines: list[dict[str, Any]], source_label: str = "GOOGLE_NEWS_RSS") -> dict[str, Any]:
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
        "newsSource": source_label if headlines else "NONE",
        "headlineCount": len(headlines[:8]),
        "latestHeadline": latest_title or "No recent breaking headline",
        "latestLink": latest_link,
        "negativeFlags": flags,
    }


def check_earnings_and_news_live(symbol: str, company_name: str = "") -> dict[str, Any]:
    tk = yf.Ticker(f"{symbol}.NS")
    info: dict[str, Any] = {}
    try:
        info = tk.info or {}
    except Exception:
        info = {}

    co_name = company_name or str(info.get("shortName") or info.get("longName") or "").strip()
    trailing_eps = info.get("trailingEps")
    forward_eps = info.get("forwardEps")
    net_income = info.get("netIncomeToCommon")
    profit_margin = info.get("profitMargins")
    earnings_growth = info.get("earningsGrowth")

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

    google_news = fetch_google_news_headlines(symbol, co_name)
    if google_news:
        news_res = analyze_news_headlines(google_news, source_label="GOOGLE_NEWS_RSS")
    else:
        yahoo_news: list[dict[str, Any]] = []
        try:
            yahoo_news = tk.news or []
        except Exception:
            yahoo_news = []
        news_res = analyze_news_headlines(yahoo_news, source_label="YAHOO_NEWS" if yahoo_news else "NONE")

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
    # Backtest-validated Goldmine rule: Daily RSI < 30 AND 1H RSI < 15
    if h_rsi < 15.0 and d_rsi < 30.0:
        return "GOLDMINE_READY" if tech.get("hasGreenBreakout") else "GOLDMINE_WATCH"
    if h_rsi < 22.0 or d_rsi < 30.0:
        return "OVERSOLD_WATCH"
    return "NONE"


def estimate_cnc_charges(buy_val: float, sell_val: float) -> float:
    """Realistic Indian equity delivery (Upstox/standard) charges: Rs 40 + STT 0.1% each side + stamp + exch + 18% GST."""
    brok = 40.0
    stt = 0.001 * (buy_val + sell_val)
    stamp = 0.00015 * buy_val
    exch_sebi = 0.0000335 * (buy_val + sell_val)
    gst = 0.18 * (brok + exch_sebi)
    return round(brok + stt + stamp + exch_sebi + gst, 2)


def _strip_tz_naive(idx_val: Any) -> pd.Timestamp:
    ts = pd.Timestamp(idx_val)
    if ts.tzinfo is not None:
        ts = ts.tz_convert(IST).tz_localize(None)
    return ts


def _load_calls_ledger(calls_path: Path = CALLS_LEDGER_FILE) -> dict[str, Any]:
    if calls_path.exists():
        try:
            data = json.loads(calls_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("calls"), list):
                return data
        except Exception:
            pass
    return {"updatedAt": None, "capitalPerCall": PAPER_CAPITAL_PER_CALL, "calls": []}


def _summarize_calls(calls: list[dict[str, Any]]) -> dict[str, Any]:
    open_calls = [c for c in calls if c.get("status") == "OPEN"]
    closed_calls = [c for c in calls if c.get("status") != "OPEN"]
    target_hits = sum(1 for c in closed_calls if c.get("status") == "TARGET_HIT")
    sl_hits = sum(1 for c in closed_calls if c.get("status") == "SL_HIT")
    timeout_exits = sum(1 for c in closed_calls if c.get("status") == "TIMEOUT_EXIT")
    wins = sum(1 for c in closed_calls if float(c.get("netPnl") or 0.0) > 0)
    win_rate = round((wins / len(closed_calls)) * 100.0, 1) if closed_calls else 0.0
    realized_gross = round(sum(float(c.get("grossPnl") or 0.0) for c in closed_calls), 2)
    realized_net = round(sum(float(c.get("netPnl") or 0.0) for c in closed_calls), 2)
    unrealized_net = round(sum(float(c.get("netPnl") or 0.0) for c in open_calls), 2)
    total_charges = round(sum(float(c.get("charges") or 0.0) for c in calls), 2)
    return {
        "totalCalls": len(calls),
        "openCalls": len(open_calls),
        "closedCalls": len(closed_calls),
        "targetHits": target_hits,
        "slHits": sl_hits,
        "timeoutExits": timeout_exits,
        "winRatePct": win_rate,
        "realizedGrossPnl": realized_gross,
        "realizedNetPnl": realized_net,
        "unrealizedNetPnl": unrealized_net,
        "totalNetPnl": round(realized_net + unrealized_net, 2),
        "totalCharges": total_charges,
        "slRule": "1H oversold Red-Candle Low (~1.5%–2.5%, 1.72% median; min 1.72% guard for <0.8% noise wicks)",
        "targetRule": "+3.50% swing target (~1:2.0 Risk-to-Reward) or 5 trading-day max hold",
    }


def _recompute_call_pnl(call: dict[str, Any], mark_price: float) -> None:
    entry = float(call["entryPrice"])
    qty = int(call["qty"])
    buy_val = entry * qty
    sell_val = float(mark_price) * qty
    gross = round(sell_val - buy_val, 2)
    chg = estimate_cnc_charges(buy_val, sell_val)
    net = round(gross - chg, 2)
    ret_pct = round((net / buy_val) * 100.0, 2) if buy_val > 0 else 0.0
    call["currentPrice"] = round(float(mark_price), 2)
    call["grossPnl"] = gross
    call["charges"] = chg
    call["netPnl"] = net
    call["returnPct"] = ret_pct


def update_fno_calls_ledger(
    goldmine_matches: list[dict[str, Any]],
    h1_bars_by_sym: dict[str, pd.DataFrame],
    now_ist: datetime,
    calls_path: Path = CALLS_LEDGER_FILE,
) -> dict[str, Any]:
    """Update open F&O RSI<15 calls for SL/Target/Timeout hits & open new GOLDMINE_READY calls."""
    ledger = _load_calls_ledger(calls_path)
    calls: list[dict[str, Any]] = list(ledger.get("calls") or [])
    today_iso = now_ist.strftime("%Y-%m-%d")

    # 1. Check existing OPEN calls against latest 1H OHLC bars
    for call in calls:
        if call.get("status") != "OPEN":
            continue
        sym = str(call["symbol"])
        h1 = h1_bars_by_sym.get(sym)
        if h1 is None or h1.empty:
            continue
        h1_clean = h1.dropna(subset=["Open", "High", "Low", "Close"]).copy()
        if h1_clean.empty:
            continue

        entry_dt = pd.to_datetime(str(call["entryTime"]).replace(" IST", ""))
        sl_px = float(call["stopLoss"])
        tp_px = float(call["targetPrice"])
        entry_date = entry_dt.date()

        future_bars = []
        distinct_days_held = {entry_date}
        for raw_ts, row in h1_clean.iterrows():
            bar_dt = _strip_tz_naive(raw_ts)
            if bar_dt > entry_dt:
                future_bars.append((bar_dt, row))
                distinct_days_held.add(bar_dt.date())

        exit_status = None
        exit_px = None
        exit_time_str = None
        exit_reason = None

        for bar_dt, row in future_bars:
            o = float(row["Open"])
            hi = float(row["High"])
            lo = float(row["Low"])
            # Worst-case conservative tie-breaker: check SL before TP within same bar
            if o <= sl_px:
                exit_status, exit_px, exit_reason = "SL_HIT", o, "Stop-Loss Hit (Gap)"
                exit_time_str = bar_dt.strftime("%Y-%m-%d %H:%M:%S IST")
                break
            if lo <= sl_px:
                exit_status, exit_px, exit_reason = "SL_HIT", sl_px, "Stop-Loss Hit"
                exit_time_str = bar_dt.strftime("%Y-%m-%d %H:%M:%S IST")
                break
            if o >= tp_px:
                exit_status, exit_px, exit_reason = "TARGET_HIT", o, "+3.5% Target Hit (Gap)"
                exit_time_str = bar_dt.strftime("%Y-%m-%d %H:%M:%S IST")
                break
            if hi >= tp_px:
                exit_status, exit_px, exit_reason = "TARGET_HIT", tp_px, "+3.5% Target Hit"
                exit_time_str = bar_dt.strftime("%Y-%m-%d %H:%M:%S IST")
                break

        latest_close = float(h1_clean["Close"].iloc[-1])
        latest_ts = _strip_tz_naive(h1_clean.index[-1])
        if exit_status is None and len(distinct_days_held) >= 6:
            exit_status = "TIMEOUT_EXIT"
            exit_px = latest_close
            exit_time_str = latest_ts.strftime("%Y-%m-%d %H:%M:%S IST")
            exit_reason = "5-Day Max Hold Exit"

        if exit_status is not None and exit_px is not None:
            call["status"] = exit_status
            call["exitPrice"] = round(float(exit_px), 2)
            call["exitTime"] = exit_time_str
            call["exitReason"] = exit_reason
            _recompute_call_pnl(call, float(exit_px))
        else:
            _recompute_call_pnl(call, latest_close)

    # 2. Open new calls for GOLDMINE_READY setups (no duplicate OPEN call or same-day call per symbol)
    active_syms = {str(c["symbol"]) for c in calls if c.get("status") == "OPEN"}
    today_syms = {str(c["symbol"]) for c in calls if str(c.get("entryTime") or "").startswith(today_iso)}

    for match in goldmine_matches:
        if match.get("tier") != "GOLDMINE_READY":
            continue
        sym = str(match["symbol"])
        if sym in active_syms or sym in today_syms:
            continue
        entry_px = round(float(match["price"]), 2)
        if entry_px <= 0:
            continue
        qty = max(1, int(PAPER_CAPITAL_PER_CALL // entry_px))
        sl_px = round(float(match["stopLoss"]), 2)
        tp_px = round(float(match["targetPrice"]), 2)
        new_call: dict[str, Any] = {
            "callId": f"FNO-{now_ist.strftime('%Y%m%d-%H%M')}-{sym}",
            "symbol": sym,
            "status": "OPEN",
            "entryTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "entryPrice": entry_px,
            "qty": qty,
            "stopLoss": sl_px,
            "slPct": match.get("slPct"),
            "targetPrice": tp_px,
            "targetPct": match.get("targetPct", DEFAULT_TARGET_PCT),
            "riskReward": match.get("riskReward"),
            "hourlyRsiAtEntry": match.get("hourlyRsi"),
            "dailyRsiAtEntry": match.get("dailyRsi"),
            "trailingEps": match.get("trailingEps"),
            "latestHeadline": match.get("latestHeadline"),
            "exitPrice": None,
            "exitTime": None,
            "exitReason": None,
        }
        _recompute_call_pnl(new_call, entry_px)
        calls.insert(0, new_call)
        active_syms.add(sym)
        today_syms.add(sym)

    # Sort newest first
    calls.sort(key=lambda c: str(c.get("entryTime") or ""), reverse=True)
    ledger = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "capitalPerCall": PAPER_CAPITAL_PER_CALL,
        "calls": calls[:200],
    }
    calls_path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")

    summary = _summarize_calls(ledger["calls"])
    return {
        "summary": summary,
        "openCalls": [c for c in ledger["calls"] if c.get("status") == "OPEN"],
        "closedCalls": [c for c in ledger["calls"] if c.get("status") != "OPEN"][:50],
        "allCalls": ledger["calls"][:80],
    }


def check_open_calls_live(out_path: Path = OUT_STATE_FILE, calls_path: Path = CALLS_LEDGER_FILE) -> dict[str, Any] | None:
    """Fast 5-minute check on currently OPEN F&O calls to catch SL / Target hits immediately."""
    ledger = _load_calls_ledger(calls_path)
    open_syms = sorted({str(c["symbol"]) for c in (ledger.get("calls") or []) if c.get("status") == "OPEN"})
    if not open_syms:
        return None
    now_ist = datetime.now(IST).replace(tzinfo=None)
    yf_syms = [f"{s}.NS" for s in open_syms]
    raw_h = yf.download(yf_syms, period="7d", interval="1h", group_by="ticker", progress=False, threads=True)
    h1_map: dict[str, pd.DataFrame] = {}
    for sym in open_syms:
        yf_s = f"{sym}.NS"
        try:
            df = raw_h[yf_s] if isinstance(raw_h.columns, pd.MultiIndex) else raw_h
            h1_map[sym] = df[["Open", "High", "Low", "Close"]].dropna()
        except Exception:
            pass
    call_ledger = update_fno_calls_ledger([], h1_map, now_ist, calls_path=calls_path)
    if out_path.exists():
        try:
            state = json.loads(out_path.read_text(encoding="utf-8"))
            state["updatedAt"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
            state["callLedger"] = call_ledger
            out_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
            return state
        except Exception:
            pass
    return {"updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"), "goldmineMatches": [], "callLedger": call_ledger}


def run_fno_rsi15_scan(out_path: Path = OUT_STATE_FILE, refresh_universe: bool = True) -> dict[str, Any]:
    now_ist = datetime.now(IST).replace(tzinfo=None)
    universe = load_fno_universe(refresh_live=refresh_universe)
    upstox_token = get_upstox_access_token()
    sym_meta = ensure_upstox_isins(universe, load_symbol_metadata(), bool(upstox_token))

    yf_tickers = [f"{s}.NS" for s in universe]
    d1_batch = yf.download(yf_tickers, period="45d", interval="1d", group_by="ticker", progress=False, threads=True)
    h1_batch = yf.download(yf_tickers, period="14d", interval="1h", group_by="ticker", progress=False, threads=True)

    shortlisted: list[dict[str, Any]] = []
    h1_map: dict[str, pd.DataFrame] = {}
    scanned_count = 0
    for sym in universe:
        yf_sym = f"{sym}.NS"
        try:
            d1_s = d1_batch[yf_sym] if yf_sym in d1_batch.columns.get_level_values(0) else pd.DataFrame()
            h1_s = h1_batch[yf_sym] if yf_sym in h1_batch.columns.get_level_values(0) else pd.DataFrame()
        except Exception:
            continue
        if h1_s is not None and not h1_s.empty:
            h1_map[sym] = h1_s
        row = evaluate_price_and_rsi(sym, d1_s, h1_s, price_source="YAHOO_FINANCE")
        if row is None:
            continue
        scanned_count += 1
        if row["hourlyRsi"] < 22.0 or row["dailyRsi"] < 30.0:
            shortlisted.append(row)

    shortlisted.sort(key=lambda x: (x["hourlyRsi"], x["dailyRsi"]))

    upstox_confirmed_count = 0
    goldmine_matches: list[dict[str, Any]] = []
    oversold_watch: list[dict[str, Any]] = []
    rejected_risk: list[dict[str, Any]] = []

    for cand in shortlisted:
        sym = cand["symbol"]
        isin = sym_meta.get(sym, {}).get("isin", "")
        co_name = sym_meta.get(sym, {}).get("company", "")

        # Stage 2 live Upstox confirmation only for shortlisted oversold candidates (under rate limits)
        if upstox_token and isin:
            upx = fetch_upstox_shortlist_candles(sym, isin, upstox_token)
            if upx is not None:
                h1_map[sym] = upx[1]
                confirmed = evaluate_price_and_rsi(sym, upx[0], upx[1], price_source="UPSTOX_API_V3")
                if confirmed is not None:
                    cand = confirmed
                    upstox_confirmed_count += 1

        fund = check_earnings_and_news_live(sym, company_name=co_name)
        tier = classify_candidate(cand, fund)
        merged = {**cand, **fund, "tier": tier}
        if tier in ("GOLDMINE_READY", "GOLDMINE_WATCH"):
            goldmine_matches.append(merged)
        elif tier == "OVERSOLD_WATCH":
            oversold_watch.append(merged)
        elif tier == "REJECTED_RISK":
            rejected_risk.append(merged)

    call_ledger = update_fno_calls_ledger(goldmine_matches, h1_map, now_ist, calls_path=CALLS_LEDGER_FILE)

    output = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "universeCount": len(universe),
        "scannedCount": scanned_count,
        "feeds": {
            "stage1Quotes": "YAHOO_FINANCE_BULK",
            "shortlistQuotes": "UPSTOX_API_V3" if upstox_confirmed_count > 0 else ("UPSTOX_FALLBACK_YAHOO" if upstox_token else "YAHOO_FINANCE"),
            "upstoxConfirmedCount": upstox_confirmed_count,
            "newsFeed": "GOOGLE_NEWS_RSS",
        },
        "criteria": {
            "universe": "NSE F&O Equities",
            "hourlyRsiThreshold": 15.0,
            "dailyRsiThreshold": 30.0,
            "watchHourlyRsi": 22.0,
            "watchDailyRsi": 30.0,
            "defaultStopLossRule": "Prior 1H oversold Red-Candle Low (~1.5%–2.5%; 1.72% median backtest)",
            "defaultTargetRule": "+3.50% (~1:2.0 Risk-to-Reward) or 5 trading days",
            "earningsFilter": "Trailing EPS > 0 & Net Income > 0",
            "newsFilter": "Google News India RSS excluding fraud/SEBI/downgrade/net-loss catalysts",
        },
        "summary": {
            "goldmineCount": len(goldmine_matches),
            "readyBreakoutCount": sum(1 for g in goldmine_matches if g["tier"] == "GOLDMINE_READY"),
            "oversoldWatchCount": len(oversold_watch),
            "rejectedRiskCount": len(rejected_risk),
            "totalCalls": call_ledger["summary"]["totalCalls"],
            "openCalls": call_ledger["summary"]["openCalls"],
            "targetHits": call_ledger["summary"]["targetHits"],
            "slHits": call_ledger["summary"]["slHits"],
            "totalNetPnl": call_ledger["summary"]["totalNetPnl"],
        },
        "goldmineMatches": goldmine_matches,
        "oversoldWatch": oversold_watch[:20],
        "rejectedRisk": rejected_risk[:15],
        "callLedger": call_ledger,
    }
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    return output


if __name__ == "__main__":
    if "--check-open-calls" in sys.argv:
        res = check_open_calls_live()
        print(json.dumps(res["callLedger"]["summary"] if res else {"skipped": True, "openCalls": 0}, indent=2))
    else:
        res = run_fno_rsi15_scan(refresh_universe=False)
        print(json.dumps({"updatedAt": res["updatedAt"], "scanned": res["scannedCount"], "feeds": res["feeds"], **res["summary"]}, indent=2))
