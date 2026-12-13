"""Unit tests for NSE trading calendar and 1:2 Institutional Ratio Spread engine."""

from datetime import date, datetime
from pathlib import Path
import sys
import tempfile
import unittest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from nse_calendar import get_deployment_schedule, is_nse_trading_day, next_nse_trading_day, next_tuesday_expiry
from ratio_1x2_runner import compute_ratio_pnl_summary, update_ratio_position_for_tick


class TestRatio1x2AndCalendar(unittest.TestCase):
    def test_weekend_and_holiday_deployment_schedule(self) -> None:
        # Sunday Dec 13, 2026 -> Monday Dec 14, 2026
        sun = datetime(2026, 12, 13, 18, 30)
        self.assertFalse(is_nse_trading_day(sun.date()))
        sched_sun = get_deployment_schedule(sun)
        self.assertEqual(sched_sun["deploymentDate"], "2026-12-14")
        self.assertEqual(sched_sun["windowStatus"], "CLOSED_NEXT_TRADING_DAY")

        # Christmas Dec 25, 2026 (Friday holiday) -> Monday Dec 28, 2026
        xmas = datetime(2026, 12, 25, 10, 0)
        self.assertFalse(is_nse_trading_day(xmas.date()))
        sched_xmas = get_deployment_schedule(xmas)
        self.assertEqual(sched_xmas["deploymentDate"], "2026-12-28")
        self.assertEqual(next_nse_trading_day(xmas.date()), date(2026, 12, 28))

        # Valid trading day live market -> same day deploy
        mon = datetime(2026, 12, 14, 9, 30)
        self.assertTrue(is_nse_trading_day(mon.date()))
        sched_mon = get_deployment_schedule(mon)
        self.assertEqual(sched_mon["deploymentDate"], "2026-12-14")
        self.assertEqual(sched_mon["windowStatus"], "LIVE_MARKET_SAME_DAY")
        self.assertEqual(next_tuesday_expiry(mon.date()), date(2026, 12, 15))

    def test_ratio_does_not_deploy_on_weekend_or_holiday(self) -> None:
        ledger = {"activePosition": None, "closedTrades": []}
        cands = [
            {"symbol": "NIFTY15DEC2625900CE", "strike": 25900, "qty": 130, "ltp": 195.0, "source": "LIVE"},
            {"symbol": "NIFTY15DEC2626150CE", "strike": 26150, "qty": -260, "ltp": 82.0, "source": "LIVE"},
        ]
        # Sunday -> must NOT deploy
        ledger, exits = update_ratio_position_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 13, 11, 0),
            spot=25921.8,
            vix=14.85,
            expiry=date(2026, 12, 15),
            candidate_legs=cands,
            lots=2,
            lot_size=65,
            quote_fn=lambda k, t: (195.0 if k == 25900 else 82.0, "LIVE"),
        )
        self.assertIsNone(ledger["activePosition"])
        self.assertEqual(exits, [])

    def test_ratio_same_day_deploy_entry_vs_current_pnl_and_target_exit(self) -> None:
        ledger = {"activePosition": None, "closedTrades": []}
        cands = [
            {"symbol": "NIFTY15DEC2625900CE", "strike": 25900, "qty": 130, "ltp": 190.0, "source": "LIVE_NSE"},
            {"symbol": "NIFTY15DEC2626150CE", "strike": 26150, "qty": -260, "ltp": 80.0, "source": "LIVE_NSE"},
        ]
        # Monday 09:30 IST -> deploys same day and locks entry rates
        ledger, exits = update_ratio_position_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 14, 9, 30),
            spot=25910.0,
            vix=14.5,
            expiry=date(2026, 12, 15),
            candidate_legs=cands,
            lots=2,
            lot_size=65,
            quote_fn=lambda k, t: (190.0 if k == 25900 else 80.0, "LIVE_NSE"),
        )
        pos = ledger["activePosition"]
        self.assertIsNotNone(pos)
        self.assertEqual(pos["deploymentDate"], "2026-12-14")
        self.assertEqual(pos["totalLots"], 6)
        self.assertEqual(pos["buyLots"], 2)
        self.assertEqual(pos["sellLots"], 4)
        self.assertEqual(pos["totalTradedQty"], 390)
        self.assertGreater(pos["marginRequired"], 250000.0)
        self.assertEqual(pos["legs"][0]["entryLtp"], 190.0)
        self.assertEqual(pos["legs"][1]["entryLtp"], 80.0)

        # Next tick: BUY leg goes 190 -> 260 (+70 * 130 = +9100), SELL leg drops 80 -> 50 (+30 * 260 = +7800) => Gross +16900 -> triggers TARGET_50PCT_HIT
        ledger, exits = update_ratio_position_for_tick(
            ledger=ledger,
            now_ist=datetime(2026, 12, 14, 13, 15),
            spot=26080.0,
            vix=14.0,
            expiry=date(2026, 12, 15),
            candidate_legs=cands,
            lots=2,
            lot_size=65,
            quote_fn=lambda k, t: (260.0 if k == 25900 else 50.0, "LIVE_NSE"),
        )
        self.assertIsNone(ledger["activePosition"])
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0]["exitReason"], "TARGET_50PCT_HIT")
        self.assertEqual(exits[0]["grossPnl"], 16900.0)
        self.assertGreater(exits[0]["charges"], 0.0)
        self.assertGreater(exits[0]["netPnl"], 14000.0)

        summary = compute_ratio_pnl_summary(ledger, 90_000.0)
        self.assertEqual(summary["totalClosedTrades"], 1)
        self.assertEqual(summary["winRatePct"], 100.0)


if __name__ == "__main__":
    unittest.main()
