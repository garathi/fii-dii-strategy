"""Unit tests for NSE F&O Daily<30 + 1H RSI<15 + Positive Earnings + Google News screener."""

from pathlib import Path
import sys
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
        self.assertEqual(classify_candidate(res, {"positiveEarnings": True, "cleanNews": True}), "GOLDMINE_READY")

        # If Daily RSI >= 30, backtest rule demotes it to OVERSOLD_WATCH rather than GOLDMINE_READY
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


if __name__ == "__main__":
    unittest.main()
