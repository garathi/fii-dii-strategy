"""Unit tests for India ProPicks AI -15% flags and short-term swing scoring."""

from pathlib import Path
import sys
import tempfile
import unittest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from propicks_india_scanner import (
    BASELINE_FILE,
    parse_investingpro_csv,
    scan_india_propicks,
    score_short_term_stock,
    update_swing_positions,
)
from datetime import datetime


class TestIndiaProPicksScanner(unittest.TestCase):
    def test_baseline_flags_below_15_and_near_15(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_out = Path(tmp) / "state.json"
            res = scan_india_propicks(BASELINE_FILE, state_out, use_live_yahoo=False)
            self.assertEqual(len(res["baskets"]), 6)
            flagged_syms = {(x["basketCode"], x["symbol"]) for x in res["below15PctFlags"]}
            self.assertIn(("NIFTY20", "ONGC"), flagged_syms)
            self.assertIn(("INIT15", "ONGC"), flagged_syms)
            self.assertIn(("DIVIN15", "CHAMBLFERT"), flagged_syms)
            near_syms = {x["symbol"] for x in res["near15PctWatch"]}
            self.assertIn("COALINDIA", near_syms)

    def test_short_term_scorer_prefers_multi_basket_uptrend_over_falling_knife(self) -> None:
        sc_good, sig_good, sl_good, tgt_good, _ = score_short_term_stock(
            baskets_count=3,
            is_new_add=True,
            return_from_entry_pct=6.5,
            tech={"cmp": 310.0, "dma20": 298.0, "dma50": 285.0, "rsi14": 60.0, "ret5dPct": 3.5, "volRatio": 1.4, "low10d": 296.0},
        )
        sc_bad, sig_bad, _, _, _ = score_short_term_stock(
            baskets_count=1,
            is_new_add=False,
            return_from_entry_pct=-22.0,
            tech={"cmp": 348.0, "dma20": 370.0, "dma50": 395.0, "rsi14": 31.0, "ret5dPct": -4.0, "volRatio": 0.9, "low10d": 345.0},
        )
        self.assertGreater(sc_good, sc_bad)
        self.assertEqual(sig_good, "STRONG SWING BUY")
        self.assertEqual(sig_bad, "FALLING KNIFE (WAIT FOR >20 DMA)")
        self.assertLess(sl_good, 310.0)
        self.assertGreater(tgt_good, 310.0)

    def test_swing_positions_entry_target_exit_and_net_pnl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            swing_file = Path(tmp) / "swing.json"
            picks = [{
                "symbol": "ENGINERSIN",
                "name": "Engineers India",
                "currentPrice": 300.0,
                "stopLoss": 285.0,
                "target": 330.0,
                "shortTermScore": 96,
                "signal": "STRONG SWING BUY",
            }]
            ledger, exits, summary = update_swing_positions(picks, datetime(2026, 12, 13, 9, 45), swing_file)
            self.assertEqual(len(ledger["openPositions"]), 1)
            self.assertEqual(exits, [])
            self.assertEqual(summary["openCount"], 1)

            # Price hits target 332.0 -> triggers SWING_TARGET_HIT with positive net PnL
            picks[0]["currentPrice"] = 332.0
            ledger, exits, summary = update_swing_positions(picks, datetime(2026, 12, 18, 15, 5), swing_file)
            self.assertEqual(len(exits), 1)
            self.assertEqual(exits[0]["exitReason"], "SWING_TARGET_HIT")
            self.assertGreater(exits[0]["netPnl"], 0.0)
            self.assertEqual(summary["closedCount"], 1)
            self.assertEqual(summary["winRatePct"], 100.0)

    def test_no_old_data_fallback_when_live_mode_has_no_quote(self) -> None:
        import json
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            base_f = tmp_p / "base.json"
            base_f.write_text(json.dumps({
                "lastUpdated": "2026-12-13",
                "baskets": [{
                    "code": "TEST",
                    "name": "Test",
                    "stocks": [{"symbol": "FAKE", "yf": "FAKE.NS", "name": "Fake Co", "entryPrice": 100.0, "reportedPrice": 50.0, "reportedReturnPct": -50.0}]
                }]
            }), encoding="utf-8")
            with patch("propicks_india_scanner._fetch_live_technicals", return_value={}):
                res = scan_india_propicks(base_f, tmp_p / "state.json", use_live_yahoo=True, swing_path=tmp_p / "swing.json")
            self.assertEqual(res["liveYahooMatchedCount"], 0)
            self.assertEqual(res["below15PctFlags"], [])
            self.assertEqual(res["allRankedStocks"], [])
            self.assertEqual(res["baskets"][0]["stocks"][0]["priceSource"], "NO_LIVE_DATA")

    def test_investingpro_csv_parser_and_fundamental_scoring(self) -> None:
        csv_data = (
            "Symbol,Name,Price,Fair Value Upside,Financial Health\n"
            "NSE:RELIANCE,Reliance Industries,1350.50,+18.5%,4.1\n"
            "BOM:500325,Some Stock,100.00,-20.0%,1.5\n"
        )
        basket = parse_investingpro_csv(csv_data, "PRO_SCREENER", "Test Pro")
        self.assertEqual(len(basket["stocks"]), 2)
        s0 = basket["stocks"][0]
        self.assertEqual(s0["symbol"], "RELIANCE")
        self.assertEqual(s0["yf"], "RELIANCE.NS")
        self.assertEqual(s0["fairValueUpsidePct"], 18.5)
        self.assertEqual(s0["healthScore"], 4.1)

        tech = {"cmp": 1350.0, "dma20": 1310.0, "dma50": 1280.0, "rsi14": 60.0, "ret5dPct": 2.5, "volRatio": 1.3, "low10d": 1300.0}
        sc_with_fv, _, _, _, rat = score_short_term_stock(1, True, 0.0, tech, fair_value_upside_pct=18.5, health_score=4.1)
        sc_no_fv, _, _, _, _ = score_short_term_stock(1, True, 0.0, tech)
        self.assertGreater(sc_with_fv, sc_no_fv)
        self.assertIn("FV +18.5%", rat)
        self.assertIn("Health 4.1/5", rat)


if __name__ == "__main__":
    unittest.main()
