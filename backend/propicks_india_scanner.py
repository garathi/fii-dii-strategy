"""India ProPicks AI Monitor: -15% drop flags, Added/Removed diffs, and Short-Term Swing Ranker."""

from datetime import datetime, time
import json
import math
from pathlib import Path
from typing import Any, Optional
import zoneinfo

import numpy as np
import pandas as pd
import yfinance as yf

from nse_calendar import is_nse_trading_day

IST = zoneinfo.ZoneInfo("Asia/Kolkata")
BACKEND_DIR = Path(__file__).resolve().parent
BASELINE_FILE = BACKEND_DIR / "india_propicks_baseline.json"
STATE_FILE = BACKEND_DIR / "propicks_india_state.json"
SWING_POSITIONS_FILE = BACKEND_DIR / "propicks_swing_positions.json"
SWING_CAPITAL_PER_TRADE = 100_000.0
MAX_OPEN_SWING_POSITIONS = 5


def estimate_equity_swing_charges(buy_val: float, sell_val: float) -> float:
    """Realistic 2026 Indian equity delivery/swing charges: Rs 20/order + 0.1% STT + NSE + SEBI + Stamp + GST."""
    brokerage = 40.0  # Rs 20 buy + Rs 20 sell
    stt = (buy_val + sell_val) * 0.001
    nse = (buy_val + sell_val) * 0.0000297
    sebi = (buy_val + sell_val) * 0.000001
    stamp = buy_val * 0.00015
    gst = 0.18 * (brokerage + nse + sebi)
    return round(brokerage + stt + nse + sebi + stamp + gst, 2)


def update_swing_positions(
    ranked_picks: list[dict[str, Any]],
    now_ist: datetime,
    swing_path: Path = SWING_POSITIONS_FILE,
    trading_days_only: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Maintain paper swing trades for Score>=75 STRONG SWING BUY stocks and compute exact P&L."""
    if swing_path.exists():
        try:
            ledger = json.loads(swing_path.read_text(encoding="utf-8"))
        except Exception:
            ledger = {"openPositions": [], "closedTrades": []}
    else:
        ledger = {"openPositions": [], "closedTrades": []}

    price_map = {p["symbol"]: p for p in ranked_picks}
    exit_events: list[dict[str, Any]] = []
    still_open: list[dict[str, Any]] = []

    for pos in ledger.get("openPositions", []):
        sym = pos["symbol"]
        cur = price_map.get(sym)
        cur_px = float(cur["currentPrice"]) if cur else float(pos["currentPrice"])
        pos["currentPrice"] = round(cur_px, 2)

        exit_reason = None
        if cur_px <= float(pos["stopLoss"]):
            exit_reason = "SWING_STOP_LOSS"
        elif cur_px >= float(pos["target"]):
            exit_reason = "SWING_TARGET_HIT"

        buy_val = float(pos["entryPrice"]) * int(pos["qty"])
        sell_val = cur_px * int(pos["qty"])
        charges = estimate_equity_swing_charges(buy_val, sell_val)
        gross = round(sell_val - buy_val, 2)
        net = round(gross - charges, 2)

        if exit_reason:
            closed = {
                "symbol": sym,
                "name": pos["name"],
                "entryDate": pos["entryDate"],
                "exitDate": now_ist.strftime("%Y-%m-%d %H:%M IST"),
                "qty": pos["qty"],
                "entryPrice": pos["entryPrice"],
                "exitPrice": round(cur_px, 2),
                "exitReason": exit_reason,
                "grossPnl": gross,
                "charges": charges,
                "netPnl": net,
                "returnPct": round(((cur_px / float(pos["entryPrice"])) - 1.0) * 100.0, 2),
            }
            ledger.setdefault("closedTrades", []).append(closed)
            exit_events.append(closed)
        else:
            pos["unrealizedGrossPnl"] = gross
            pos["estimatedCharges"] = charges
            pos["unrealizedNetPnl"] = net
            pos["returnPct"] = round(((cur_px / float(pos["entryPrice"])) - 1.0) * 100.0, 2)
            still_open.append(pos)

    open_syms = {p["symbol"] for p in still_open}
    can_enter_today = (not trading_days_only) or (
        is_nse_trading_day(now_ist.date()) and time(9, 20) <= now_ist.time() <= time(15, 25)
    )
    # Enter highest-scoring STRONG SWING BUY stocks up to MAX_OPEN_SWING_POSITIONS
    for p in ranked_picks:
        if not can_enter_today:
            break
        if len(still_open) >= MAX_OPEN_SWING_POSITIONS:
            break
        if p["symbol"] in open_syms:
            continue
        if p["signal"] == "STRONG SWING BUY" and p["shortTermScore"] >= 75 and p["currentPrice"] > 0:
            qty = max(1, int(SWING_CAPITAL_PER_TRADE // float(p["currentPrice"])))
            still_open.append({
                "symbol": p["symbol"],
                "name": p["name"],
                "entryDate": now_ist.strftime("%Y-%m-%d %H:%M IST"),
                "qty": qty,
                "entryPrice": round(float(p["currentPrice"]), 2),
                "currentPrice": round(float(p["currentPrice"]), 2),
                "stopLoss": round(float(p["stopLoss"]), 2),
                "target": round(float(p["target"]), 2),
                "unrealizedGrossPnl": 0.0,
                "estimatedCharges": estimate_equity_swing_charges(float(p["currentPrice"]) * qty, float(p["currentPrice"]) * qty),
                "unrealizedNetPnl": -estimate_equity_swing_charges(float(p["currentPrice"]) * qty, float(p["currentPrice"]) * qty),
                "returnPct": 0.0,
            })
            open_syms.add(p["symbol"])

    ledger["openPositions"] = still_open
    ledger["closedTrades"] = ledger.get("closedTrades", [])[-100:]
    swing_path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")

    closed = ledger["closedTrades"]
    wins = [t for t in closed if t["netPnl"] > 0]
    realized_net = round(sum(float(t["netPnl"]) for t in closed), 2)
    realized_gross = round(sum(float(t["grossPnl"]) for t in closed), 2)
    realized_charges = round(sum(float(t["charges"]) for t in closed), 2)
    open_mtm_net = round(sum(float(p["unrealizedNetPnl"]) for p in still_open), 2)
    total_net = round(realized_net + open_mtm_net, 2)
    allocated_cap = SWING_CAPITAL_PER_TRADE * MAX_OPEN_SWING_POSITIONS

    summary = {
        "allocatedSwingCapital": allocated_cap,
        "capitalPerTrade": SWING_CAPITAL_PER_TRADE,
        "openCount": len(still_open),
        "closedCount": len(closed),
        "winRatePct": round((len(wins) / len(closed) * 100.0), 1) if closed else 0.0,
        "realizedGrossPnl": realized_gross,
        "realizedCharges": realized_charges,
        "realizedNetPnl": realized_net,
        "openMtmNetPnl": open_mtm_net,
        "totalNetPnl": total_net,
        "roiPct": round((total_net / allocated_cap * 100.0), 2) if allocated_cap > 0 else 0.0,
    }
    return ledger, exit_events, summary


def _compute_rsi(series: pd.Series, period: int = 14) -> float:
    if len(series) < period + 2:
        return 50.0
    delta = series.diff()
    gain = delta.clip(lower=0.0).rolling(period).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period).mean()
    last_gain = float(gain.iloc[-1])
    last_loss = float(loss.iloc[-1])
    if last_loss <= 1e-9:
        return 100.0 if last_gain > 0 else 50.0
    rs = last_gain / last_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 1)


def _fetch_live_technicals(yf_symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Batch-download 6-month daily history + fast_info for all unique Indian tickers."""
    unique_syms = sorted(set(s for s in yf_symbols if s))
    out: dict[str, dict[str, Any]] = {}
    if not unique_syms:
        return out

    try:
        df = yf.download(
            unique_syms,
            period="6mo",
            interval="1d",
            group_by="ticker",
            progress=False,
            threads=True,
        )
    except Exception:
        df = pd.DataFrame()

    for sym in unique_syms:
        try:
            if df.empty:
                continue
            sub = df[sym] if isinstance(df.columns, pd.MultiIndex) and sym in df.columns.levels[0] else df
            sub = sub.dropna(subset=["Close"])
            if sub.empty or len(sub) < 5:
                continue
            closes = sub["Close"].astype(float)
            last_dt = pd.to_datetime(sub.index[-1]).date()
            cmp_px = float(closes.iloc[-1])
            # Try fast_info and 1m intraday for freshest quote
            try:
                fp = yf.Ticker(sym).fast_info.get("lastPrice")
                if fp is not None and float(fp) > 0:
                    cmp_px = float(fp)
            except Exception:
                pass

            dma20 = float(closes.rolling(20).mean().iloc[-1]) if len(closes) >= 20 else cmp_px
            dma50 = float(closes.rolling(50).mean().iloc[-1]) if len(closes) >= 50 else dma20
            rsi14 = _compute_rsi(closes, 14)
            ret5d = ((cmp_px / float(closes.iloc[-6])) - 1.0) * 100.0 if len(closes) >= 6 else 0.0
            ret20d = ((cmp_px / float(closes.iloc[-21])) - 1.0) * 100.0 if len(closes) >= 21 else 0.0

            vol_ratio = 1.0
            if "Volume" in sub.columns and len(sub) >= 20:
                vols = sub["Volume"].astype(float)
                avg20v = float(vols.tail(20).mean())
                if avg20v > 0:
                    vol_ratio = round(float(vols.iloc[-1]) / avg20v, 2)

            low10 = float(sub["Low"].astype(float).tail(10).min()) if "Low" in sub.columns else cmp_px * 0.94

            out[sym] = {
                "cmp": round(cmp_px, 2),
                "lastTradeDate": last_dt.isoformat(),
                "dma20": round(dma20, 2),
                "dma50": round(dma50, 2),
                "rsi14": rsi14,
                "ret5dPct": round(ret5d, 2),
                "ret20dPct": round(ret20d, 2),
                "volRatio": vol_ratio,
                "low10d": round(low10, 2),
                "liveSource": "YAHOO_FINANCE",
            }
        except Exception:
            continue

    # Optional NSE India fallback ONLY for any .NS tickers Yahoo missed
    missing_ns = [s for s in unique_syms if s not in out and s.endswith(".NS")]
    if missing_ns:
        try:
            import requests
            sess = requests.Session()
            hdrs = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
            sess.get("https://www.nseindia.com", headers=hdrs, timeout=3)
            for sym in missing_ns:
                nse_sym = sym[:-3]
                try:
                    r = sess.get(f"https://www.nseindia.com/api/quote-equity?symbol={nse_sym}", headers=hdrs, timeout=3)
                    if r.ok:
                        px = r.json().get("priceInfo", {}).get("lastPrice")
                        if px and float(px) > 0:
                            c = round(float(px), 2)
                            out[sym] = {
                                "cmp": c,
                                "lastTradeDate": datetime.now(IST).date().isoformat(),
                                "dma20": c, "dma50": c, "rsi14": 50.0,
                                "ret5dPct": 0.0, "ret20dPct": 0.0, "volRatio": 1.0,
                                "low10d": round(c * 0.94, 2),
                                "liveSource": "NSE_INDIA",
                            }
                except Exception:
                    continue
        except Exception:
            pass
    return out


def _clean_pct_or_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace("%", "").replace(",", "").replace("₹", "").replace("$", "")
    if not s or s.lower() in ("nan", "none", "-", "n/a", "null"):
        return None
    try:
        f = float(s)
        return None if math.isnan(f) else round(f, 2)
    except Exception:
        return None


def parse_investingpro_csv(csv_text: str, basket_code: str = "PRO_SCREENER", basket_name: str = "InvestingPro Screener Sync") -> dict[str, Any]:
    """Parse an exported InvestingPro Screener/Watchlist CSV into a basket payload."""
    import csv as _csv
    import io as _io

    reader = _csv.DictReader(_io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV has no header row")

    cols = {c.strip().lower(): c for c in reader.fieldnames if c}

    def _pick(row: dict, *candidates: str) -> Any:
        for cand in candidates:
            for lc, orig in cols.items():
                if cand in lc:
                    return row.get(orig)
        return None

    stocks: list[dict[str, Any]] = []
    for row in reader:
        raw_sym = str(_pick(row, "symbol", "ticker") or "").strip().upper()
        if not raw_sym:
            continue
        # Normalize NSE:RELIANCE / BOM:500325 / RELIANCE.NS -> RELIANCE
        clean_sym = raw_sym.split(":")[-1].replace(".NS", "").replace(".BO", "").strip()
        yf_sym = f"{clean_sym}.BO" if clean_sym.isdigit() else f"{clean_sym}.NS"
        name = str(_pick(row, "name", "company") or clean_sym).strip()
        price = _clean_pct_or_float(_pick(row, "price", "last", "cmp")) or 0.0
        entry_px = _clean_pct_or_float(_pick(row, "entry", "recommend")) or price
        fv_upside = _clean_pct_or_float(_pick(row, "fair value upside", "upside"))
        health = _clean_pct_or_float(_pick(row, "health", "financial health"))
        ret_pct = _clean_pct_or_float(_pick(row, "return", "change")) or 0.0
        if entry_px <= 0:
            continue
        stocks.append({
            "symbol": clean_sym,
            "yf": yf_sym,
            "name": name,
            "entryPrice": entry_px,
            "reportedPrice": price if price > 0 else entry_px,
            "reportedReturnPct": ret_pct,
            "addedDate": datetime.now(IST).date().isoformat(),
            "isNewAdd": True,
            "fairValueUpsidePct": fv_upside,
            "healthScore": health,
        })

    if not stocks:
        raise ValueError("No valid stock rows found in CSV")

    return {
        "code": basket_code,
        "name": basket_name,
        "frequency": "Custom Sync",
        "lastRebalance": datetime.now(IST).date().isoformat(),
        "stocks": stocks,
    }


def score_short_term_stock(
    baskets_count: int,
    is_new_add: bool,
    return_from_entry_pct: float,
    tech: dict[str, Any],
    fair_value_upside_pct: Optional[float] = None,
    health_score: Optional[float] = None,
) -> tuple[int, str, float, float, str]:
    """Score a ProPicks AI stock (0-100) for short-term (1-6 week) swing investing.

    Combines multi-basket AI consensus, technical trend/RSI, and optional
    InvestingPro Premier Fair Value Upside & Financial Health scores.
    """
    cmp_px = float(tech["cmp"])
    dma20 = float(tech["dma20"])
    dma50 = float(tech["dma50"])
    rsi = float(tech["rsi14"])
    ret5d = float(tech["ret5dPct"])
    vol_ratio = float(tech.get("volRatio", 1.0))
    low10d = float(tech.get("low10d", cmp_px * 0.94))

    score = 0
    reasons: list[str] = []

    # 1. Multi-basket AI conviction (up to 36 pts)
    overlap_pts = min(baskets_count * 12, 36)
    score += overlap_pts
    if baskets_count >= 2:
        reasons.append(f"In {baskets_count} AI baskets")

    # 2. Fresh rebalance addition (14 pts)
    if is_new_add:
        score += 14
        reasons.append("Fresh AI add")

    # 3. Trend alignment: Price > 20 DMA > 50 DMA (25 pts)
    above_20 = cmp_px > dma20
    above_50 = cmp_px > dma50
    if above_20 and dma20 >= dma50:
        score += 25
        reasons.append("Bullish 20>50 DMA")
    elif above_20:
        score += 15
        reasons.append("Above 20 DMA")
    elif above_50:
        score += 8
        reasons.append("Holding 50 DMA")
    else:
        score -= 10
        reasons.append("Below 20 & 50 DMA")

    # 4. RSI sweet spot (50-70 = strong momentum without overextension)
    if 50.0 <= rsi <= 70.0:
        score += 12
        reasons.append(f"Healthy RSI {rsi}")
    elif 42.0 <= rsi < 50.0 and above_50:
        score += 8
        reasons.append(f"Pullback RSI {rsi}")
    elif rsi > 76.0:
        score -= 8
        reasons.append(f"Overbought RSI {rsi}")
    elif rsi < 35.0:
        reasons.append(f"Oversold RSI {rsi}")

    # 5. Short-term 5-day flow + volume confirmation
    if 0.5 <= ret5d <= 8.0:
        score += 8
        reasons.append(f"5d +{ret5d}%")
    elif ret5d > 10.0:
        score -= 4
        reasons.append("Extended 5d spike")

    if vol_ratio >= 1.25 and ret5d > 0:
        score += 5
        reasons.append(f"Vol {vol_ratio}x")

    # 6. InvestingPro Premier Fundamentals (when synced from CSV/browser)
    if fair_value_upside_pct is not None:
        if fair_value_upside_pct >= 15.0:
            score += 10
            reasons.append(f"FV +{fair_value_upside_pct}%")
        elif fair_value_upside_pct >= 0.0:
            score += 5
            reasons.append(f"FV +{fair_value_upside_pct}%")
        elif fair_value_upside_pct <= -15.0:
            score -= 8
            reasons.append(f"Overvalued {fair_value_upside_pct}%")

    if health_score is not None:
        if health_score >= 3.5:
            score += 8
            reasons.append(f"Health {health_score}/5")
        elif health_score >= 2.5:
            score += 4
            reasons.append(f"Health {health_score}/5")
        elif health_score < 2.0:
            score -= 8
            reasons.append(f"Weak Health {health_score}/5")

    score = max(0, min(100, score))

    # Actionable swing classification
    if score >= 65 and above_20 and rsi <= 75.0:
        signal = "STRONG SWING BUY"
    elif return_from_entry_pct <= -15.0 and not above_20:
        signal = "FALLING KNIFE (WAIT FOR >20 DMA)"
    elif return_from_entry_pct <= -15.0 and above_20:
        signal = "OVERSOLD REVERSAL BUY"
    elif score >= 48 and above_50:
        signal = "PULLBACK WATCHLIST"
    elif rsi > 76.0:
        signal = "EXTENDED (TRAIL SL)"
    else:
        signal = "AVOID / WEAK TREND"

    # Swing stop-loss: tighter of 10-day low * 0.99 or 6% below CMP
    stop_loss = round(max(min(low10d * 0.99, cmp_px * 0.96), cmp_px * 0.92), 2)
    risk_pts = max(cmp_px - stop_loss, cmp_px * 0.03)
    target = round(cmp_px + 2.0 * risk_pts, 2)  # 1:2 Risk-Reward target

    return score, signal, stop_loss, target, " • ".join(reasons)


def scan_india_propicks(
    baseline_path: Path = BASELINE_FILE,
    state_path: Path = STATE_FILE,
    use_live_yahoo: bool = True,
    swing_path: Path = SWING_POSITIONS_FILE,
) -> dict[str, Any]:
    """Scan all 6 India ProPicks AI baskets, flag <= -15% drops, and rank short-term picks."""
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    baskets = baseline.get("baskets", [])
    now_ist = datetime.now(IST).replace(tzinfo=None)

    all_yf = [s.get("yf") for b in baskets for s in b.get("stocks", []) if s.get("yf")]
    live_tech = _fetch_live_technicals(all_yf) if use_live_yahoo else {}

    # Aggregate unique stocks across baskets to compute multi-basket consensus
    stock_agg: dict[str, dict[str, Any]] = {}
    below_15_flags: list[dict[str, Any]] = []
    near_15_watch: list[dict[str, Any]] = []
    basket_summaries: list[dict[str, Any]] = []

    for b in baskets:
        b_code = b["code"]
        b_name = b["name"]
        b_below15 = []
        enriched_stocks = []

        for s in b.get("stocks", []):
            sym = s["symbol"]
            yf_sym = s.get("yf", f"{sym}.NS")
            entry_px = float(s["entryPrice"])
            t = live_tech.get(yf_sym)
            if use_live_yahoo and t is None:
                # Strict live-only rule: never substitute old cached price as a live quote
                row = {
                    "basketCode": b_code,
                    "basketName": b_name,
                    "symbol": sym,
                    "yfSymbol": yf_sym,
                    "name": s["name"],
                    "entryPrice": round(entry_px, 2),
                    "currentPrice": None,
                    "returnFromEntryPct": None,
                    "addedDate": s.get("addedDate"),
                    "isNewAdd": bool(s.get("isNewAdd")),
                    "priceSource": "NO_LIVE_DATA",
                    "lastTradeDate": None,
                }
                enriched_stocks.append(row)
                continue

            cmp_px = float(t["cmp"]) if t else float(s["reportedPrice"])
            ret_pct = round(((cmp_px / entry_px) - 1.0) * 100.0, 2) if entry_px > 0 else float(s["reportedReturnPct"])

            row = {
                "basketCode": b_code,
                "basketName": b_name,
                "symbol": sym,
                "yfSymbol": yf_sym,
                "name": s["name"],
                "entryPrice": round(entry_px, 2),
                "currentPrice": round(cmp_px, 2),
                "returnFromEntryPct": ret_pct,
                "addedDate": s.get("addedDate"),
                "isNewAdd": bool(s.get("isNewAdd")),
                "priceSource": t.get("liveSource", "LIVE_YAHOO") if t else "OFFLINE_TEST_BASELINE",
                "lastTradeDate": t.get("lastTradeDate") if t else None,
            }
            enriched_stocks.append(row)

            if ret_pct <= -15.0:
                b_below15.append(row)
                below_15_flags.append(row)
            elif -15.0 < ret_pct <= -12.0:
                near_15_watch.append(row)

            agg = stock_agg.setdefault(
                sym,
                {
                    "symbol": sym,
                    "yfSymbol": yf_sym,
                    "name": s["name"],
                    "baskets": [],
                    "isNewAdd": False,
                    "bestEntryPrice": entry_px,
                    "worstReturnPct": ret_pct,
                    "currentPrice": cmp_px,
                    "priceSource": row["priceSource"],
                    "fairValueUpsidePct": s.get("fairValueUpsidePct"),
                    "healthScore": s.get("healthScore"),
                },
            )
            agg["baskets"].append(b_code)
            agg["isNewAdd"] = agg["isNewAdd"] or bool(s.get("isNewAdd"))
            agg["worstReturnPct"] = min(agg["worstReturnPct"], ret_pct)
            agg["currentPrice"] = cmp_px
            if s.get("fairValueUpsidePct") is not None:
                agg["fairValueUpsidePct"] = s.get("fairValueUpsidePct")
            if s.get("healthScore") is not None:
                agg["healthScore"] = s.get("healthScore")

        basket_summaries.append({
            "code": b_code,
            "name": b_name,
            "frequency": b.get("frequency"),
            "lastRebalance": b.get("lastRebalance"),
            "stockCount": len(enriched_stocks),
            "below15Count": len(b_below15),
            "added": b.get("added", []),
            "removed": b.get("removed", []),
            "stocks": enriched_stocks,
        })

    # Rank unique stocks for short-term investing (live quotes only when use_live_yahoo=True)
    ranked_picks: list[dict[str, Any]] = []
    for sym, agg in stock_agg.items():
        yf_sym = agg["yfSymbol"]
        t = live_tech.get(yf_sym)
        if use_live_yahoo and t is None:
            continue
        if t is None:
            t = {
                "cmp": agg["currentPrice"],
                "dma20": agg["currentPrice"],
                "dma50": agg["currentPrice"],
                "rsi14": 50.0,
                "ret5dPct": 0.0,
                "ret20dPct": 0.0,
                "volRatio": 1.0,
                "low10d": agg["currentPrice"] * 0.94,
                "lastTradeDate": None,
            }
        sc, sig, sl, tgt, rationale = score_short_term_stock(
            baskets_count=len(agg["baskets"]),
            is_new_add=agg["isNewAdd"],
            return_from_entry_pct=agg["worstReturnPct"],
            tech=t,
            fair_value_upside_pct=agg.get("fairValueUpsidePct"),
            health_score=agg.get("healthScore"),
        )
        ranked_picks.append({
            "symbol": sym,
            "yfSymbol": yf_sym,
            "name": agg["name"],
            "baskets": agg["baskets"],
            "basketCount": len(agg["baskets"]),
            "isNewAdd": agg["isNewAdd"],
            "fairValueUpsidePct": agg.get("fairValueUpsidePct"),
            "healthScore": agg.get("healthScore"),
            "currentPrice": t["cmp"],
            "dma20": t["dma20"],
            "dma50": t["dma50"],
            "rsi14": t["rsi14"],
            "ret5dPct": t["ret5dPct"],
            "volRatio": t["volRatio"],
            "worstReturnFromEntryPct": agg["worstReturnPct"],
            "shortTermScore": sc,
            "signal": sig,
            "stopLoss": sl,
            "target": tgt,
            "rationale": rationale,
            "priceSource": agg["priceSource"],
        })

    ranked_picks.sort(key=lambda x: (-x["shortTermScore"], -x["basketCount"], -x["ret5dPct"]))
    below_15_flags.sort(key=lambda x: x["returnFromEntryPct"])
    near_15_watch.sort(key=lambda x: x["returnFromEntryPct"])

    swing_ledger, swing_exits, swing_pnl_summary = update_swing_positions(
        ranked_picks, now_ist, swing_path, trading_days_only=use_live_yahoo
    )

    # Exact basket-level P&L summary (assuming Rs 1,00,000 equal weight per stock)
    basket_pnl_rows = []
    for bs in basket_summaries:
        rets = [float(s["returnFromEntryPct"]) for s in bs["stocks"] if s.get("returnFromEntryPct") is not None]
        avg_ret = round(sum(rets) / len(rets), 2) if rets else 0.0
        hypo_pnl = round(sum(100_000.0 * (r / 100.0) for r in rets), 2)
        basket_pnl_rows.append({
            "code": bs["code"],
            "name": bs["name"],
            "avgReturnPct": avg_ret,
            "hypothetical1LPerStockPnl": hypo_pnl,
            "winners": sum(1 for r in rets if r > 0),
            "losers": sum(1 for r in rets if r < 0),
        })

    result = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "baselineDate": baseline.get("lastUpdated"),
        "liveYahooMatchedCount": len(live_tech),
        "totalUniqueStocks": len(stock_agg),
        "below15PctFlags": below_15_flags,
        "near15PctWatch": near_15_watch,
        "shortTermTopPicks": ranked_picks[:15],
        "allRankedStocks": ranked_picks,
        "baskets": basket_summaries,
        "basketPnlSummary": basket_pnl_rows,
        "swingOpenPositions": swing_ledger.get("openPositions", []),
        "swingClosedTrades": list(reversed(swing_ledger.get("closedTrades", [])[-25:])),
        "swingExitEvents": swing_exits,
        "swingPnlSummary": swing_pnl_summary,
        "rebalanceDiff": baseline.get("latestDiff", None),
    }
    state_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    data = scan_india_propicks()
    print(json.dumps({
        "updatedAt": data["updatedAt"],
        "liveYahooMatchedCount": data["liveYahooMatchedCount"],
        "totalUniqueStocks": data["totalUniqueStocks"],
        "below15Count": len(data["below15PctFlags"]),
        "top5": data["shortTermTopPicks"][:5],
    }, indent=2))
