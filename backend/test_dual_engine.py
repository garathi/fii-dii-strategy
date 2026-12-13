"""Unit tests for Dual-Engine persistent position tracking, exits, and P&L ledger."""

from datetime import date, datetime
from pathlib import Path
import sys
import unittest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dual_engine_runner import (
    compute_pnl_summary,
    estimate_2026_order_charges,
    update_positions_for_tick,
)


class TestDualEnginePositionsAndPnl(unittest.TestCase):
    def test_2026_charges_estimation(self) -> None:
        chg_sell = estimate_2026_order_charges(price=100.0, qty=65, side="SELL")
        # 20 brokerage + 9.75 STT + 2.309 NSE + 0.0065 SEBI + 4.017 GST + 32.5 slippage
        self.assertAlmostEqual(chg_sell, 68.58, places=1)

    def test_weekly_strangle_entry_leg_sl_and_expiry_exit(self) -> None:
        ledger = {"activeWeekly": None, "activeOrb": None, "closedTrades": []}
        d_entry = date(2026, 12, 10)
        d_exp = date(2026, 12, 15)
        cand_legs = [
            {"order": 1, "action": "BUY", "product": "NRML", "symbol": "NIFTY15DEC2626600CE", "strike": 26600, "type": "CE", "qty": 130, "ltp": 2.0, "slPrice": None},
            {"order": 2, "action": "BUY", "product": "NRML", "symbol": "NIFTY15DEC2624600PE", "strike": 24600, "type": "PE", "qty": 130, "ltp": 2.0, "slPrice": None},
            {"order": 3, "action": "SELL", "product": "NRML", "symbol": "NIFTY15DEC2626000CE", "strike": 26000, "type": "CE", "qty": 130, "ltp": 30.0, "slPrice": 54.0},
            {"order": 4, "action": "SELL", "product": "NRML", "symbol": "NIFTY15DEC2625200PE", "strike": 25200, "type": "PE", "qty": 130, "ltp": 30.0, "slPrice": 54.0},
        ]

        # Tick 1: Open weekly position at 09:30
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 10, 9, 30), d_entry, 25600.0, 15.0,
            True, d_exp, False, 2, cand_legs, {}, lambda k, t: (30.0 if k in (26000, 25200) else 2.0, "TEST"),
        )
        self.assertIsNotNone(ledger["activeWeekly"])
        self.assertEqual(exits, [])

        # Tick 2: Short CE hits SL at 60.0 -> triggers WEEKLY_LEG_SL
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 11, 0), date(2026, 12, 11), 25950.0, 16.0,
            True, d_exp, False, 2, cand_legs, {}, lambda k, t: (60.0 if k == 26000 else (12.0 if k == 25200 else 1.0), "TEST"),
        )
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0]["reason"], "WEEKLY_LEG_SL")
        self.assertEqual(exits[0]["symbol"], "NIFTY15DEC2626000CE")
        self.assertLess(exits[0]["netPnl"], 0.0)

        # Tick 3: Expiry Tuesday 15:15 -> closes remaining legs and archives to closedTrades
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 15, 15, 15), d_exp, 25600.0, 14.0,
            True, d_exp, True, 2, cand_legs, {}, lambda k, t: (0.05, "TEST"),
        )
        self.assertIsNone(ledger["activeWeekly"])
        self.assertEqual(exits[0]["reason"], "WEEKLY_EXPIRY_EXIT")
        self.assertEqual(len(ledger["closedTrades"]), 1)

    def test_orb_entry_trailing_sl_and_pnl_summary(self) -> None:
        ledger = {"activeWeekly": None, "activeOrb": None, "closedTrades": []}
        d1 = date(2026, 12, 11)
        orb_trigger = {
            "direction": "CE",
            "symbol": "NIFTY15DEC2625700CE",
            "strike": 25700,
            "ltp": 200.0,
            "lots": 2,
            "qty": 130,
            "entrySpot": 25700.0,
            "slSpot": 25640.0,
            "trailTriggerSpot": 25760.0,
        }

        # Open ORB CE at 09:40
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 9, 40), d1, 25700.0, 14.8,
            False, date(2026, 12, 15), False, 2, [], orb_trigger, lambda k, t: (200.0, "TEST"),
        )
        self.assertEqual(ledger["activeOrb"]["status"], "OPEN")
        self.assertEqual(exits, [])

        # Price rallies +120 pts to 25820 -> activates trail SL at 25760 (> entry 25700)
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 11, 0), d1, 25820.0, 14.5,
            False, date(2026, 12, 15), False, 2, [], orb_trigger, lambda k, t: (280.0, "TEST"),
        )
        self.assertTrue(ledger["activeOrb"]["trailingActive"])
        self.assertEqual(ledger["activeOrb"]["slSpot"], 25760.0)
        self.assertGreater(ledger["activeOrb"]["unrealizedPnl"], 0.0)

        # Pullback hits trailing SL at 25755 -> triggers ORB_TRAIL_SL with profit
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 12, 15), d1, 25755.0, 14.6,
            False, date(2026, 12, 15), False, 2, [], orb_trigger, lambda k, t: (238.0, "TEST"),
        )
        self.assertEqual(ledger["activeOrb"]["status"], "CLOSED")
        self.assertEqual(exits[0]["reason"], "ORB_TRAIL_SL")
        self.assertGreater(exits[0]["netPnl"], 0.0)

        summary = compute_pnl_summary(ledger, 1_500_000.0)
        self.assertEqual(summary["totalClosedTrades"], 1)
        self.assertEqual(summary["winningTrades"], 1)
        self.assertEqual(summary["winRatePct"], 100.0)
        self.assertGreater(summary["netRealizedPnl"], 0.0)


if __name__ == "__main__":
    unittest.main()
