"""Unit tests for NSE F&O Daily<30 + 1H RSI<15 + Positive Earnings + Google News + Call Ledger."""

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fno_rsi15_scanner import (
    analyze_news_headlines,
    classify_candidate,
    evaluate_price_and_rsi,
    parse_google_news_rss_xml,
    update_fno_calls_ledger,
)


def _make_falling_then_green_df(days: int = 35, final_green_breakout: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    idx_d = pd.date_range("2026-11-01", periods=days, freq="D")
    closes_d = np.linspace(1200.0, 950.0, days)
    d1 = pd.DataFrame({
        "Open": closes_d + 8.0,
        "High": closes_d + 10.0,
        "Low": closes_d - 5.0,
        "Close": closes_d,
    }, index=idx_d)

    idx_h = pd.date_range("2026-12-10 09:15", periods=40, freq="h")
    closes_h = np.linspace(1250.0, 900.0, 40)
    opens_h = closes_h + 2.0
    highs_h = opens_h + 1.0
    lows_h = closes_h - 1.5
    if final_green_breakout:
        opens_h[-1] = closes_h[-2] + 0.2
        closes_h[-1] = highs_h[-2] + 1.0
        highs_h[-1] = closes_h[-1] + 0.5
        lows_h[-1] = opens_h[-1] - 0.5
    h1 = pd.DataFrame({"Open": opens_h, "High": highs_h, "Low": lows_h, "Close": closes_h}, index=idx_h)
    return d1, h1


class TestFnoRsi15Screener(unittest.TestCase):
    def test_detects_daily30_hourly15_and_green_breakout(self) -> None:
        d1, h1 = _make_falling_then_green_df(final_green_breakout=True)
        res = evaluate_price_and_rsi("INFY", d1, h1)
        self.assertIsNotNone(res)
        self.assertLess(res["dailyRsi"], 30.0)
        self.assertLess(res["hourlyRsi"], 15.0)
        self.assertTrue(res["hasGreenBreakout"])
        self.assertGreater(res["slPct"], 0.0)
        self.assertEqual(res["targetPct"], 3.5)
        self.assertTrue(str(res["riskReward"]).startswith("1 : "))
        self.assertEqual(classify_candidate(res, {"positiveEarnings": True, "cleanNews": True}), "GOLDMINE_READY")

        high_daily = {**res, "dailyRsi": 42.0}
        self.assertEqual(classify_candidate(high_daily, {"positiveEarnings": True, "cleanNews": True}), "OVERSOLD_WATCH")

    def test_rejects_negative_earnings_or_bad_news(self) -> None:
        tech = {"hourlyRsi": 11.2, "dailyRsi": 26.5, "hasGreenBreakout": True}
        self.assertEqual(classify_candidate(tech, {"positiveEarnings": False, "cleanNews": True}), "REJECTED_RISK")
        self.assertEqual(classify_candidate(tech, {"positiveEarnings": True, "cleanNews": False}), "REJECTED_RISK")

    def test_google_news_rss_xml_and_keyword_filter(self) -> None:
        xml_sample = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item><title>Adani Enterprises sinks on volume pressure - Business Standard</title><link>https://example.com/1</link></item>
          <item><title>XYZ Corp faces SEBI probe over accounting fraud - Mint</title><link>https://example.com/2</link></item>
        </channel></rss>"""
        parsed = parse_google_news_rss_xml(xml_sample, limit=5)
        self.assertEqual(len(parsed), 2)
        bad = analyze_news_headlines(parsed, source_label="GOOGLE_NEWS_RSS")
        self.assertEqual(bad["newsSource"], "GOOGLE_NEWS_RSS")
        self.assertFalse(bad["cleanNews"])
        self.assertGreaterEqual(len(bad["negativeFlags"]), 1)

        good = analyze_news_headlines([{"title": "HDFC Life wins new distribution partnership for FY27"}])
        self.assertTrue(good["cleanNews"])
        self.assertEqual(good["negativeFlags"], [])

    def test_call_ledger_tracks_target_hit_sl_hit_and_pnl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            calls_file = Path(tmp) / "calls.json"
            t0 = datetime(2026, 12, 21, 10, 15, 0)

            ready_calls = [
                {
                    "symbol": "INFY",
                    "tier": "GOLDMINE_READY",
                    "price": 1000.0,
                    "stopLoss": 980.0,
                    "slPct": 2.0,
                    "targetPrice": 1035.0,
                    "targetPct": 3.5,
                    "riskReward": "1 : 1.75",
                    "hourlyRsi": 11.5,
                    "dailyRsi": 26.0,
                    "trailingEps": 60.0,
                    "latestHeadline": "Clean quarterly outlook",
                },
                {
                    "symbol": "TCS",
                    "tier": "GOLDMINE_READY",
                    "price": 2000.0,
                    "stopLoss": 1960.0,
                    "slPct": 2.0,
                    "targetPrice": 2070.0,
                    "targetPct": 3.5,
                    "riskReward": "1 : 1.75",
                    "hourlyRsi": 12.1,
                    "dailyRsi": 27.5,
                    "trailingEps": 120.0,
                    "latestHeadline": "Clean deal update",
                },
            ]

            res_open = update_fno_calls_ledger(ready_calls, {}, t0, calls_path=calls_file)
            self.assertEqual(res_open["summary"]["totalCalls"], 2)
            self.assertEqual(res_open["summary"]["openCalls"], 2)
            self.assertEqual(res_open["summary"]["closedCalls"], 0)

            # Simulate next hour: INFY hits target 1035+, TCS hits SL 1960
            t1 = datetime(2026, 12, 21, 12, 15, 0)
            idx = pd.to_datetime(["2026-12-21 11:15:00"])
            h1_map = {
                "INFY": pd.DataFrame({"Open": [1010.0], "High": [1038.0], "Low": [1008.0], "Close": [1034.0]}, index=idx),
                "TCS": pd.DataFrame({"Open": [1995.0], "High": [1998.0], "Low": [1955.0], "Close": [1962.0]}, index=idx),
            }
            res_closed = update_fno_calls_ledger(ready_calls, h1_map, t1, calls_path=calls_file)
            s = res_closed["summary"]
            self.assertEqual(s["totalCalls"], 2)
            self.assertEqual(s["openCalls"], 0)
            self.assertEqual(s["closedCalls"], 2)
            self.assertEqual(s["targetHits"], 1)
            self.assertEqual(s["slHits"], 1)
            self.assertEqual(s["winRatePct"], 50.0)
            # INFY +3.5% (~+3500 gross) - TCS -2.0% (~-2000 gross) - CNC charges -> positive Net P&L!
            self.assertGreater(s["realizedNetPnl"], 0.0)


if __name__ == "__main__":
    unittest.main()
