"""Unit tests for the 5-Strategy Independent Runners, Trade Register & Consolidated Monthly P&L."""

from datetime import date, datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bull_put_spread_runner import update_bull_put_for_tick
from five_strategy_portfolio import (
    STRATEGY_SPECS,
    _sync_from_independent_ledgers,
    compute_individual_strategy_report,
)
from pullback_mr_runner import update_pullback_mr_for_tick


class TestFiveStrategyPortfolioSystem(unittest.TestCase):
    def test_strategy3_bull_put_spread_entry_and_target_exit(self) -> None:
        ledger = {"activePosition": None, "closedTrades": []}
        # Weekend -> must NOT enter
        ledger, exits = update_bull_put_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 13, 10, 0),
            spot=25900.0,
            sma50=25200.0,
            vix=14.5,
            vrp=1.2,
            expiry=date(2026, 12, 15),
            sell_strike=25500,
            buy_strike=25000,
            sell_ltp=110.0,
            buy_ltp=35.0,
            quote_fn=lambda k, t: (110.0 if k == 25500 else 35.0, "LIVE"),
        )
        self.assertIsNone(ledger["activePosition"])

        # Trading day Monday -> enters PAPER trade
        ledger, exits = update_bull_put_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 14, 9, 30),
            spot=25900.0,
            sma50=25200.0,
            vix=14.5,
            vrp=1.2,
            expiry=date(2026, 12, 15),
            sell_strike=25500,
            buy_strike=25000,
            sell_ltp=110.0,
            buy_ltp=35.0,
            quote_fn=lambda k, t: (110.0 if k == 25500 else 35.0, "LIVE"),
        )
        self.assertIsNotNone(ledger["activePosition"])
        self.assertEqual(ledger["activePosition"]["executionMode"], "PAPER")

        # Decay hits 60% target (spread drops 75 -> 25 = 50 pts gain >= 45 pts target)
        ledger, exits = update_bull_put_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 14, 14, 30),
            spot=26020.0,
            sma50=25210.0,
            vix=14.0,
            vrp=1.0,
            expiry=date(2026, 12, 15),
            sell_strike=25500,
            buy_strike=25000,
            sell_ltp=35.0,
            buy_ltp=10.0,
            quote_fn=lambda k, t: (35.0 if k == 25500 else 10.0, "LIVE"),
        )
        self.assertIsNone(ledger["activePosition"])
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0]["exitReason"], "TARGET_60PCT_CREDIT")
        self.assertGreater(exits[0]["netPnl"], 0.0)

    def test_strategy4_pullback_mr_entry_and_1to2_target(self) -> None:
        ledger = {"activePosition": None, "closedTrades": []}
        ledger, exits = update_pullback_mr_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 14, 9, 30),
            spot=25800.0,
            prior_close=25780.0,
            sma50=25300.0,
            sma100=24900.0,
            rsi2=12.5,
            rsi14=48.0,
            atr14=200.0,
        )
        pos = ledger["activePosition"]
        self.assertIsNotNone(pos)
        self.assertEqual(pos["stopLoss"], 25413.0)  # 25800 - max(300, 387)
        self.assertEqual(pos["target"], 26574.0)

        ledger, exits = update_pullback_mr_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 16, 11, 0),
            spot=26600.0,
            prior_close=26500.0,
            sma50=25350.0,
            sma100=24950.0,
            rsi2=85.0,
            rsi14=62.0,
            atr14=200.0,
        )
        self.assertIsNone(ledger["activePosition"])
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0]["exitReason"], "TARGET_1TO2_HIT")
        self.assertGreater(exits[0]["netPnl"], 45000.0)

    def test_unified_ledger_open_unrealized_vs_realized_and_sl_mods(self) -> None:
        dual_pos = {
            "activeWeekly": None,
            "activeOrb": {
                "tradeDate": "2026-12-14",
                "status": "OPEN",
                "direction": "CE",
                "symbol": "NIFTY15DEC2625800CE",
                "qty": 130,
                "entryTime": "2026-12-14 09:40:00 IST",
                "entrySpot": 25800.0,
                "entryPrice": 180.0,
                "currentLtp": 240.0,
                "slSpot": 25750.0,
                "trailTriggerSpot": 25850.0,
                "entryCharges": 120.0,
                "unrealizedPnl": 7500.0,
            },
            "closedTrades": [
                {
                    "id": "ORB-20261211-1515",
                    "engine": "Engine B (15m ORB)",
                    "entryDate": "2026-12-11 09:45:00 IST",
                    "exitDate": "2026-12-11 15:15:00 IST",
                    "symbol": "NIFTY15DEC2625700CE",
                    "qty": 130,
                    "entryPrice": 150.0,
                    "exitPrice": 120.0,
                    "exitReason": "ORB_STOP_LOSS",
                    "grossPnl": -3900.0,
                    "charges": 250.0,
                    "netPnl": -4150.0,
                },
                {
                    "id": "ORB-20261214-1400",
                    "engine": "Engine B (15m ORB)",
                    "entryDate": "2026-12-14 10:00:00 IST",
                    "exitDate": "2026-12-14 14:00:00 IST",
                    "symbol": "NIFTY15DEC2625800CE",
                    "qty": 130,
                    "entryPrice": 160.0,
                    "exitPrice": 240.0,
                    "exitReason": "ORB_TRAIL_SL",
                    "grossPnl": 10400.0,
                    "charges": 280.0,
                    "netPnl": 10120.0,
                },
            ],
        }
        empty = {"activePosition": None, "closedTrades": []}
        ledger = _sync_from_independent_ledgers({"trades": []}, dual_pos, empty, empty, {"openPositions": [], "closedTrades": []})
        # Simulate trailing SL move on open ORB
        dual_pos["activeOrb"]["slSpot"] = 25820.0
        ledger = _sync_from_independent_ledgers(ledger, dual_pos, empty, empty, {"openPositions": [], "closedTrades": []})

        rep2 = compute_individual_strategy_report(STRATEGY_SPECS[1], ledger["trades"])
        pm = rep2["paperMetrics"]
        # Realized ONLY counts the 2 closed trades (-4150 + 10120 = +5970), NOT the +7500 open trade!
        self.assertEqual(pm["totalTrades"], 2)
        self.assertEqual(pm["winningTrades"], 1)
        self.assertEqual(pm["losingTrades"], 1)
        self.assertEqual(pm["netPnl"], 5970.0)
        self.assertEqual(pm["openPositionsCount"], 1)
        self.assertEqual(pm["openUnrealizedNetPnl"], 7500.0)
        open_orb = rep2["openPositions"][0]
        self.assertEqual(len(open_orb["slModifications"]), 1)
        self.assertEqual(open_orb["slModifications"][0]["newSl"], 25820.0)


if __name__ == "__main__":
    unittest.main()
