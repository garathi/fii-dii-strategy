"""Unit tests for the 5 @jabalpursharebazarclass Runners, Trade Register & Consolidated Monthly P&L."""

from datetime import date, datetime
from pathlib import Path
import sys
import unittest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from five_strategy_portfolio import (
    STRATEGY_SPECS,
    compute_individual_strategy_report,
    sync_from_jsb_ledgers,
)
from jsb_five_runners import (
    update_jsb1_for_tick,
    update_jsb2_for_tick,
    update_jsb3_for_tick,
    update_jsb4_for_tick,
    update_jsb5_for_tick,
)


class TestJsbFiveStrategySystem(unittest.TestCase):
    def test_jsb1_monthly_hedging_entry_and_target(self) -> None:
        ledger = {"activePosition": None, "closedTrades": []}
        # Weekend -> must not enter
        ledger, _ = update_jsb1_for_tick(ledger, datetime(2026, 12, 13, 12, 0), 25900.0, 15.0, date(2026, 12, 29), lambda k, t: (175.0 if 25600 <= k <= 26200 else 20.0, "LIVE"))
        self.assertIsNone(ledger["activePosition"])

        # Trading day 14th @ 12:00 IST -> enters
        q_open = lambda k, t: (180.0 if 25000 <= k <= 26800 else 20.0, "LIVE")
        ledger, _ = update_jsb1_for_tick(ledger, datetime(2026, 12, 14, 12, 0), 25900.0, 15.0, date(2026, 12, 29), q_open)
        self.assertIsNotNone(ledger["activePosition"])
        self.assertEqual(ledger["activePosition"]["strategyId"], 1)

        # Expiry exit -> shorts decay to 1.0, wings to 0.1
        ledger, exits = update_jsb1_for_tick(ledger, datetime(2026, 12, 29, 15, 15), 25900.0, 14.0, date(2026, 12, 29), lambda k, t: (0.5, "LIVE"))
        self.assertIsNone(ledger["activePosition"])
        self.assertEqual(len(exits), 1)
        self.assertGreater(exits[0]["netPnl"], 30000.0)

    def test_jsb2_jsb3_jsb4_jsb5_independent_lifecycles(self) -> None:
        # JSB #2 Weekly Hedging
        l2, _ = update_jsb2_for_tick({"activePosition": None, "closedTrades": []}, datetime(2026, 12, 14, 10, 0), 25900.0, 15.0, 1.5, date(2026, 12, 15), lambda k, t: (55.0 if 25400 <= k <= 26400 else 5.0, "LIVE"))
        self.assertIsNotNone(l2["activePosition"])
        l2, e2 = update_jsb2_for_tick(l2, datetime(2026, 12, 15, 15, 15), 25900.0, 14.0, 1.0, date(2026, 12, 15), lambda k, t: (0.5, "LIVE"))
        self.assertEqual(e2[0]["exitReason"], "JSB2_TARGET_65PCT_CREDIT")

        # JSB #3 Non-Directional 5-Strike Buffer
        l3, _ = update_jsb3_for_tick({"activePosition": None, "closedTrades": []}, datetime(2026, 12, 14, 10, 0), 25900.0, date(2026, 12, 15), lambda k, t: (25.0 if abs(k - 25900) == 300 else 3.0, "LIVE"))
        self.assertIsNotNone(l3["activePosition"])
        self.assertEqual(len(l3["activePosition"]["legDetails"]), 4)
        self.assertEqual(l3["activePosition"]["legDetails"][0]["instrument"], "Nifty 26200 CE (15 Dec)")
        self.assertEqual(l3["activePosition"]["legDetails"][1]["instrument"], "Nifty 25600 PE (15 Dec)")
        l3, e3 = update_jsb3_for_tick(l3, datetime(2026, 12, 14, 15, 15), 25900.0, date(2026, 12, 15), lambda k, t: (1.0, "LIVE"))
        self.assertEqual(e3[0]["exitReason"], "JSB3_TARGET_1_5PCT")

        # JSB #4 Big Momentum P1/P2 Debit Spread
        l4, _ = update_jsb4_for_tick({"activePosition": None, "closedTrades": []}, datetime(2026, 12, 14, 10, 15), 26000.0, 25950.0, 25800.0, date(2026, 12, 15), lambda k, t: (180.0 if k == 26000 else 80.0, "LIVE"))
        self.assertIsNotNone(l4["activePosition"])
        l4, e4 = update_jsb4_for_tick(l4, datetime(2026, 12, 14, 13, 0), 26200.0, 25950.0, 25800.0, date(2026, 12, 15), lambda k, t: (280.0 if k == 26000 else 130.0, "LIVE"))
        self.assertEqual(e4[0]["exitReason"], "JSB4_TARGET_HIT")

        # JSB #5 Directional Trend Spread
        l5, _ = update_jsb5_for_tick({"activePosition": None, "closedTrades": []}, datetime(2026, 12, 14, 10, 0), 26000.0, 25800.0, 25400.0, 15.0, 1.0, date(2026, 12, 15), lambda k, t: (60.0 if k >= 25600 else 15.0, "LIVE"))
        self.assertIsNotNone(l5["activePosition"])
        l5, e5 = update_jsb5_for_tick(l5, datetime(2026, 12, 14, 14, 0), 26100.0, 25820.0, 25410.0, 14.0, 1.0, date(2026, 12, 15), lambda k, t: (10.0 if k >= 25600 else 3.0, "LIVE"))
        self.assertEqual(e5[0]["exitReason"], "JSB5_TARGET_60PCT_CREDIT")

    def test_unified_ledger_tracks_open_unrealized_separately_and_sl_mods(self) -> None:
        empty = {"activePosition": None, "closedTrades": []}
        pos4 = {
            "activePosition": {
                "tradeId": "JSB4-2026-12-14",
                "strategyId": 4,
                "strategyName": "JSB #4 Big Momentum P1/P2 Spread",
                "executionMode": "PAPER",
                "instrument": "NIFTY 26000/26200 CE DEBIT SPREAD",
                "side": "BUY",
                "qty": 130,
                "entryTime": "2026-12-14 10:15:00 IST",
                "entryPrice": 100.0,
                "currentPrice": 130.0,
                "stopLoss": 25909.0,
                "target": 26182.0,
                "riskRewardRatio": "1 : 2.0",
                "reason": "P1/P2 breakout",
                "charges": 220.0,
                "unrealizedGrossPnl": 3900.0,
                "unrealizedNetPnl": 3680.0,
                "status": "OPEN",
            },
            "closedTrades": [
                {
                    "tradeId": "JSB4-2026-12-11",
                    "strategyId": 4,
                    "strategyName": "JSB #4 Big Momentum P1/P2 Spread",
                    "executionMode": "PAPER",
                    "instrument": "NIFTY 25700/25900 CE DEBIT SPREAD",
                    "side": "BUY",
                    "qty": 130,
                    "entryTime": "2026-12-11 10:00:00 IST",
                    "exitTime": "2026-12-11 14:00:00 IST",
                    "entryPrice": 90.0,
                    "exitPrice": 140.0,
                    "exitReason": "JSB4_TARGET_HIT",
                    "stopLoss": 25610.0,
                    "target": 25880.0,
                    "riskRewardRatio": "1 : 2.0",
                    "reason": "P1/P2 breakout",
                    "grossPnl": 6500.0,
                    "charges": 240.0,
                    "netPnl": 6260.0,
                    "status": "CLOSED",
                }
            ],
        }
        ledger = sync_from_jsb_ledgers({"trades": []}, {1: empty, 2: empty, 3: empty, 4: pos4, 5: empty})
        # Modify SL on open position -> tracked in slModifications
        pos4["activePosition"]["stopLoss"] = 26010.0
        ledger = sync_from_jsb_ledgers(ledger, {1: empty, 2: empty, 3: empty, 4: pos4, 5: empty})

        rep4 = compute_individual_strategy_report(STRATEGY_SPECS[3], ledger["trades"])
        pm = rep4["paperMetrics"]
        self.assertEqual(pm["totalTrades"], 1)
        self.assertEqual(pm["netPnl"], 6260.0)  # Open +3680 NOT counted in realized Net P&L
        self.assertEqual(pm["openPositionsCount"], 1)
        self.assertEqual(pm["openUnrealizedNetPnl"], 3680.0)
        self.assertEqual(len(rep4["openPositions"][0]["slModifications"]), 1)


if __name__ == "__main__":
    unittest.main()
